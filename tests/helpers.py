"""Shared helpers for building mocked clients."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

from prontuno import AsyncProntuno, Prontuno

Responder = Callable[[int, httpx.Request], httpx.Response]

BASE = "https://api.prontuno.net/v1"


def json_response(
    body: Any, status: int = 200, headers: dict[str, str] | None = None
) -> httpx.Response:
    return httpx.Response(status, json=body, headers=headers)


def api_error(
    status: int, code: str, *, retryable: bool | None = None, headers: dict[str, str] | None = None
) -> httpx.Response:
    error: dict[str, Any] = {"code": code, "message": "Failed"}
    if retryable is not None:
        error["retryable"] = retryable
    return json_response({"error": error}, status, headers)


def page(items: list[Any], *, has_more: bool = False, next_cursor: str | None = None) -> Any:
    return {
        "data": items,
        "pagination": {"limit": len(items) or 1, "has_more": has_more, "next_cursor": next_cursor},
    }


@dataclass
class Recorder:
    responder: Responder
    calls: list[httpx.Request] = field(default_factory=list)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        return self.responder(len(self.calls), request)

    @property
    def lines(self) -> list[str]:
        return [f"{call.method} {call.url}" for call in self.calls]

    def body(self, index: int) -> Any:
        content = self.calls[index].content
        return json.loads(content) if content else None

    def auth(self) -> list[str | None]:
        return [call.headers.get("authorization") for call in self.calls]


def sequence(*responses: httpx.Response | None) -> Responder:
    """Returns the given responses in order; None means 204 No Content."""
    queue = list(responses)

    def responder(_attempt: int, _request: httpx.Request) -> httpx.Response:
        response = queue.pop(0)
        return httpx.Response(204) if response is None else response

    return responder


def always(response: Callable[[], httpx.Response]) -> Responder:
    return lambda _attempt, _request: response()


def make_client(responder: Responder, **options: Any) -> tuple[Recorder, Prontuno]:
    recorder = Recorder(responder)
    options.setdefault("api_key", "test")
    http_client = httpx.Client(transport=httpx.MockTransport(recorder.handle))
    return recorder, Prontuno(http_client=http_client, **options)


def make_async_client(responder: Responder, **options: Any) -> tuple[Recorder, AsyncProntuno]:
    recorder = Recorder(responder)
    options.setdefault("api_key", "test")
    http_client = httpx.AsyncClient(transport=httpx.MockTransport(recorder.handle))
    return recorder, AsyncProntuno(http_client=http_client, **options)
