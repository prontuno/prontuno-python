from __future__ import annotations

from typing import Any

import httpx
import pytest

from prontuno import ProntunoApiError, ProntunoConfigError
from prontuno.types import EmailInput
from tests.helpers import BASE, json_response, make_client, page, sequence

WEBHOOK: Any = {
    "id": "whk_1",
    "name": "Production",
    "url": "https://example.com/hooks",
    "events": ["email.delivered"],
    "domain_id": None,
    "is_global": True,
    "is_enabled": True,
    "created_at": "2026-06-28T11:20:58.412Z",
}

API_KEY: Any = {
    "id": "key_01kfzeb03ae59a98z11nhxnrkj",
    "name": "Production sender",
    "type": "sending",
    "scopes": ["email:send"],
    "domain_id": "dom_01kfzeb03ae59a98z11nhxnrkk",
    "domain": "mg.example.com",
    "status": "active",
    "created_via": "api",
    "created_at": "2026-10-15T10:00:00.000Z",
    "last_used_at": None,
    "expires_at": None,
    "revoked_at": None,
}

SMTP: Any = {
    "id": "smtp_01kfzeb03ae59a98z11nhxnrkm",
    "name": "Legacy app",
    "domain_id": "dom_01kfzeb03ae59a98z11nhxnrkk",
    "domain": "mg.example.com",
    "username": "pno_smtp_01kfzeb03ae59a98z11nhxnrkn",
    "status": "active",
    "created_via": "api",
    "created_at": "2026-10-15T10:00:00.000Z",
    "last_used_at": None,
    "revoked_at": None,
}

ATTACHMENT: Any = {
    "id": "att_01kfzeb03ae59a98z11nhxnrkp",
    "filename": "invoice.pdf",
    "content_type": "application/pdf",
    "size": 48213,
    "sha256": "a" * 64,
    "content_id": None,
    "content_disposition": "attachment",
    "download_url": "https://files.example.com/sent/att_01kfzeb03ae59a98z11nhxnrkp?token=abc",
    "expires_at": "2026-10-18T13:00:00.000Z",
}

USAGE: Any = {
    "subscription": {
        "plan": "standard",
        "status": "active",
        "is_active": True,
        "period_start": "2026-10-01T00:00:00.000Z",
        "period_end": "2026-11-01T00:00:00.000Z",
        "cancel_at_period_end": False,
        "recipients_included": 500000,
        "recipients_used": 128450,
        "recipients_remaining": 371550,
    },
    "credits": {"balance": 25000, "expires_at": "2027-10-01T00:00:00.000Z"},
    "limits": {
        "domains": {"used": 12, "limit": 1000},
        "shared_teams": {"used": 2, "limit": 5},
        "api_keys": {"used": 8, "limit": 1000},
        "smtp_credentials": {"used": 3, "limit": 1000},
    },
}


class TestEmails:
    def test_sends_with_auth_idempotency_headers_and_binary_attachments(self) -> None:
        recorder, client = make_client(
            sequence(
                json_response(
                    {"emails": [{"id": "email_123", "to": "ada@example.com"}]},
                    202,
                    {
                        "x-request-id": "req_123",
                        "RateLimit-Limit": "100",
                        "RateLimit-Remaining": "99",
                        "RateLimit-Reset": "42",
                    },
                )
            ),
            api_key="  pno_sk_test  ",
            base_url="https://example.test/v1/",
        )
        email: EmailInput = {
            "from": "Prontuno <hello@example.com>",
            "to": "ada@example.com",
            "subject": "Welcome",
            "text": "Hello",
            "attachments": [{"filename": "hello.txt", "content": b"hello"}],
        }

        result = client.emails.send(
            email, idempotency_key="send_123", headers={"X-Correlation-Id": "job_1"}
        )

        request = recorder.calls[0]
        assert str(request.url) == "https://example.test/v1/emails"
        assert request.headers["authorization"] == "Bearer pno_sk_test"
        assert request.headers["idempotency-key"] == "send_123"
        assert request.headers["content-type"] == "application/json"
        assert request.headers["accept"] == "application/json"
        assert request.headers["x-correlation-id"] == "job_1"
        assert recorder.body(0)["attachments"] == [
            {"filename": "hello.txt", "content": "aGVsbG8=", "encoding": "base64"}
        ]
        assert email["attachments"][0]["content"] == b"hello", "input must not be mutated"
        assert result["emails"][0]["id"] == "email_123"
        assert client.last_response is not None
        assert client.last_response.request_id == "req_123"
        assert client.last_response.rate_limit.limit == 100
        assert client.last_response.rate_limit.remaining == 99
        assert client.last_response.rate_limit.reset == 42

    def test_sdk_headers_take_precedence_over_custom_headers(self) -> None:
        recorder, client = make_client(sequence(json_response({"id": "email_1"})))
        client.emails.retrieve(
            "email_1", headers={"Authorization": "Bearer other", "User-Agent": "x"}
        )
        assert recorder.calls[0].headers["authorization"] == "Bearer test"
        assert recorder.calls[0].headers["user-agent"].startswith("prontuno-python/")
        assert "content-type" not in recorder.calls[0].headers
        assert "idempotency-key" not in recorder.calls[0].headers

    def test_sends_a_batch_and_normalizes_every_attachment_kind(self) -> None:
        recorder, client = make_client(sequence(json_response({"emails": [[]]}, 202)))

        client.emails.send_batch(
            [
                {
                    "from": "a@example.com",
                    "to": ["b@example.com", "c@example.com"],
                    "subject": "Hi",
                    "html": "<p>Hi</p>",
                    "attachments": [
                        {"filename": "a.txt", "content": "aGk=", "encoding": "base64"},
                        {"filename": "b.txt", "content": bytearray(b"hi")},
                        {"filename": "c.txt", "content": memoryview(b"hi")},
                        {"filename": "d.txt", "content": "hi", "encoding": "utf8"},
                    ],
                },
                {"from": "a@example.com", "to": "d@example.com", "subject": "Yo", "text": "Yo"},
            ],
            idempotency_key="batch-1",
        )

        assert recorder.lines == [f"POST {BASE}/emails/batch"]
        assert recorder.calls[0].headers["idempotency-key"] == "batch-1"
        emails = recorder.body(0)["emails"]
        assert emails[0]["attachments"] == [
            {"filename": "a.txt", "content": "aGk=", "encoding": "base64"},
            {"filename": "b.txt", "content": "aGk=", "encoding": "base64"},
            {"filename": "c.txt", "content": "aGk=", "encoding": "base64"},
            {"filename": "d.txt", "content": "hi", "encoding": "utf8"},
        ]
        assert emails[1] == {
            "from": "a@example.com",
            "to": "d@example.com",
            "subject": "Yo",
            "text": "Yo",
        }

    def test_serializes_unicode_without_escaping(self) -> None:
        recorder, client = make_client(sequence(json_response({"emails": []}, 202)))
        client.emails.send(
            {"from": "a@example.com", "to": "b@example.com", "subject": "Olá ✓", "text": "Hi"}
        )
        assert "Olá ✓".encode() in recorder.calls[0].content

    def test_retrieves_an_email_with_bodies_and_attachments(self) -> None:
        body = {"id": "email_1", "text": "Hi", "html": None, "attachments": [ATTACHMENT]}
        recorder, client = make_client(sequence(json_response(body)))

        email = client.emails.retrieve("email_1")

        assert email["text"] == "Hi"
        assert email["attachments"][0]["download_url"] == ATTACHMENT["download_url"]
        assert recorder.lines == [f"GET {BASE}/emails/email_1"]

    def test_builds_list_filters(self) -> None:
        recorder, client = make_client(sequence(json_response(page([{"id": "email_1"}]))))

        result = client.emails.list(
            limit=50, cursor="c1", status="delivered", domain_id="dom_01", timeout=5
        )

        assert result["data"] == [{"id": "email_1"}]
        assert recorder.lines == [
            f"GET {BASE}/emails?limit=50&cursor=c1&domain_id=dom_01&status=delivered"
        ]

    def test_list_all_pages_through_filtered_results(self) -> None:
        recorder, client = make_client(
            sequence(
                json_response(page([{"id": "email_1"}], has_more=True, next_cursor="next")),
                json_response(page([{"id": "email_2"}])),
            )
        )

        ids = [email["id"] for email in client.emails.list_all(limit=1, status="bounced")]

        assert ids == ["email_1", "email_2"]
        assert recorder.lines == [
            f"GET {BASE}/emails?limit=1&status=bounced",
            f"GET {BASE}/emails?limit=1&cursor=next&status=bounced",
        ]


class TestEmailAttachments:
    def test_lists_one_page(self) -> None:
        pending = {**ATTACHMENT, "id": "att_2", "download_url": None, "expires_at": None}
        recorder, client = make_client(sequence(json_response(page([ATTACHMENT, pending]))))

        result = client.emails.attachments.list("email_1", limit=2, cursor="c1")

        assert [item["download_url"] for item in result["data"]] == [
            ATTACHMENT["download_url"],
            None,
        ]
        assert recorder.lines == [f"GET {BASE}/emails/email_1/attachments?limit=2&cursor=c1"]

    def test_iterates_across_pages(self) -> None:
        recorder, client = make_client(
            sequence(
                json_response(page([ATTACHMENT], has_more=True, next_cursor="c2")),
                json_response(page([{**ATTACHMENT, "id": "att_2"}])),
            )
        )

        ids = [item["id"] for item in client.emails.attachments.list_all("email_1", limit=1)]

        assert ids == [ATTACHMENT["id"], "att_2"]
        assert recorder.lines[1] == f"GET {BASE}/emails/email_1/attachments?limit=1&cursor=c2"

    def test_retrieves_one_attachment_and_encodes_identifiers(self) -> None:
        recorder, client = make_client(sequence(json_response(ATTACHMENT)))

        result = client.emails.attachments.retrieve("email_1", "att_01/x")

        assert result["sha256"] == ATTACHMENT["sha256"]
        assert recorder.lines == [f"GET {BASE}/emails/email_1/attachments/att_01%2Fx"]

    def test_retries_temporary_storage_outages(self) -> None:
        outage = json_response(
            {
                "error": {
                    "code": "storage_unavailable",
                    "message": "The email content is temporarily unavailable",
                    "retryable": True,
                    "suggested_action": "retry_later",
                }
            },
            503,
            {"Retry-After": "0"},
        )
        recorder, client = make_client(sequence(outage, json_response(ATTACHMENT)))

        assert client.emails.attachments.retrieve("email_1", "att_1")["id"] == ATTACHMENT["id"]
        assert len(recorder.calls) == 2

    def test_surfaces_unfinished_uploads_without_retrying(self) -> None:
        recorder, client = make_client(
            sequence(
                json_response(
                    {
                        "error": {
                            "code": "attachment_unavailable",
                            "message": "Storage is incomplete",
                            "retryable": False,
                            "suggested_action": "contact_support",
                        }
                    },
                    403,
                )
            )
        )

        with pytest.raises(ProntunoApiError) as excinfo:
            client.emails.attachments.retrieve("email_1", "att_2")

        assert excinfo.value.status == 403
        assert excinfo.value.code == "attachment_unavailable"
        assert excinfo.value.retryable is False
        assert excinfo.value.suggested_action == "contact_support"
        assert len(recorder.calls) == 1


class TestDomainsAndSuppressions:
    def test_domain_calls(self) -> None:
        recorder, client = make_client(
            sequence(
                json_response({"id": "dom_1", "dns_records": []}, 201),
                json_response({"id": "dom_1"}),
                json_response(page([{"id": "dom_1"}])),
            )
        )

        assert client.domains.create({"domain": "mg.example.com"})["id"] == "dom_1"
        client.domains.retrieve("dom_1")
        client.domains.list(limit=10)

        assert recorder.lines == [
            f"POST {BASE}/domains",
            f"GET {BASE}/domains/dom_1",
            f"GET {BASE}/domains?limit=10",
        ]
        assert recorder.body(0) == {"domain": "mg.example.com"}

    def test_domain_list_all_resumes_from_a_starting_cursor(self) -> None:
        recorder, client = make_client(sequence(json_response(page([{"id": "dom_2"}]))))

        assert list(client.domains.list_all(cursor="start")) == [{"id": "dom_2"}]
        assert recorder.lines == [f"GET {BASE}/domains?cursor=start"]

    def test_suppression_calls_percent_encode_emails(self) -> None:
        suppression = {"id": "sup_1", "email": "user+tag@example.com"}
        recorder, client = make_client(
            sequence(
                json_response(suppression, 201),
                json_response(suppression),
                None,
                json_response(page([suppression])),
                json_response(page([suppression])),
            )
        )

        client.suppressions.create({"email": "user+tag@example.com"})
        client.suppressions.retrieve("user+tag@example.com")
        assert client.suppressions.delete("x@example.com") is None
        client.suppressions.list(email="user+tag@example.com")
        assert list(client.suppressions.list_all(limit=5)) == [suppression]

        assert recorder.lines == [
            f"POST {BASE}/suppressions",
            f"GET {BASE}/suppressions/user%2Btag%40example.com",
            f"DELETE {BASE}/suppressions/x%40example.com",
            f"GET {BASE}/suppressions?email=user%2Btag%40example.com",
            f"GET {BASE}/suppressions?limit=5",
        ]
        assert recorder.body(0) == {"email": "user+tag@example.com"}


class TestWebhooks:
    def test_creates_retrieves_updates_rotates_and_deletes(self) -> None:
        recorder, client = make_client(
            sequence(
                json_response({**WEBHOOK, "secret": "whsec_1"}, 201),
                json_response(WEBHOOK),
                json_response({**WEBHOOK, "is_enabled": False}),
                json_response({"id": "whk_1", "secret": "whsec_2"}),
                None,
            )
        )

        created = client.webhooks.create(
            {"name": "Production", "url": "https://example.com/hooks", "events": ["email.sent"]}
        )
        assert created["secret"] == "whsec_1"
        assert client.webhooks.retrieve("whk_1")["id"] == "whk_1"
        assert client.webhooks.update("whk_1", {"is_enabled": False})["is_enabled"] is False
        assert client.webhooks.rotate_secret("whk_1")["secret"] == "whsec_2"
        assert client.webhooks.delete("whk_1") is None

        assert recorder.lines == [
            f"POST {BASE}/webhooks",
            f"GET {BASE}/webhooks/whk_1",
            f"PATCH {BASE}/webhooks/whk_1",
            f"POST {BASE}/webhooks/whk_1/rotate-secret",
            f"DELETE {BASE}/webhooks/whk_1",
        ]
        assert recorder.body(2) == {"is_enabled": False}
        assert recorder.body(3) is None
        assert "content-type" not in recorder.calls[3].headers

    def test_sends_is_global_with_domain_id_when_switching_scope(self) -> None:
        recorder, client = make_client(sequence(json_response(WEBHOOK), json_response(WEBHOOK)))

        client.webhooks.update("whk_1", {"is_global": False, "domain_id": "dom_1"})
        client.webhooks.update("whk_1", {"is_global": True, "domain_id": None})

        assert [recorder.body(0), recorder.body(1)] == [
            {"is_global": False, "domain_id": "dom_1"},
            {"is_global": True, "domain_id": None},
        ]

    def test_lists_webhooks_across_pages(self) -> None:
        recorder, client = make_client(
            sequence(
                json_response(page([WEBHOOK], has_more=True, next_cursor="c2")),
                json_response(page([{**WEBHOOK, "id": "whk_2"}])),
                json_response(page([WEBHOOK])),
            )
        )

        assert [item["id"] for item in client.webhooks.list_all(limit=1)] == ["whk_1", "whk_2"]
        client.webhooks.list(cursor="c9")
        assert recorder.lines == [
            f"GET {BASE}/webhooks?limit=1",
            f"GET {BASE}/webhooks?limit=1&cursor=c2",
            f"GET {BASE}/webhooks?cursor=c9",
        ]


class TestApiKeys:
    def test_creates_retrieves_and_revokes(self) -> None:
        recorder, client = make_client(
            sequence(
                json_response({**API_KEY, "key": "pno_sk_secret"}, 201),
                json_response(API_KEY),
                None,
            )
        )

        created = client.api_keys.create(
            {"name": "Production sender", "type": "sending", "domain_id": API_KEY["domain_id"]}
        )
        assert created["key"] == "pno_sk_secret"
        assert client.api_keys.retrieve(API_KEY["id"])["scopes"] == ["email:send"]
        assert client.api_keys.revoke(API_KEY["id"]) is None

        assert recorder.lines == [
            f"POST {BASE}/api-keys",
            f"GET {BASE}/api-keys/{API_KEY['id']}",
            f"DELETE {BASE}/api-keys/{API_KEY['id']}",
        ]
        assert recorder.body(0) == {
            "name": "Production sender",
            "type": "sending",
            "domain_id": API_KEY["domain_id"],
        }

    def test_creates_mcp_and_management_keys(self) -> None:
        recorder, client = make_client(
            sequence(
                json_response({**API_KEY, "type": "mcp", "key": "a"}, 201),
                json_response({**API_KEY, "type": "management", "key": "b"}, 201),
            )
        )

        client.api_keys.create(
            {"name": "Agent", "type": "mcp", "allow_email_sending": True, "domain_id": "dom_1"}
        )
        client.api_keys.create({"name": "Admin", "type": "management"})

        assert recorder.body(0) == {
            "name": "Agent",
            "type": "mcp",
            "allow_email_sending": True,
            "domain_id": "dom_1",
        }
        assert recorder.body(1) == {"name": "Admin", "type": "management"}

    def test_lists_with_status_and_type_filters_across_pages(self) -> None:
        recorder, client = make_client(
            sequence(
                json_response(page([API_KEY], has_more=True, next_cursor="c2")),
                json_response(page([{**API_KEY, "id": "key_2"}])),
                json_response(page([])),
            )
        )

        ids = [key["id"] for key in client.api_keys.list_all(limit=1, status="all", type="sending")]
        client.api_keys.list(status="revoked")

        assert ids == [API_KEY["id"], "key_2"]
        assert recorder.lines == [
            f"GET {BASE}/api-keys?limit=1&status=all&type=sending",
            f"GET {BASE}/api-keys?limit=1&cursor=c2&status=all&type=sending",
            f"GET {BASE}/api-keys?status=revoked",
        ]

    def test_surfaces_already_revoked_conflicts(self) -> None:
        _, client = make_client(
            sequence(
                json_response(
                    {
                        "error": {
                            "code": "already_revoked",
                            "message": "API key is already revoked.",
                            "retryable": False,
                        }
                    },
                    409,
                )
            )
        )

        with pytest.raises(ProntunoApiError) as excinfo:
            client.api_keys.revoke(API_KEY["id"])
        assert excinfo.value.status == 409
        assert excinfo.value.code == "already_revoked"
        assert str(excinfo.value) == "API key is already revoked."


class TestSmtpCredentials:
    def test_creates_retrieves_resets_and_revokes(self) -> None:
        recorder, client = make_client(
            sequence(
                json_response({**SMTP, "password": "first"}, 201),
                json_response(SMTP),
                json_response({**SMTP, "password": "second"}),
                None,
            )
        )

        created = client.smtp_credentials.create(
            {"name": "Legacy app", "domain_id": SMTP["domain_id"]}
        )
        assert created["password"] == "first"
        assert client.smtp_credentials.retrieve(SMTP["id"])["name"] == "Legacy app"
        assert client.smtp_credentials.reset_password(SMTP["id"])["password"] == "second"
        assert client.smtp_credentials.revoke(SMTP["id"]) is None

        assert recorder.lines == [
            f"POST {BASE}/smtp-credentials",
            f"GET {BASE}/smtp-credentials/{SMTP['id']}",
            f"POST {BASE}/smtp-credentials/{SMTP['id']}/reset-password",
            f"DELETE {BASE}/smtp-credentials/{SMTP['id']}",
        ]
        assert recorder.body(0) == {"name": "Legacy app", "domain_id": SMTP["domain_id"]}
        assert recorder.body(2) is None

    def test_lists_with_a_status_filter(self) -> None:
        recorder, client = make_client(
            sequence(json_response(page([SMTP])), json_response(page([SMTP])))
        )

        result = client.smtp_credentials.list(limit=10, status="revoked")
        everything = list(client.smtp_credentials.list_all(status="all"))

        assert result["data"][0]["id"] == SMTP["id"]
        assert len(everything) == 1
        assert recorder.lines == [
            f"GET {BASE}/smtp-credentials?limit=10&status=revoked",
            f"GET {BASE}/smtp-credentials?status=all",
        ]


class TestUsage:
    def test_retrieves_usage_with_the_management_key(self) -> None:
        recorder, client = make_client(
            sequence(json_response(USAGE)), api_key=None, sending_key="s", management_key="m"
        )

        assert client.usage.retrieve() == USAGE
        assert recorder.lines == [f"GET {BASE}/usage"]
        assert recorder.auth() == ["Bearer m"]


class TestIdentifiers:
    @pytest.mark.parametrize("bad", ["", " ", ".", "..", None, 42])
    def test_rejects_empty_and_dot_segment_identifiers_before_any_request(self, bad: Any) -> None:
        recorder, client = make_client(lambda *_: json_response({}))

        with pytest.raises(ProntunoConfigError, match="A webhook identifier is required"):
            client.webhooks.delete(bad)
        with pytest.raises(ProntunoConfigError, match="An attachment identifier is required"):
            client.emails.attachments.retrieve("email_1", bad)
        with pytest.raises(ProntunoConfigError, match="An API key identifier is required"):
            client.api_keys.revoke(bad)
        with pytest.raises(ProntunoConfigError, match="An SMTP credential identifier"):
            client.smtp_credentials.retrieve(bad)
        with pytest.raises(ProntunoConfigError, match="A suppression identifier"):
            client.suppressions.retrieve(bad)
        with pytest.raises(ProntunoConfigError, match="A domain identifier"):
            client.domains.retrieve(bad)
        with pytest.raises(ProntunoConfigError, match="An email identifier"):
            client.emails.retrieve(bad)
        assert recorder.calls == []

    def test_encodes_like_encode_uri_component(self) -> None:
        recorder, client = make_client(lambda *_: json_response({}))
        client.emails.retrieve("a b/c?d#e!~*'()é")
        assert recorder.calls[0].url.raw_path == b"/v1/emails/a%20b%2Fc%3Fd%23e!~*'()%C3%A9"

    def test_dots_inside_identifiers_are_allowed(self) -> None:
        recorder, client = make_client(lambda *_: json_response({}))
        client.suppressions.retrieve("first.last@example.com")
        assert recorder.lines == [f"GET {BASE}/suppressions/first.last%40example.com"]


def test_query_booleans_are_lowercase() -> None:
    from prontuno._base import _build_url

    assert _build_url(BASE, "/x", {"a": True, "b": False, "c": None}) == f"{BASE}/x?a=true&b=false"


def test_custom_http_client_receives_the_request() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return json_response({"id": "dom_1"})

    from prontuno import Prontuno

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        Prontuno("test", http_client=http_client).domains.retrieve("dom_1")
    assert len(seen) == 1
