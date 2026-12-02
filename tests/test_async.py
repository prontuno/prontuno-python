"""The async client shares its logic with the sync client; these tests cover its own I/O path."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest

from prontuno import (
    ProntunoApiError,
    ProntunoConfigError,
    ProntunoConnectionError,
    ProntunoTimeoutError,
)
from prontuno import _http as http_module
from tests.helpers import BASE, api_error, json_response, make_async_client, page, sequence

EMAIL: Any = {"from": "a@example.com", "to": "b@example.com", "subject": "Hi", "text": "Hi"}


async def collect(iterator: AsyncIterator[Any]) -> list[Any]:
    return [item async for item in iterator]


async def test_every_resource_method() -> None:
    def responder(_attempt: int, request: httpx.Request) -> httpx.Response:
        if request.method == "DELETE":
            return httpx.Response(204)
        if request.method == "GET" and request.url.path.split("/")[-1] in (
            "emails",
            "attachments",
            "domains",
            "suppressions",
            "webhooks",
            "api-keys",
            "smtp-credentials",
        ):
            return json_response(page([{"id": "item"}]))
        return json_response({"id": "item"})

    recorder, client = make_async_client(responder, sending_key="send", management_key="manage")

    await client.emails.send(EMAIL, idempotency_key="idem")
    await client.emails.send_batch(
        [{**EMAIL, "attachments": [{"filename": "a.txt", "content": b"hi"}]}]
    )
    await client.emails.retrieve("email_1")
    await client.emails.list(status="sent")
    assert await collect(client.emails.list_all(domain_id="dom_1")) == [{"id": "item"}]
    await client.emails.attachments.list("email_1", limit=1)
    assert await collect(client.emails.attachments.list_all("email_1")) == [{"id": "item"}]
    await client.emails.attachments.retrieve("email_1", "att_1")
    await client.domains.create({"domain": "mg.example.com"})
    await client.domains.retrieve("dom_1")
    await client.domains.list()
    assert await collect(client.domains.list_all()) == [{"id": "item"}]
    await client.suppressions.create({"email": "x@example.com"})
    await client.suppressions.retrieve("x@example.com")
    assert await client.suppressions.delete("x@example.com") is None
    await client.suppressions.list(email="x@example.com")
    assert await collect(client.suppressions.list_all()) == [{"id": "item"}]
    await client.webhooks.create(
        {"name": "n", "url": "https://example.com/h", "events": ["email.sent"]}
    )
    await client.webhooks.retrieve("whk_1")
    await client.webhooks.update("whk_1", {"is_enabled": False})
    await client.webhooks.rotate_secret("whk_1")
    assert await client.webhooks.delete("whk_1") is None
    await client.webhooks.list()
    assert await collect(client.webhooks.list_all()) == [{"id": "item"}]
    await client.api_keys.create({"name": "Admin", "type": "management"})
    await client.api_keys.retrieve("key_1")
    assert await client.api_keys.revoke("key_1") is None
    await client.api_keys.list(type="mcp")
    assert await collect(client.api_keys.list_all(status="all")) == [{"id": "item"}]
    await client.smtp_credentials.create({"name": "n", "domain_id": "dom_1"})
    await client.smtp_credentials.retrieve("smtp_1")
    await client.smtp_credentials.reset_password("smtp_1")
    assert await client.smtp_credentials.revoke("smtp_1") is None
    await client.smtp_credentials.list(status="revoked")
    assert await collect(client.smtp_credentials.list_all()) == [{"id": "item"}]
    await client.usage.retrieve()

    assert [line.replace(BASE, "") for line in recorder.lines] == [
        "POST /emails",
        "POST /emails/batch",
        "GET /emails/email_1",
        "GET /emails?status=sent",
        "GET /emails?domain_id=dom_1",
        "GET /emails/email_1/attachments?limit=1",
        "GET /emails/email_1/attachments",
        "GET /emails/email_1/attachments/att_1",
        "POST /domains",
        "GET /domains/dom_1",
        "GET /domains",
        "GET /domains",
        "POST /suppressions",
        "GET /suppressions/x%40example.com",
        "DELETE /suppressions/x%40example.com",
        "GET /suppressions?email=x%40example.com",
        "GET /suppressions",
        "POST /webhooks",
        "GET /webhooks/whk_1",
        "PATCH /webhooks/whk_1",
        "POST /webhooks/whk_1/rotate-secret",
        "DELETE /webhooks/whk_1",
        "GET /webhooks",
        "GET /webhooks",
        "POST /api-keys",
        "GET /api-keys/key_1",
        "DELETE /api-keys/key_1",
        "GET /api-keys?type=mcp",
        "GET /api-keys?status=all",
        "POST /smtp-credentials",
        "GET /smtp-credentials/smtp_1",
        "POST /smtp-credentials/smtp_1/reset-password",
        "DELETE /smtp-credentials/smtp_1",
        "GET /smtp-credentials?status=revoked",
        "GET /smtp-credentials",
        "GET /usage",
    ]
    assert recorder.auth()[:2] == ["Bearer send", "Bearer send"]
    assert set(recorder.auth()[2:]) == {"Bearer manage"}
    assert recorder.calls[0].headers["idempotency-key"] == "idem"
    assert recorder.body(1)["emails"][0]["attachments"][0] == {
        "filename": "a.txt",
        "content": "aGk=",
        "encoding": "base64",
    }
    assert client.last_response is not None


async def test_retries_and_records_metadata(sleeps: list[float]) -> None:
    recorder, client = make_async_client(
        sequence(
            api_error(503, "down", headers={"Retry-After": "2"}),
            json_response({"id": "email_1"}, headers={"x-request-id": "req_1"}),
        )
    )
    assert await client.emails.retrieve("email_1") == {"id": "email_1"}
    assert len(recorder.calls) == 2
    assert sleeps == [2.0]
    assert client.last_response is not None
    assert client.last_response.request_id == "req_1"


async def test_retries_network_errors_and_treats_gone_deletes_as_success() -> None:
    def responder(attempt: int, _request: httpx.Request) -> httpx.Response:
        if attempt == 1:
            raise httpx.ConnectError("refused")
        return api_error(404, "not_found")

    recorder, client = make_async_client(responder)
    assert await client.webhooks.delete("whk_1") is None
    assert len(recorder.calls) == 2


async def test_does_not_retry_unsafe_requests() -> None:
    recorder, client = make_async_client(lambda *_: api_error(500, "boom"))
    with pytest.raises(ProntunoApiError):
        await client.emails.send(EMAIL)
    with pytest.raises(ProntunoApiError):
        await client.webhooks.update("whk_1", {"name": "x"})
    assert len(recorder.calls) == 2


async def test_maps_timeouts() -> None:
    def responder(*_: object) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    recorder, client = make_async_client(responder, timeout=3)
    with pytest.raises(ProntunoTimeoutError, match="after 3s"):
        await client.domains.create({"domain": "example.com"})
    assert len(recorder.calls) == 1


async def test_enforces_the_response_size_limit() -> None:
    async def body() -> AsyncIterator[bytes]:
        yield b"x" * 20
        yield b"x" * 20

    recorder, client = make_async_client(
        lambda *_: httpx.Response(200, content=body()), max_response_size=32
    )
    with pytest.raises(ProntunoConnectionError, match="maximum size of 32 bytes"):
        await client.emails.retrieve("email_1")
    assert len(recorder.calls) == 1


async def test_enforces_the_declared_response_size() -> None:
    _, client = make_async_client(
        lambda *_: httpx.Response(200, content=b"{}", headers={"Content-Length": "999"}),
        max_response_size=32,
    )
    with pytest.raises(ProntunoConnectionError, match="maximum size"):
        await client.emails.retrieve("email_1")


async def test_applies_the_timeout_to_reading_the_body(monkeypatch: pytest.MonkeyPatch) -> None:
    async def body() -> AsyncIterator[bytes]:
        yield b"{}"

    clock = iter([0.0, 5.0])
    monkeypatch.setattr(http_module, "_monotonic", lambda: next(clock))
    _, client = make_async_client(
        lambda *_: httpx.Response(200, content=body()), timeout=1, max_retries=0
    )
    with pytest.raises(ProntunoTimeoutError):
        await client.emails.retrieve("email_1")


async def test_rejects_invalid_successful_responses() -> None:
    _, client = make_async_client(lambda *_: httpx.Response(200), max_retries=0)
    with pytest.raises(ProntunoConnectionError, match="empty response"):
        await client.emails.retrieve("email_1")


async def test_returns_none_for_204() -> None:
    _, client = make_async_client(sequence(None))
    assert await client.api_keys.revoke("key_1") is None


async def test_missing_keys_fail_before_any_request() -> None:
    recorder, client = make_async_client(
        lambda *_: json_response({}), api_key=None, management_key="m"
    )
    with pytest.raises(ProntunoConfigError, match="POST /emails requires a sending API key"):
        await client.emails.send(EMAIL)
    with pytest.raises(ProntunoConfigError, match="A webhook identifier is required"):
        await client.webhooks.retrieve("..")
    assert recorder.calls == []


async def test_pagination_guards() -> None:
    _, client = make_async_client(lambda *_: json_response(page([], has_more=True)))
    with pytest.raises(ProntunoConnectionError, match="without a next cursor"):
        await collect(client.emails.list_all())
    with pytest.raises(ProntunoConfigError, match="max_pages"):
        await collect(client.emails.list_all(max_pages=0))
