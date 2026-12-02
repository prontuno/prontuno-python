"""Configuration, request preparation, and retry decisions shared by the sync and async clients.

Only the I/O differs between ``Prontuno`` and ``AsyncProntuno``; everything that decides what to
send, whether to retry, and what to return lives here.
"""

from __future__ import annotations

import json
import math
import os
import random
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass, replace
from email.utils import parsedate_to_datetime
from typing import Any, Literal, cast
from urllib.parse import quote, urlencode, urlsplit, urlunsplit

import httpx

from ._version import __version__
from .errors import (
    ProntunoApiError,
    ProntunoConfigError,
    ProntunoConnectionError,
    ProntunoTimeoutError,
    RateLimit,
)
from .types import ApiErrorBody

Method = Literal["GET", "POST", "PATCH", "DELETE"]
QueryValue = str | int | bool | None

DEFAULT_BASE_URL = "https://api.prontuno.net/v1"
DEFAULT_TIMEOUT = 30.0
DEFAULT_MAX_RETRIES = 2
DEFAULT_MAX_RESPONSE_SIZE = 10 * 1024 * 1024
MAX_RETRY_DELAY = 60.0
USER_AGENT = f"prontuno-python/{__version__}"

_CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]")
_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


@dataclass(frozen=True)
class ResponseMetadata:
    """Metadata from the most recently completed API response."""

    request_id: str | None
    rate_limit: RateLimit


@dataclass(frozen=True)
class ClientConfig:
    sending_key: str | None
    management_key: str | None
    base_url: str
    timeout: float
    max_retries: int
    max_response_size: int
    user_agent: str

    def with_sending_key(self, sending_key: object) -> ClientConfig:
        key = _normalize_key(sending_key, "sending_key")
        if key is None:
            raise ProntunoConfigError("with_sending_key() requires a non-empty sending key")
        return replace(self, sending_key=key)


def build_config(
    *,
    api_key: object,
    sending_key: object,
    management_key: object,
    base_url: object,
    timeout: object,
    max_retries: object,
    max_response_size: object,
    app_info: object,
) -> ClientConfig:
    shared_key = _normalize_key(api_key, "api_key")
    resolved_sending_key = _normalize_key(sending_key, "sending_key") or shared_key
    resolved_management_key = _normalize_key(management_key, "management_key") or shared_key
    if resolved_sending_key is None and resolved_management_key is None:
        raise ProntunoConfigError(
            "A non-empty Prontuno API key is required (api_key, sending_key, or management_key)"
        )

    if base_url is None:
        base_url = _base_url_from_env() or DEFAULT_BASE_URL

    return ClientConfig(
        sending_key=resolved_sending_key,
        management_key=resolved_management_key,
        base_url=normalize_base_url(base_url),
        timeout=validate_timeout(DEFAULT_TIMEOUT if timeout is None else timeout),
        max_retries=validate_max_retries(
            DEFAULT_MAX_RETRIES if max_retries is None else max_retries
        ),
        max_response_size=validate_max_response_size(
            DEFAULT_MAX_RESPONSE_SIZE if max_response_size is None else max_response_size
        ),
        user_agent=_user_agent(app_info),
    )


def _normalize_key(value: object, name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ProntunoConfigError(f"{name} must be a string")
    stripped = value.strip()
    return stripped or None


def _base_url_from_env() -> str | None:
    return os.environ.get("PRONTUNO_BASE_URL", "").strip() or None


def normalize_base_url(value: object) -> str:
    """Requires HTTPS so the API key is never sent in plain text, except to loopback hosts."""
    if not isinstance(value, str):
        raise ProntunoConfigError("base_url must be a valid absolute URL")
    try:
        parts = urlsplit(value.strip())
        hostname = parts.hostname
        _ = parts.port
    except ValueError:
        raise ProntunoConfigError("base_url must be a valid absolute URL") from None
    if not parts.scheme or not hostname:
        raise ProntunoConfigError("base_url must be a valid absolute URL")

    scheme = parts.scheme.lower()
    if scheme == "http":
        if hostname.lower() not in _LOOPBACK_HOSTS:
            raise ProntunoConfigError(
                "base_url must use https (plain http is only allowed for loopback hosts)"
            )
    elif scheme != "https":
        raise ProntunoConfigError("base_url must use https")
    if parts.query or parts.fragment:
        raise ProntunoConfigError("base_url must not include a query string or fragment")

    return urlunsplit((scheme, parts.netloc, parts.path, "", "")).rstrip("/")


def _user_agent(app_info: object) -> str:
    """The SDK's own identifier comes first, so requests can be traced to an SDK version."""
    if app_info is None:
        return USER_AGENT
    if not isinstance(app_info, str) or _CONTROL_CHARACTERS.search(app_info):
        raise ProntunoConfigError("app_info must be a single-line string")
    trimmed = app_info.strip()
    return f"{USER_AGENT} {trimmed}" if trimmed else USER_AGENT


def validate_timeout(value: object) -> float:
    if (
        not isinstance(value, int | float)
        or isinstance(value, bool)
        or not math.isfinite(value)
        or value <= 0
    ):
        raise ProntunoConfigError("timeout must be a positive number of seconds")
    return float(value)


def validate_max_retries(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ProntunoConfigError("max_retries must be a non-negative integer")
    return value


def validate_max_response_size(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ProntunoConfigError("max_response_size must be a positive integer")
    return value


def path_id(label: str, value: object) -> str:
    """Encodes one identifier as a path segment, rejecting values that would change the path."""
    if not isinstance(value, str) or value.strip() == "" or value in (".", ".."):
        raise ProntunoConfigError(f"{label} identifier is required")
    # Matches JavaScript's encodeURIComponent, so every SDK sends the same path.
    return quote(value, safe="!~*'()")


# --------------------------------------------------------------------------------------------
# Requests
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PreparedRequest:
    method: Method
    url: str
    headers: dict[str, str]
    content: bytes | None
    timeout: float
    max_retries: int
    max_response_size: int
    retry_safe: bool


def prepare_request(
    config: ClientConfig,
    method: Method,
    path: str,
    *,
    body: object = None,
    query: Mapping[str, QueryValue] | None = None,
    sending: bool = False,
    idempotency_key: str | None = None,
    timeout: float | None = None,
    max_retries: int | None = None,
    max_response_size: int | None = None,
    headers: Mapping[str, str] | None = None,
) -> PreparedRequest:
    resolved_timeout = validate_timeout(config.timeout if timeout is None else timeout)
    resolved_max_retries = validate_max_retries(
        config.max_retries if max_retries is None else max_retries
    )
    resolved_max_response_size = validate_max_response_size(
        config.max_response_size if max_response_size is None else max_response_size
    )

    if idempotency_key is not None and not sending:
        # Only sends honour Idempotency-Key; accepting it elsewhere would make retries unsafe.
        raise ProntunoConfigError(
            "idempotency_key is only supported by emails.send() and emails.send_batch()"
        )

    api_key = config.sending_key if sending else config.management_key
    if api_key is None:
        role, option = ("sending", "sending_key") if sending else ("management", "management_key")
        raise ProntunoConfigError(
            f"{method} /{path} requires a {role} API key; "
            f"pass {option} (or api_key) when creating the client"
        )

    request_headers = httpx.Headers(headers)
    request_headers["Accept"] = "application/json"
    request_headers["Authorization"] = f"Bearer {api_key}"
    request_headers["User-Agent"] = config.user_agent

    content: bytes | None = None
    if body is not None:
        request_headers["Content-Type"] = "application/json"
        content = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if idempotency_key:
        request_headers["Idempotency-Key"] = idempotency_key

    return PreparedRequest(
        method=method,
        url=_build_url(config.base_url, path, query),
        headers=dict(request_headers.multi_items()),
        content=content,
        timeout=resolved_timeout,
        max_retries=resolved_max_retries,
        max_response_size=resolved_max_response_size,
        retry_safe=method in ("GET", "DELETE") or bool(idempotency_key),
    )


def _build_url(base_url: str, path: str, query: Mapping[str, QueryValue] | None) -> str:
    url = f"{base_url}/{path.lstrip('/')}"
    params = [
        (key, _query_value(value)) for key, value in (query or {}).items() if value is not None
    ]
    return f"{url}?{urlencode(params)}" if params else url


def _query_value(value: str | int | bool) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


# --------------------------------------------------------------------------------------------
# Responses
# --------------------------------------------------------------------------------------------


class ResponseSizeError(ProntunoConnectionError):
    """The response was larger than ``max_response_size``. Never retried."""

    def __init__(self, max_response_size: int) -> None:
        super().__init__(
            f"Prontuno API response exceeded the maximum size of {max_response_size} bytes"
        )


def check_declared_size(headers: httpx.Headers, max_response_size: int) -> None:
    try:
        declared = int(headers.get("content-length", ""))
    except ValueError:
        return
    if declared > max_response_size:
        raise ResponseSizeError(max_response_size)


def parse_body(status: int, content: bytes) -> Any:
    """Parses a response body. Successful responses must be JSON; error bodies may be anything."""
    ok = 200 <= status < 300
    if status == 204:
        return None
    if not content:
        if ok:
            raise ProntunoConnectionError("Prontuno API returned an empty response")
        return None

    text = content.decode("utf-8", errors="replace")
    try:
        return json.loads(text)
    except ValueError:
        if ok:
            raise ProntunoConnectionError("Prontuno API returned invalid JSON") from None
        return {"error": {"code": "invalid_response", "message": text, "retryable": False}}


def response_metadata(headers: httpx.Headers) -> ResponseMetadata:
    return ResponseMetadata(
        request_id=headers.get("x-request-id"), rate_limit=RateLimit.from_headers(headers)
    )


@dataclass(frozen=True)
class Retry:
    delay: float
    may_have_applied: bool


def handle_response(
    request: PreparedRequest,
    attempt: int,
    status: int,
    headers: httpx.Headers,
    parsed: Any,
    *,
    may_have_applied: bool,
) -> Any:
    """Returns the result, raises the API error, or returns a ``Retry`` to try again."""
    if 200 <= status < 300:
        return parsed

    error = ProntunoApiError(
        status=status,
        body=cast("ApiErrorBody", parsed if isinstance(parsed, dict) else {}),
        headers=headers,
    )
    # A DELETE retried after an attempt that may have succeeded finds the resource gone.
    if may_have_applied and request.method == "DELETE" and _is_already_deleted(error):
        return None
    if attempt >= request.max_retries or not _should_retry_response(request, error):
        raise error

    return Retry(
        delay=retry_delay(attempt, headers),
        may_have_applied=may_have_applied or status == 408 or status >= 500,
    )


def handle_failure(
    request: PreparedRequest, attempt: int, failure: ProntunoConnectionError
) -> Retry:
    """Decides whether a network failure or timeout is retried; raises it otherwise."""
    if isinstance(failure, ResponseSizeError):
        raise failure
    if attempt >= request.max_retries or not request.retry_safe:
        raise failure
    return Retry(delay=retry_delay(attempt), may_have_applied=True)


def _is_already_deleted(error: ProntunoApiError) -> bool:
    return error.status == 404 or (error.status == 409 and error.code == "already_revoked")


def _should_retry_response(request: PreparedRequest, error: ProntunoApiError) -> bool:
    if not request.retry_safe:
        return False
    return (
        error.status in (408, 429)
        or error.status >= 500
        or (error.status == 409 and error.code == "idempotency_request_in_progress")
    )


def retry_delay(attempt: int, headers: httpx.Headers | None = None) -> float:
    retry_after = headers.get("retry-after") if headers is not None else None
    if retry_after:
        try:
            seconds = float(retry_after)
        except ValueError:
            seconds = math.nan
        if math.isfinite(seconds) and seconds >= 0:
            return min(seconds, MAX_RETRY_DELAY)
        try:
            date = parsedate_to_datetime(retry_after)
        except (TypeError, ValueError, IndexError):
            date = None
        if date is not None and date.tzinfo is not None:
            return min(max(date.timestamp() - time.time(), 0.0), MAX_RETRY_DELAY)

    backoff: float = min(0.5 * 2**attempt, 5.0)
    return backoff * random.uniform(0.75, 1.25)


def wrap_transport_error(error: Exception, timeout: float) -> ProntunoConnectionError:
    if isinstance(error, ProntunoConnectionError):
        return error
    if isinstance(error, httpx.TimeoutException):
        return ProntunoTimeoutError(timeout)
    return ProntunoConnectionError()


# Failures that mean the request may not have completed; anything else is a bug and propagates.
TRANSPORT_ERRORS: tuple[type[Exception], ...] = (
    httpx.RequestError,
    OSError,
    ProntunoConnectionError,
)
