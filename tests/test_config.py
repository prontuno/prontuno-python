from __future__ import annotations

from typing import Any

import httpx
import pytest

from prontuno import AsyncProntuno, Prontuno, ProntunoConfigError
from tests.helpers import BASE, json_response, make_async_client, make_client, page

EMAIL: Any = {"from": "a@example.com", "to": "b@example.com", "subject": "Hi", "text": "Hi"}


def ok_for_method(_attempt: int, request: httpx.Request) -> httpx.Response:
    if request.method == "POST":
        return json_response({"emails": []}, 202)
    return json_response(page([]))


class TestKeys:
    def test_sends_with_the_sending_key_and_manages_with_the_management_key(self) -> None:
        recorder, client = make_client(
            ok_for_method, api_key=None, sending_key="send", management_key="manage"
        )

        client.emails.send(EMAIL)
        client.emails.send_batch([EMAIL])
        client.emails.list()
        client.domains.list()

        assert [line.replace(BASE, "") for line in recorder.lines] == [
            "POST /emails",
            "POST /emails/batch",
            "GET /emails",
            "GET /domains",
        ]
        assert recorder.auth() == [
            "Bearer send",
            "Bearer send",
            "Bearer manage",
            "Bearer manage",
        ]

    def test_uses_a_single_api_key_for_every_request(self) -> None:
        recorder, client = make_client(ok_for_method, api_key=" shared ")

        client.emails.send(EMAIL)
        client.webhooks.list()

        assert recorder.auth() == ["Bearer shared", "Bearer shared"]

    def test_accepts_the_api_key_positionally(self) -> None:
        client = Prontuno("pno_test")
        assert client.base_url == BASE
        client.close()

    def test_role_specific_keys_override_api_key(self) -> None:
        recorder, client = make_client(ok_for_method, api_key="shared", sending_key="send")

        client.emails.send(EMAIL)
        client.suppressions.list()

        assert recorder.auth() == ["Bearer send", "Bearer shared"]

    def test_fails_before_any_request_when_the_needed_key_is_missing(self) -> None:
        recorder, send_only = make_client(ok_for_method, api_key=None, sending_key="send")
        _, manage_only = make_client(ok_for_method, api_key=None, management_key="manage")

        with pytest.raises(ProntunoConfigError) as excinfo:
            send_only.domains.list()
        assert str(excinfo.value) == (
            "GET /domains requires a management API key; "
            "pass management_key (or api_key) when creating the client"
        )
        with pytest.raises(ProntunoConfigError, match="requires a management API key"):
            send_only.emails.retrieve("email_1")
        with pytest.raises(ProntunoConfigError, match="requires a management API key"):
            send_only.usage.retrieve()
        with pytest.raises(
            ProntunoConfigError,
            match=r"GET /emails/email_1/attachments requires a management API key",
        ):
            send_only.emails.attachments.list("email_1")
        with pytest.raises(
            ProntunoConfigError, match="POST /emails requires a sending API key; pass sending_key"
        ):
            manage_only.emails.send(EMAIL)
        assert recorder.calls == []

    def test_treats_blank_keys_as_unset(self) -> None:
        recorder, client = make_client(
            ok_for_method, api_key="", sending_key="  ", management_key="manage"
        )

        with pytest.raises(ProntunoConfigError, match="requires a sending API key"):
            client.emails.send(EMAIL)
        client.domains.list()
        assert recorder.auth() == ["Bearer manage"]

    @pytest.mark.parametrize(
        "options",
        [
            {},
            {"api_key": ""},
            {"api_key": "   "},
            {"api_key": "\t"},
            {"sending_key": " ", "management_key": None},
        ],
    )
    def test_requires_at_least_one_key(self, options: dict[str, Any]) -> None:
        with pytest.raises(ProntunoConfigError, match="api_key, sending_key, or management_key"):
            Prontuno(**options)

    def test_rejects_non_string_keys(self) -> None:
        with pytest.raises(ProntunoConfigError, match="management_key must be a string"):
            Prontuno(management_key=42)  # type: ignore[arg-type]

    def test_with_sending_key_switches_the_sending_key_and_keeps_everything_else(self) -> None:
        recorder, client = make_client(
            ok_for_method,
            api_key=None,
            sending_key="send-a",
            management_key="manage",
            app_info="my-app/1",
        )
        other = client.with_sending_key("send-b")

        other.emails.send(EMAIL)
        other.domains.list()
        client.emails.send(EMAIL)

        assert other is not client
        assert recorder.auth() == ["Bearer send-b", "Bearer manage", "Bearer send-a"]
        assert recorder.calls[0].headers["user-agent"].endswith(" my-app/1")
        for bad in (" ", None, 42):
            with pytest.raises(ProntunoConfigError):
                client.with_sending_key(bad)  # type: ignore[arg-type]

    def test_with_sending_key_on_a_single_key_client_keeps_that_key_for_management(self) -> None:
        recorder, client = make_client(ok_for_method, api_key="shared")
        other = client.with_sending_key("send")

        other.emails.send(EMAIL)
        other.domains.list()

        assert recorder.auth() == ["Bearer send", "Bearer shared"]

    def test_with_sending_key_shares_the_connection_pool_without_owning_it(self) -> None:
        client = Prontuno("test")
        other = client.with_sending_key("send")

        other.close()
        assert not client._transport.client.is_closed
        client.close()
        assert client._transport.client.is_closed

    async def test_async_with_sending_key(self) -> None:
        recorder, client = make_async_client(ok_for_method, sending_key="send-a")
        other = client.with_sending_key("send-b")

        await other.emails.send(EMAIL)
        await other.domains.list()

        assert recorder.auth() == ["Bearer send-b", "Bearer test"]
        assert isinstance(other, AsyncProntuno)
        with pytest.raises(ProntunoConfigError):
            client.with_sending_key("")


class TestBaseUrl:
    @pytest.mark.parametrize(
        "base_url",
        [
            "not a url",
            "ftp://api.example.com/v1",
            "api.example.com/v1",
            "http://localhost.example.com/v1",
            "http://example.test/v1",
            "https://",
            "https://api.example.com:99999/v1",
            "https://api.example.com/v1?x=1",
            "https://api.example.com/v1#frag",
        ],
    )
    def test_rejects_invalid_base_urls(self, base_url: str) -> None:
        with pytest.raises(ProntunoConfigError, match="base_url"):
            Prontuno("test", base_url=base_url)

    def test_rejects_non_string_base_urls(self) -> None:
        with pytest.raises(ProntunoConfigError, match="valid absolute URL"):
            Prontuno("test", base_url=42)  # type: ignore[arg-type]

    def test_explains_the_https_requirement(self) -> None:
        with pytest.raises(ProntunoConfigError, match="only allowed for loopback hosts"):
            Prontuno("test", base_url="http://example.test/v1")

    @pytest.mark.parametrize(
        ("base_url", "expected"),
        [
            ("HTTPS://api.example.com/v1", "https://api.example.com/v1"),
            ("https://api.example.com/v1/", "https://api.example.com/v1"),
            ("http://localhost:8000/v1", "http://localhost:8000/v1"),
            ("http://LOCALHOST:8000/v1", "http://LOCALHOST:8000/v1"),
            ("http://[::1]:8000/v1", "http://[::1]:8000/v1"),
            ("http://127.0.0.1:8000/v1", "http://127.0.0.1:8000/v1"),
        ],
    )
    def test_accepts_https_and_loopback_http(self, base_url: str, expected: str) -> None:
        assert Prontuno("test", base_url=base_url).base_url == expected

    def test_sends_requests_to_a_loopback_endpoint(self) -> None:
        recorder, client = make_client(
            lambda *_: json_response({"id": "email_1"}), base_url="http://127.0.0.1:3000/v1"
        )
        client.emails.retrieve("email_1")
        assert recorder.lines == ["GET http://127.0.0.1:3000/v1/emails/email_1"]

    def test_reads_prontuno_base_url_unless_base_url_is_given(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PRONTUNO_BASE_URL", " https://env.example.com/v1/ ")
        assert Prontuno("test").base_url == "https://env.example.com/v1"
        assert (
            Prontuno("test", base_url="https://option.example.com/v1").base_url
            == "https://option.example.com/v1"
        )

        monkeypatch.setenv("PRONTUNO_BASE_URL", "   ")
        assert Prontuno("test").base_url == BASE

        monkeypatch.setenv("PRONTUNO_BASE_URL", "http://env.example.com/v1")
        with pytest.raises(ProntunoConfigError, match="must use https"):
            Prontuno("test")

    def test_async_client_reads_the_environment_too(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PRONTUNO_BASE_URL", "https://env.example.com/v1")
        assert AsyncProntuno("test").base_url == "https://env.example.com/v1"


class TestOptions:
    @pytest.mark.parametrize(
        "options",
        [
            {"timeout": 0},
            {"timeout": -1},
            {"timeout": float("nan")},
            {"timeout": float("inf")},
            {"timeout": "30"},
            {"timeout": True},
            {"max_retries": -1},
            {"max_retries": 1.5},
            {"max_retries": True},
            {"max_response_size": 0},
            {"max_response_size": 1.5},
            {"max_response_size": False},
        ],
    )
    def test_rejects_invalid_client_options(self, options: dict[str, Any]) -> None:
        with pytest.raises(ProntunoConfigError):
            Prontuno("test", **options)
        with pytest.raises(ProntunoConfigError):
            AsyncProntuno("test", **options)

    def test_accepts_valid_options(self) -> None:
        client = Prontuno("test", timeout=5, max_retries=0, max_response_size=1)
        assert client._transport.config.timeout == 5.0
        assert client._transport.config.max_retries == 0
        assert client._transport.config.max_response_size == 1

    def test_rejects_invalid_per_request_options_before_sending(self) -> None:
        recorder, client = make_client(lambda *_: json_response({}))

        with pytest.raises(ProntunoConfigError, match="timeout"):
            client.emails.retrieve("email_1", timeout=-1)
        with pytest.raises(ProntunoConfigError, match="max_retries"):
            client.emails.retrieve("email_1", max_retries=-1)
        with pytest.raises(ProntunoConfigError, match="max_response_size"):
            client.emails.retrieve("email_1", max_response_size=0)
        assert recorder.calls == []

    def test_rejects_http_clients_of_the_wrong_kind(self) -> None:
        with pytest.raises(ProntunoConfigError, match=r"httpx\.Client"):
            Prontuno("test", http_client=httpx.AsyncClient())  # type: ignore[arg-type]
        with pytest.raises(ProntunoConfigError, match=r"httpx\.AsyncClient"):
            AsyncProntuno("test", http_client=httpx.Client())  # type: ignore[arg-type]


class TestUserAgent:
    @pytest.mark.parametrize(
        ("app_info", "expected"),
        [
            (None, "prontuno-python/0.1.0"),
            ("  ", "prontuno-python/0.1.0"),
            (" my-app/1.2.0 ", "prontuno-python/0.1.0 my-app/1.2.0"),
        ],
    )
    def test_adds_app_info_after_the_sdk_user_agent(
        self, app_info: str | None, expected: str
    ) -> None:
        recorder, client = make_client(lambda *_: json_response({"id": "dom_1"}), app_info=app_info)
        client.domains.retrieve("dom_1")
        assert recorder.calls[0].headers["user-agent"] == expected

    @pytest.mark.parametrize("app_info", ["my-app\r\nX-Injected: 1", "tab\there", "del\x7f", 42])
    def test_rejects_multi_line_or_non_string_app_info(self, app_info: Any) -> None:
        with pytest.raises(ProntunoConfigError, match="app_info must be a single-line string"):
            Prontuno("test", app_info=app_info)


class TestLifecycle:
    def test_sync_context_manager_closes_its_own_client(self) -> None:
        with Prontuno("test") as client:
            inner = client._transport.client
            assert repr(client) == f"Prontuno(base_url='{BASE}')"
        assert inner.is_closed

    def test_does_not_close_a_client_it_was_given(self) -> None:
        http_client = httpx.Client()
        with Prontuno("test", http_client=http_client):
            pass
        assert not http_client.is_closed
        http_client.close()

    async def test_async_context_manager_closes_its_own_client(self) -> None:
        async with AsyncProntuno("test") as client:
            inner = client._transport.client
            assert repr(client) == f"AsyncProntuno(base_url='{BASE}')"
        assert inner.is_closed

    async def test_async_does_not_close_a_client_it_was_given(self) -> None:
        http_client = httpx.AsyncClient()
        client = AsyncProntuno("test", http_client=http_client)
        await client.close()
        assert not http_client.is_closed
        await http_client.aclose()
