from __future__ import annotations

import hashlib
import hmac
import json
import time
from datetime import UTC, datetime
from typing import Any

import pytest

from prontuno import (
    AsyncProntuno,
    Prontuno,
    WebhookPayloadError,
    WebhookSignatureVerificationError,
    construct_webhook_event,
    verify_webhook_signature,
)

TIMESTAMP = 1_719_230_400
SECRET = "whsec_test"
BODY = json.dumps(
    {
        "event_id": "evt_123",
        "webhook_id": "whk_123",
        "type": "email.delivered",
        "created_at": "2026-06-28T11:20:58.412Z",
        "data": {"email_id": "email_123"},
    }
)


def digest(body: str | bytes, timestamp: int = TIMESTAMP, secret: str = SECRET) -> str:
    raw = body.encode() if isinstance(body, str) else body
    return hmac.new(secret.encode(), f"{timestamp}.".encode() + raw, hashlib.sha256).hexdigest()


def sign(body: str | bytes, timestamp: int = TIMESTAMP) -> str:
    return f"t={timestamp},v1={digest(body, timestamp)}"


def event_body(**fields: Any) -> str:
    event = {
        "event_id": "evt_1",
        "webhook_id": "whk_1",
        "type": "email.sent",
        "created_at": "2026-06-28T11:20:58.412Z",
        "data": {"email_id": "email_1"},
    }
    event.update(fields)
    return json.dumps(event)


class TestVerifySignature:
    def test_verifies_the_exact_raw_payload(self) -> None:
        assert verify_webhook_signature(BODY, sign(BODY), SECRET, now=TIMESTAMP) is True
        assert verify_webhook_signature(BODY.encode(), sign(BODY), SECRET, now=TIMESTAMP) is True
        assert verify_webhook_signature(
            bytearray(BODY.encode()), sign(BODY), SECRET, now=datetime.fromtimestamp(TIMESTAMP, UTC)
        )
        assert verify_webhook_signature(
            memoryview(BODY.encode()), sign(BODY), SECRET, now=float(TIMESTAMP)
        )

    def test_accepts_any_matching_v1_signature_and_whitespace(self) -> None:
        header = f"t={TIMESTAMP}, v1={'0' * 64}, v1={digest(BODY).upper()}"
        assert verify_webhook_signature(BODY, header, SECRET, now=TIMESTAMP)

    def test_ignores_unknown_schemes(self) -> None:
        header = f"v0=abc,t={TIMESTAMP},v1={digest(BODY)},x=1"
        assert verify_webhook_signature(BODY, header, SECRET, now=TIMESTAMP)

    def test_rejects_changed_payloads(self) -> None:
        with pytest.raises(WebhookSignatureVerificationError, match="does not match"):
            verify_webhook_signature(BODY + "\n", sign(BODY), SECRET, now=TIMESTAMP)

    def test_rejects_the_wrong_secret(self) -> None:
        with pytest.raises(WebhookSignatureVerificationError, match="does not match"):
            verify_webhook_signature(BODY, sign(BODY), "whsec_other", now=TIMESTAMP)

    def test_rejects_signatures_outside_the_tolerance_window(self) -> None:
        with pytest.raises(WebhookSignatureVerificationError, match="tolerance window"):
            verify_webhook_signature(BODY, sign(BODY), SECRET, now=TIMESTAMP + 301)
        with pytest.raises(WebhookSignatureVerificationError, match="tolerance window"):
            verify_webhook_signature(BODY, sign(BODY), SECRET, now=TIMESTAMP - 301)
        assert verify_webhook_signature(BODY, sign(BODY), SECRET, now=TIMESTAMP + 300)
        with pytest.raises(WebhookSignatureVerificationError, match="tolerance window"):
            verify_webhook_signature(BODY, sign(BODY), SECRET, now=TIMESTAMP + 11, tolerance=10)

    def test_uses_the_current_time_when_none_is_provided(self) -> None:
        now = int(time.time())
        assert verify_webhook_signature(BODY, sign(BODY, now), SECRET)
        with pytest.raises(WebhookSignatureVerificationError, match="tolerance window"):
            verify_webhook_signature(BODY, sign(BODY), SECRET)

    def test_skips_the_timestamp_check_when_tolerance_is_zero(self) -> None:
        assert verify_webhook_signature(BODY, sign(BODY), SECRET, tolerance=0)

    @pytest.mark.parametrize("tolerance", [-1, float("nan"), float("inf"), True, "300"])
    def test_rejects_invalid_tolerance(self, tolerance: Any) -> None:
        with pytest.raises(WebhookSignatureVerificationError, match="non-negative"):
            verify_webhook_signature(BODY, sign(BODY), SECRET, now=TIMESTAMP, tolerance=tolerance)

    @pytest.mark.parametrize("now", [float("nan"), float("inf"), "not-a-time", True])
    def test_rejects_non_finite_times(self, now: Any) -> None:
        with pytest.raises(WebhookSignatureVerificationError, match="time must be finite"):
            verify_webhook_signature(BODY, sign(BODY), SECRET, now=now)

    @pytest.mark.parametrize("signature", ["", None, 42])
    def test_requires_the_signature_header(self, signature: Any) -> None:
        with pytest.raises(WebhookSignatureVerificationError, match="Missing Prontuno-Signature"):
            verify_webhook_signature(BODY, signature, SECRET)

    @pytest.mark.parametrize("secret", ["", None])
    def test_requires_the_secret(self, secret: Any) -> None:
        with pytest.raises(WebhookSignatureVerificationError, match="secret is required"):
            verify_webhook_signature(BODY, sign(BODY), secret)

    @pytest.mark.parametrize(
        "header",
        [
            "t=abc,v1=00",
            f"t={TIMESTAMP}",
            f"v1={'0' * 64}",
            f"t=0,v1={'0' * 64}",
            f"t=-5,v1={'0' * 64}",
            f"t=1.5,v1={'0' * 64}",
            "garbage",
        ],
    )
    def test_rejects_invalid_formats(self, header: str) -> None:
        with pytest.raises(WebhookSignatureVerificationError, match="invalid format"):
            verify_webhook_signature(BODY, header, SECRET, now=TIMESTAMP)

    def test_uses_the_first_timestamp(self) -> None:
        header = f"t={TIMESTAMP},t=1,v1={digest(BODY)}"
        assert verify_webhook_signature(BODY, header, SECRET, now=TIMESTAMP)
        with pytest.raises(WebhookSignatureVerificationError, match="invalid format"):
            verify_webhook_signature(BODY, f"t=x,t={TIMESTAMP},v1={digest(BODY)}", SECRET)

    @pytest.mark.parametrize("candidate", ["", "not-hex", "ab" * 31, "zz" * 32])
    def test_treats_malformed_signatures_as_mismatches(self, candidate: str) -> None:
        with pytest.raises(WebhookSignatureVerificationError, match="does not match"):
            verify_webhook_signature(BODY, f"t={TIMESTAMP},v1={candidate}", SECRET, now=TIMESTAMP)

    def test_treats_a_v1_entry_without_a_value_as_a_mismatch(self) -> None:
        with pytest.raises(WebhookSignatureVerificationError, match="does not match"):
            verify_webhook_signature(BODY, f"t={TIMESTAMP},v1", SECRET, now=TIMESTAMP)

    def test_rejects_payloads_that_are_not_text_or_bytes(self) -> None:
        with pytest.raises(WebhookSignatureVerificationError, match="str or bytes"):
            verify_webhook_signature({"a": 1}, sign(BODY), SECRET)  # type: ignore[arg-type]


class TestConstructEvent:
    def test_constructs_a_typed_event(self) -> None:
        event = construct_webhook_event(BODY, sign(BODY), SECRET, now=TIMESTAMP)
        assert event["type"] == "email.delivered"
        assert event["event_id"] == "evt_123"
        assert event["data"]["email_id"] == "email_123"

    def test_constructs_from_bytes(self) -> None:
        event = construct_webhook_event(BODY.encode(), sign(BODY), SECRET, now=TIMESTAMP)
        assert event["webhook_id"] == "whk_123"

    @pytest.mark.parametrize(
        "event_type",
        [
            "email.sent",
            "email.rejected",
            "email.deferred",
            "email.delivered",
            "email.bounced",
            "email.expired",
            "email.complained",
        ],
    )
    def test_accepts_every_event_type(self, event_type: str) -> None:
        body = event_body(type=event_type)
        assert construct_webhook_event(body, sign(body), SECRET, now=TIMESTAMP)["type"] == (
            event_type
        )

    def test_passes_through_event_types_this_sdk_does_not_know(self) -> None:
        body = event_body(type="email.opened")
        assert construct_webhook_event(body, sign(body), SECRET, now=TIMESTAMP)["type"] == (
            "email.opened"
        )

    @pytest.mark.parametrize(
        "body",
        [
            "not json",
            "[]",
            "null",
            '"text"',
            json.dumps({"event_id": "evt_1", "webhook_id": "whk_1", "type": "other"}),
            event_body(type=""),
            event_body(type=5),
            event_body(event_id=1),
            event_body(webhook_id=None),
            event_body(created_at=123),
            event_body(data=None),
            event_body(data=[]),
            event_body(data="x"),
        ],
    )
    def test_rejects_signed_payloads_that_are_not_valid_events(self, body: str) -> None:
        with pytest.raises(WebhookPayloadError):
            construct_webhook_event(body, sign(body), SECRET, now=TIMESTAMP)

    def test_rejects_invalid_utf8(self) -> None:
        body = b'{"event_id":"\xff"}'
        with pytest.raises(WebhookPayloadError, match="not valid JSON"):
            construct_webhook_event(body, sign(body), SECRET, now=TIMESTAMP)

    def test_verifies_before_parsing(self) -> None:
        with pytest.raises(WebhookSignatureVerificationError):
            construct_webhook_event("not json", sign(BODY), SECRET, now=TIMESTAMP)


class TestClientHelpers:
    def test_sync_client_helpers(self) -> None:
        client = Prontuno("test")
        assert client.webhooks.verify_signature(BODY, sign(BODY), SECRET, now=TIMESTAMP)
        event = client.webhooks.construct_event(BODY, sign(BODY), SECRET, tolerance=0)
        assert event["event_id"] == "evt_123"
        client.close()

    async def test_async_client_helpers(self) -> None:
        async with AsyncProntuno("test") as client:
            assert client.webhooks.verify_signature(BODY, sign(BODY), SECRET, tolerance=0)
            event = client.webhooks.construct_event(BODY, sign(BODY), SECRET, now=TIMESTAMP)
            assert event["type"] == "email.delivered"
