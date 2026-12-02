"""The sync and async HTTP transports. Only the I/O lives here; decisions are in ``_base``."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Mapping
from typing import Any

import httpx

from ._base import (
    TRANSPORT_ERRORS,
    ClientConfig,
    Method,
    PreparedRequest,
    QueryValue,
    ResponseMetadata,
    ResponseSizeError,
    Retry,
    check_declared_size,
    handle_failure,
    handle_response,
    parse_body,
    prepare_request,
    response_metadata,
    wrap_transport_error,
)
from .errors import ProntunoConnectionError, ProntunoTimeoutError

# Module-level so tests can replace them.
_monotonic = time.monotonic
_sleep = time.sleep
_async_sleep = asyncio.sleep


class _BaseTransport:
    def __init__(self, config: ClientConfig) -> None:
        self.config = config
        self.last_response: ResponseMetadata | None = None

    def _prepare(
        self,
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
        return prepare_request(
            self.config,
            method,
            path,
            body=body,
            query=query,
            sending=sending,
            idempotency_key=idempotency_key,
            timeout=timeout,
            max_retries=max_retries,
            max_response_size=max_response_size,
            headers=headers,
        )


def _collect(
    chunk: bytes, chunks: list[bytes], total: int, request: PreparedRequest, deadline: float
) -> int:
    total += len(chunk)
    if total > request.max_response_size:
        raise ResponseSizeError(request.max_response_size)
    chunks.append(chunk)
    if _monotonic() > deadline:
        raise ProntunoTimeoutError(request.timeout)
    return total


class SyncTransport(_BaseTransport):
    def __init__(self, config: ClientConfig, client: httpx.Client, *, owns_client: bool) -> None:
        super().__init__(config)
        self.client = client
        self.owns_client = owns_client

    def request(self, method: Method, path: str, **options: Any) -> Any:
        request = self._prepare(method, path, **options)
        may_have_applied = False
        attempt = 0
        while True:
            retry: Retry
            try:
                status, headers, parsed = self._attempt(request)
            except ProntunoConnectionError as failure:
                retry = handle_failure(request, attempt, failure)
            else:
                self.last_response = response_metadata(headers)
                outcome = handle_response(
                    request, attempt, status, headers, parsed, may_have_applied=may_have_applied
                )
                if not isinstance(outcome, Retry):
                    return outcome
                retry = outcome

            may_have_applied = retry.may_have_applied
            _sleep(retry.delay)
            attempt += 1

    def _attempt(self, request: PreparedRequest) -> tuple[int, httpx.Headers, Any]:
        """One HTTP attempt; ``request.timeout`` also bounds reading the response body."""
        deadline = _monotonic() + request.timeout
        try:
            response = self.client.send(
                self.client.build_request(
                    request.method,
                    request.url,
                    headers=request.headers,
                    content=request.content,
                    timeout=request.timeout,
                ),
                stream=True,
            )
            try:
                content = b""
                if response.status_code != 204:
                    check_declared_size(response.headers, request.max_response_size)
                    chunks: list[bytes] = []
                    total = 0
                    for chunk in response.iter_bytes():
                        total = _collect(chunk, chunks, total, request, deadline)
                    content = b"".join(chunks)
            finally:
                response.close()
        except TRANSPORT_ERRORS as error:
            failure = wrap_transport_error(error, request.timeout)
            if failure is error:
                raise
            raise failure from error

        return response.status_code, response.headers, parse_body(response.status_code, content)

    def close(self) -> None:
        if self.owns_client:
            self.client.close()


class AsyncTransport(_BaseTransport):
    def __init__(
        self, config: ClientConfig, client: httpx.AsyncClient, *, owns_client: bool
    ) -> None:
        super().__init__(config)
        self.client = client
        self.owns_client = owns_client

    async def request(self, method: Method, path: str, **options: Any) -> Any:
        request = self._prepare(method, path, **options)
        may_have_applied = False
        attempt = 0
        while True:
            retry: Retry
            try:
                status, headers, parsed = await self._attempt(request)
            except ProntunoConnectionError as failure:
                retry = handle_failure(request, attempt, failure)
            else:
                self.last_response = response_metadata(headers)
                outcome = handle_response(
                    request, attempt, status, headers, parsed, may_have_applied=may_have_applied
                )
                if not isinstance(outcome, Retry):
                    return outcome
                retry = outcome

            may_have_applied = retry.may_have_applied
            await _async_sleep(retry.delay)
            attempt += 1

    async def _attempt(self, request: PreparedRequest) -> tuple[int, httpx.Headers, Any]:
        """One HTTP attempt; ``request.timeout`` also bounds reading the response body."""
        deadline = _monotonic() + request.timeout
        try:
            response = await self.client.send(
                self.client.build_request(
                    request.method,
                    request.url,
                    headers=request.headers,
                    content=request.content,
                    timeout=request.timeout,
                ),
                stream=True,
            )
            try:
                content = b""
                if response.status_code != 204:
                    check_declared_size(response.headers, request.max_response_size)
                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in response.aiter_bytes():
                        total = _collect(chunk, chunks, total, request, deadline)
                    content = b"".join(chunks)
            finally:
                await response.aclose()
        except TRANSPORT_ERRORS as error:
            failure = wrap_transport_error(error, request.timeout)
            if failure is error:
                raise
            raise failure from error

        return response.status_code, response.headers, parse_body(response.status_code, content)

    async def close(self) -> None:
        if self.owns_client:
            await self.client.aclose()
