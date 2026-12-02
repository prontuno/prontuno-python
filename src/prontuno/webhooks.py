"""Webhook signature verification. These functions don't need an API key or a client."""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import re
import time
from datetime import datetime
from typing import Literal, cast

from .errors import WebhookPayloadError, WebhookSignatureVerificationError
from .types import WebhookEvent

__all__ = ["DEFAULT_TOLERANCE", "construct_webhook_event", "verify_webhook_signature"]

DEFAULT_TOLERANCE = 300
"""Default maximum signature age, in seconds."""

_HEX_SIGNATURE = re.compile(r"[0-9a-fA-F]{64}")
_TIMESTAMP = re.compile(r"[0-9]+")

Payload = str | bytes | bytearray | memoryview


def verify_webhook_signature(
    payload: Payload,
    signature: str | None,
    secret: str,
    *,
    tolerance: float = DEFAULT_TOLERANCE,
    now: float | datetime | None = None,
) -> Literal[True]:
    """Checks a ``Prontuno-Signature`` header against the exact raw request body.

    Pass the body exactly as received; parsing and re-serializing it changes the bytes. Returns
    True, or raises ``WebhookSignatureVerificationError``.

    Args:
        payload: The raw request body.
        signature: The ``Prontuno-Signature`` header value.
        secret: The webhook's signing secret.
        tolerance: Maximum signature age in seconds (default 300); 0 disables the check.
        now: The current time as Unix seconds or a ``datetime``, for tests.
    """
    if not isinstance(signature, str) or not signature:
        raise WebhookSignatureVerificationError("Missing Prontuno-Signature header")
    if not isinstance(secret, str) or not secret:
        raise WebhookSignatureVerificationError("A webhook signing secret is required")

    timestamp, candidates = _parse_signature(signature)
    expected = hmac.new(
        secret.encode("utf-8"), f"{timestamp}.".encode() + _body_bytes(payload), hashlib.sha256
    ).digest()

    if not any(
        _HEX_SIGNATURE.fullmatch(candidate)
        and hmac.compare_digest(bytes.fromhex(candidate), expected)
        for candidate in candidates
    ):
        raise WebhookSignatureVerificationError("Webhook signature does not match the payload")

    if (
        not isinstance(tolerance, int | float)
        or isinstance(tolerance, bool)
        or not math.isfinite(tolerance)
        or tolerance < 0
    ):
        raise WebhookSignatureVerificationError("Webhook tolerance must be a non-negative number")

    current = _current_time(now)
    if tolerance > 0 and abs(current - timestamp) > tolerance:
        raise WebhookSignatureVerificationError(
            "Webhook signature timestamp is outside the tolerance window"
        )
    return True


def construct_webhook_event(
    payload: Payload,
    signature: str | None,
    secret: str,
    *,
    tolerance: float = DEFAULT_TOLERANCE,
    now: float | datetime | None = None,
) -> WebhookEvent:
    """Verifies the signature, then parses the event.

    Event types added to Prontuno after this SDK version are returned as they are, so handle
    unrecognised ``type`` values with a default branch instead of failing the delivery.
    Raises ``WebhookSignatureVerificationError`` or ``WebhookPayloadError``.
    """
    verify_webhook_signature(payload, signature, secret, tolerance=tolerance, now=now)

    try:
        event = json.loads(_body_bytes(payload))
    except ValueError:
        raise WebhookPayloadError("Webhook payload is not valid JSON") from None

    if not _is_webhook_event(event):
        raise WebhookPayloadError("Webhook payload does not match the Prontuno event schema")
    return cast("WebhookEvent", event)


def _body_bytes(payload: Payload) -> bytes:
    if isinstance(payload, str):
        return payload.encode("utf-8")
    if isinstance(payload, bytes | bytearray | memoryview):
        return bytes(payload)
    raise WebhookSignatureVerificationError("Webhook payload must be str or bytes")


def _parse_signature(value: str) -> tuple[int, list[str]]:
    timestamp: int | None = None
    candidates: list[str] = []
    for part in value.split(","):
        key, _, item = part.strip().partition("=")
        if key == "t" and timestamp is None and _TIMESTAMP.fullmatch(item.strip()):
            timestamp = int(item)
        elif key == "t" and timestamp is None:
            timestamp = 0
        elif key == "v1":
            candidates.append(item)

    if not timestamp or not candidates:
        raise WebhookSignatureVerificationError("Prontuno-Signature header has an invalid format")
    return timestamp, candidates


def _current_time(now: object) -> float:
    if now is None:
        return time.time()
    if isinstance(now, datetime):
        return now.timestamp()
    if isinstance(now, int | float) and not isinstance(now, bool) and math.isfinite(now):
        return float(now)
    raise WebhookSignatureVerificationError("Webhook verification time must be finite")


def _is_webhook_event(value: object) -> bool:
    if not isinstance(value, dict):
        return False
    return (
        isinstance(value.get("event_id"), str)
        and isinstance(value.get("webhook_id"), str)
        and isinstance(value.get("type"), str)
        and value["type"] != ""
        and isinstance(value.get("created_at"), str)
        and isinstance(value.get("data"), dict)
    )
