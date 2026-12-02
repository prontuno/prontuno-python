"""Exceptions raised by the Prontuno SDK."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    import httpx

    from .types import ApiErrorBody, ApiErrorDetail, BatchValidationError, SuggestedAction

__all__ = [
    "ProntunoApiError",
    "ProntunoConfigError",
    "ProntunoConnectionError",
    "ProntunoError",
    "ProntunoTimeoutError",
    "RateLimit",
    "WebhookPayloadError",
    "WebhookSignatureVerificationError",
]


@dataclass(frozen=True)
class RateLimit:
    """Values from the ``RateLimit-*`` response headers; None when a header is absent."""

    limit: int | None
    remaining: int | None
    reset: int | None
    """Seconds until the limit resets."""

    @classmethod
    def from_headers(cls, headers: httpx.Headers) -> RateLimit:
        return cls(
            limit=parse_integer_header(headers, "ratelimit-limit"),
            remaining=parse_integer_header(headers, "ratelimit-remaining"),
            reset=parse_integer_header(headers, "ratelimit-reset"),
        )


class ProntunoError(Exception):
    """Base class for every error raised by the SDK."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ProntunoConfigError(ProntunoError):
    """The client or a request was configured incorrectly. Raised before any request is sent."""


class ProntunoApiError(ProntunoError):
    """The Prontuno API returned an error response."""

    status: int
    code: str
    request_id: str | None
    retryable: bool
    suggested_action: SuggestedAction | None
    details: list[ApiErrorDetail | BatchValidationError] | None
    body: ApiErrorBody
    headers: httpx.Headers
    retry_after: int | None
    """Seconds from the ``Retry-After`` header, when the API sent one."""
    rate_limit: RateLimit

    def __init__(self, *, status: int, body: ApiErrorBody, headers: httpx.Headers) -> None:
        code, message, retryable, suggested_action = _primary_error(status, body)
        super().__init__(message)
        self.status = status
        self.code = code
        self.request_id = headers.get("x-request-id")
        self.retryable = retryable
        self.suggested_action = suggested_action
        details = body.get("errors")
        self.details = details if isinstance(details, list) else None
        self.body = body
        self.headers = headers
        self.retry_after = parse_integer_header(headers, "retry-after")
        self.rate_limit = RateLimit.from_headers(headers)

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(status={self.status}, code={self.code!r}, "
            f"message={self.message!r}, request_id={self.request_id!r})"
        )


class ProntunoConnectionError(ProntunoError):
    """The request could not be completed, or the response could not be read."""

    def __init__(self, message: str = "Could not connect to the Prontuno API") -> None:
        super().__init__(message)


class ProntunoTimeoutError(ProntunoConnectionError):
    """An attempt took longer than the configured timeout."""

    def __init__(self, timeout: float) -> None:
        super().__init__(f"Prontuno API request timed out after {timeout:g}s")
        self.timeout = timeout


class WebhookSignatureVerificationError(ProntunoError):
    """A webhook's ``Prontuno-Signature`` header is missing, malformed, wrong, or too old."""


class WebhookPayloadError(ProntunoError):
    """A correctly signed webhook body is not a valid Prontuno event."""


def _primary_error(
    status: int, body: ApiErrorBody
) -> tuple[str, str, bool, SuggestedAction | None]:
    fallback_message = f"Prontuno API request failed with status {status}"
    error = cast("dict[str, Any] | None", body.get("error"))
    if not isinstance(error, dict):
        return "api_error", fallback_message, status >= 500, None

    code = error.get("code")
    message = error.get("message")
    retryable = error.get("retryable")
    suggested_action = error.get("suggested_action")
    return (
        code if isinstance(code, str) else "api_error",
        message if isinstance(message, str) else fallback_message,
        retryable if isinstance(retryable, bool) else status >= 500,
        cast("SuggestedAction", suggested_action) if isinstance(suggested_action, str) else None,
    )


def parse_integer_header(headers: httpx.Headers, name: str) -> int | None:
    value = headers.get(name)
    if value is None:
        return None
    try:
        parsed = float(value)
    except ValueError:
        return None
    return math.trunc(parsed) if math.isfinite(parsed) else None
