"""Official Python SDK for the Prontuno email API."""

from ._base import ResponseMetadata
from ._client import AsyncProntuno, Prontuno
from ._version import __version__
from .errors import (
    ProntunoApiError,
    ProntunoConfigError,
    ProntunoConnectionError,
    ProntunoError,
    ProntunoTimeoutError,
    RateLimit,
    WebhookPayloadError,
    WebhookSignatureVerificationError,
)
from .webhooks import construct_webhook_event, verify_webhook_signature

__all__ = [
    "AsyncProntuno",
    "Prontuno",
    "ProntunoApiError",
    "ProntunoConfigError",
    "ProntunoConnectionError",
    "ProntunoError",
    "ProntunoTimeoutError",
    "RateLimit",
    "ResponseMetadata",
    "WebhookPayloadError",
    "WebhookSignatureVerificationError",
    "__version__",
    "construct_webhook_event",
    "verify_webhook_signature",
]
