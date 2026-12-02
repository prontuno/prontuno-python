"""Typed shapes for Prontuno API requests and responses.

Request inputs and API responses are plain ``dict`` objects that use the API's snake_case
field names. These ``TypedDict`` definitions describe them for type checkers and editors;
nothing is validated or converted at runtime.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Generic, Literal, NotRequired, TypeAlias, TypedDict, TypeVar

__all__ = [
    "AcceptedEmail",
    "ApiErrorBody",
    "ApiErrorDetail",
    "ApiKey",
    "ApiKeyType",
    "ApiKeyWithSecret",
    "AttachmentEncoding",
    "AttachmentInput",
    "BatchValidationError",
    "BounceDetails",
    "CreateApiKeyInput",
    "CreateDomainInput",
    "CreateManagementApiKeyInput",
    "CreateMcpApiKeyInput",
    "CreateSendingApiKeyInput",
    "CreateSmtpCredentialInput",
    "CreateSuppressionInput",
    "CreateWebhookInput",
    "CredentialStatus",
    "CredentialStatusFilter",
    "CursorPagination",
    "DnsRecord",
    "Domain",
    "DomainDetails",
    "Email",
    "EmailBouncedData",
    "EmailBouncedEvent",
    "EmailComplainedData",
    "EmailComplainedEvent",
    "EmailDeferredData",
    "EmailDeferredEvent",
    "EmailDeliveredData",
    "EmailDeliveredEvent",
    "EmailDetails",
    "EmailExpiredData",
    "EmailExpiredEvent",
    "EmailHeaders",
    "EmailInput",
    "EmailRejectedData",
    "EmailRejectedEvent",
    "EmailSentData",
    "EmailSentEvent",
    "EmailStatus",
    "HeaderValue",
    "ListResponse",
    "Recipient",
    "RecipientType",
    "RequestOptions",
    "SendBatchResponse",
    "SendEmailResponse",
    "SendOptions",
    "SentEmailAttachment",
    "SmtpCredential",
    "SmtpCredentialWithPassword",
    "SubscriptionPlan",
    "SuggestedAction",
    "Suppression",
    "UpdateWebhookInput",
    "Usage",
    "UsageCredits",
    "UsageLimit",
    "UsageLimits",
    "UsageSubscription",
    "Webhook",
    "WebhookEmailData",
    "WebhookEvent",
    "WebhookEventType",
    "WebhookSecret",
    "WebhookWithSecret",
]

_T = TypeVar("_T")

# --------------------------------------------------------------------------------------------
# Request options
# --------------------------------------------------------------------------------------------


class RequestOptions(TypedDict, total=False):
    """Keyword options accepted by every resource method."""

    timeout: float
    """Seconds allowed for each attempt, including reading the response body."""
    max_retries: int
    max_response_size: int
    """Largest response body accepted, in bytes."""
    headers: Mapping[str, str]
    """Extra request headers. The SDK's own headers take precedence."""


class SendOptions(RequestOptions, total=False):
    """Options for ``emails.send()`` and ``emails.send_batch()``."""

    idempotency_key: str
    """Makes the send safe to retry; the API returns the first result for a repeated key."""


# --------------------------------------------------------------------------------------------
# Emails
# --------------------------------------------------------------------------------------------

Recipient: TypeAlias = str | list[str]
HeaderValue: TypeAlias = str | int | float | bool | None
EmailHeaders: TypeAlias = dict[str, HeaderValue]
AttachmentEncoding: TypeAlias = Literal["base64", "utf8", "ascii", "latin1", "hex"]


class AttachmentInput(TypedDict):
    filename: str
    content: str | bytes | bytearray | memoryview
    """Raw bytes, or a string in ``encoding``.

    ``bytes`` are base64-encoded for you. Strings are read as base64 unless ``encoding`` says
    otherwise, so pass ``"encoding": "utf8"`` for plain text.
    """
    encoding: NotRequired[AttachmentEncoding]
    content_type: NotRequired[str]
    content_id: NotRequired[str]


# ``from`` is a Python keyword, so these use the functional TypedDict syntax.
EmailInput = TypedDict(
    "EmailInput",
    {
        "from": str,
        "to": Recipient,
        "cc": NotRequired[Recipient],
        "bcc": NotRequired[Recipient],
        "subject": str,
        "reply_to": NotRequired[str],
        "text": NotRequired[str],
        "html": NotRequired[str],
        "headers": NotRequired[EmailHeaders],
        "attachments": NotRequired[list[AttachmentInput]],
    },
)
"""An email to send. It needs a ``text`` body, an ``html`` body, or both."""


class AcceptedEmail(TypedDict):
    id: str
    to: str
    status: Literal["queued", "rejected"]
    rejection_code: str | None
    rejection_reason: str | None


class SendEmailResponse(TypedDict):
    emails: list[AcceptedEmail]


class SendBatchResponse(TypedDict):
    emails: list[list[AcceptedEmail]]


EmailStatus: TypeAlias = Literal[
    "queued", "sent", "deferred", "delivered", "bounced", "expired", "rejected", "complained"
]
RecipientType: TypeAlias = Literal["to", "cc", "bcc"]

Email = TypedDict(
    "Email",
    {
        "id": str,
        "domain_id": str | None,
        "from": str | None,
        "to": str | None,
        "subject": str | None,
        "recipient_type": RecipientType,
        "status": EmailStatus,
        "rejection_code": str | None,
        "rejection_reason": str | None,
        "sent_at": str | None,
        "delivered_at": str | None,
        "bounced_at": str | None,
        "deferred_at": str | None,
        "expired_at": str | None,
        "rejected_at": str | None,
    },
)


class SentEmailAttachment(TypedDict):
    id: str
    filename: str | None
    content_type: str
    size: int | None
    sha256: str | None
    """SHA-256 hex digest, or None for attachments stored before hashes were recorded."""
    content_id: str | None
    content_disposition: str
    """How the file was attached to the email (``inline`` or ``attachment``)."""
    download_url: str | None
    """Short-lived signed link, or None while the file hasn't finished uploading. Opaque."""
    expires_at: str | None


class EmailDetails(Email):
    """A single email as returned by ``emails.retrieve()``, including its content."""

    text: str | None
    html: str | None
    attachments: list[SentEmailAttachment]


# --------------------------------------------------------------------------------------------
# Pagination
# --------------------------------------------------------------------------------------------


class CursorPagination(TypedDict):
    limit: int
    has_more: bool
    next_cursor: str | None


class ListResponse(TypedDict, Generic[_T]):
    data: list[_T]
    pagination: CursorPagination


# --------------------------------------------------------------------------------------------
# Domains and suppressions
# --------------------------------------------------------------------------------------------


class DnsRecord(TypedDict):
    status: Literal["pending", "verified"]
    record_type: Literal["CNAME", "TXT"]
    hostname: str
    value: str
    ttl: int


class Domain(TypedDict):
    id: str
    domain: str
    is_verified: bool
    is_disabled: bool
    disabled_reason: str | None
    created_at: str | None


class DomainDetails(Domain):
    dns_records: list[DnsRecord]


class CreateDomainInput(TypedDict):
    domain: str


class Suppression(TypedDict):
    id: str
    email: str
    type: str | None
    suppressed_at: str | None


class CreateSuppressionInput(TypedDict):
    email: str


# --------------------------------------------------------------------------------------------
# Webhook endpoints
# --------------------------------------------------------------------------------------------

WebhookEventType: TypeAlias = Literal[
    "email.sent",
    "email.rejected",
    "email.deferred",
    "email.delivered",
    "email.bounced",
    "email.expired",
    "email.complained",
]


class Webhook(TypedDict):
    id: str
    name: str
    url: str
    events: list[WebhookEventType]
    domain_id: str | None
    is_global: bool
    is_enabled: bool
    created_at: str


class WebhookWithSecret(Webhook):
    secret: str


class WebhookSecret(TypedDict):
    id: str
    secret: str


class CreateWebhookInput(TypedDict):
    name: str
    url: str
    events: list[WebhookEventType]
    domain_id: NotRequired[str | None]
    is_global: NotRequired[bool]
    is_enabled: NotRequired[bool]


class UpdateWebhookInput(TypedDict, total=False):
    """To switch between all domains and one domain, set ``is_global`` too.

    ``{"is_global": True, "domain_id": None}`` or ``{"is_global": False, "domain_id": "dom_..."}``.
    """

    name: str
    url: str
    events: list[WebhookEventType]
    domain_id: str | None
    is_global: bool
    is_enabled: bool


# --------------------------------------------------------------------------------------------
# API keys and SMTP credentials
# --------------------------------------------------------------------------------------------

ApiKeyType: TypeAlias = Literal["sending", "receiving", "mcp", "management"]
CredentialStatus: TypeAlias = Literal["active", "revoked", "disabled"]
CredentialStatusFilter: TypeAlias = Literal["active", "revoked", "all"]


class ApiKey(TypedDict):
    id: str
    name: str
    type: ApiKeyType
    scopes: list[str]
    domain_id: str | None
    domain: str | None
    status: CredentialStatus
    created_via: str | None
    created_at: str
    last_used_at: str | None
    expires_at: str | None
    revoked_at: str | None


class ApiKeyWithSecret(ApiKey):
    key: str


class CreateSendingApiKeyInput(TypedDict):
    """Sends email from one verified domain."""

    name: str
    type: Literal["sending"]
    domain_id: str


class CreateMcpApiKeyInput(TypedDict):
    """Manages the account; with ``allow_email_sending`` and a ``domain_id`` it can also send."""

    name: str
    type: Literal["mcp"]
    allow_email_sending: NotRequired[bool]
    domain_id: NotRequired[str]


class CreateManagementApiKeyInput(TypedDict):
    """Manages the account, including API keys and SMTP credentials."""

    name: str
    type: Literal["management"]


CreateApiKeyInput: TypeAlias = (
    CreateSendingApiKeyInput | CreateMcpApiKeyInput | CreateManagementApiKeyInput
)


class SmtpCredential(TypedDict):
    id: str
    name: str
    domain_id: str | None
    domain: str | None
    username: str
    status: CredentialStatus
    created_via: str | None
    created_at: str
    last_used_at: str | None
    revoked_at: str | None


class SmtpCredentialWithPassword(SmtpCredential):
    password: str


class CreateSmtpCredentialInput(TypedDict):
    name: str
    domain_id: str


# --------------------------------------------------------------------------------------------
# Usage
# --------------------------------------------------------------------------------------------

SubscriptionPlan: TypeAlias = Literal["standard", "plus", "unlimited"]


class UsageSubscription(TypedDict):
    plan: SubscriptionPlan
    status: str | None
    """Billing status, such as ``active``, ``past_due``, or ``canceled``."""
    is_active: bool
    """Whether sends currently draw on this plan's allowance."""
    period_start: str | None
    period_end: str | None
    """When the allowance resets."""
    cancel_at_period_end: bool
    recipients_included: int | None
    """None on the unlimited plan."""
    recipients_used: int
    recipients_remaining: int | None
    """0 while the subscription isn't active and None on the unlimited plan."""


class UsageLimit(TypedDict):
    used: int
    limit: int | None
    """None when unlimited."""


class UsageCredits(TypedDict):
    balance: int
    """Prepaid credits available. One credit covers one recipient."""
    expires_at: str | None


class UsageLimits(TypedDict):
    domains: UsageLimit
    shared_teams: UsageLimit | None
    """Shared teams owned by the API key's owner; None when the key has no owning user."""
    api_keys: UsageLimit
    smtp_credentials: UsageLimit


class Usage(TypedDict):
    subscription: UsageSubscription | None
    """None when the team has no plan."""
    credits: UsageCredits
    limits: UsageLimits


# --------------------------------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------------------------------

SuggestedAction: TypeAlias = Literal[
    "fix_input",
    "retry_later",
    "contact_support",
    "reauthenticate",
    "check_permissions",
    "check_server_configuration",
    "check_endpoint",
    "use_new_idempotency_key",
    "top_up_credits",
]


class ApiErrorDetail(TypedDict):
    code: str
    message: str
    field: NotRequired[str]
    value: NotRequired[Any]
    path: NotRequired[str]
    detail: NotRequired[str]
    retryable: NotRequired[bool]
    suggested_action: NotRequired[SuggestedAction]
    retry_after_seconds: NotRequired[int]
    retry_strategy: NotRequired[Literal["exponential_backoff"]]
    available_credits: NotRequired[int]
    meta: NotRequired[dict[str, Any]]


class BatchValidationError(TypedDict):
    index: int
    errors: list[ApiErrorDetail]


class ApiErrorBody(TypedDict, total=False):
    error: ApiErrorDetail
    errors: list[ApiErrorDetail | BatchValidationError]
    total: int
    failed: int


# --------------------------------------------------------------------------------------------
# Webhook events
# --------------------------------------------------------------------------------------------


class WebhookEmailData(TypedDict):
    email_id: str
    domain_id: str | None
    message_id: str | None
    subject: str | None
    from_email: str | None
    from_name: str
    to_email: str | None
    recipient_type: RecipientType
    domain: str | None


class EmailSentData(WebhookEmailData):
    sent_at: str | None


class EmailDeliveredData(WebhookEmailData):
    sent_at: str | None
    delivered_at: str | None


class EmailDeferredData(WebhookEmailData):
    sent_at: str | None
    deferred_at: str | None


class BounceDetails(TypedDict):
    type: Literal["permanent", "transient", "undetermined"]
    enhanced_status_code: str | None
    diagnostic_code: str | None


class EmailBouncedData(WebhookEmailData):
    sent_at: str | None
    bounced_at: str | None
    reason: str
    bounce: BounceDetails


class EmailRejectedData(WebhookEmailData):
    sent_at: str | None
    rejected_at: str | None
    reason_code: str | None
    reason: str | None


class EmailExpiredData(WebhookEmailData):
    sent_at: str | None
    expired_at: str | None
    reason: str


class EmailComplainedData(WebhookEmailData):
    sent_at: str | None
    complained_at: str | None


class EmailSentEvent(TypedDict):
    event_id: str
    webhook_id: str
    type: Literal["email.sent"]
    created_at: str
    data: EmailSentData


class EmailRejectedEvent(TypedDict):
    event_id: str
    webhook_id: str
    type: Literal["email.rejected"]
    created_at: str
    data: EmailRejectedData


class EmailDeferredEvent(TypedDict):
    event_id: str
    webhook_id: str
    type: Literal["email.deferred"]
    created_at: str
    data: EmailDeferredData


class EmailDeliveredEvent(TypedDict):
    event_id: str
    webhook_id: str
    type: Literal["email.delivered"]
    created_at: str
    data: EmailDeliveredData


class EmailBouncedEvent(TypedDict):
    event_id: str
    webhook_id: str
    type: Literal["email.bounced"]
    created_at: str
    data: EmailBouncedData


class EmailExpiredEvent(TypedDict):
    event_id: str
    webhook_id: str
    type: Literal["email.expired"]
    created_at: str
    data: EmailExpiredData


class EmailComplainedEvent(TypedDict):
    event_id: str
    webhook_id: str
    type: Literal["email.complained"]
    created_at: str
    data: EmailComplainedData


WebhookEvent: TypeAlias = (
    EmailSentEvent
    | EmailRejectedEvent
    | EmailDeferredEvent
    | EmailDeliveredEvent
    | EmailBouncedEvent
    | EmailExpiredEvent
    | EmailComplainedEvent
)
"""A verified webhook event.

Event types added to Prontuno after this SDK version are returned as they are, so handle
unrecognised ``type`` values with a default branch instead of failing the delivery.
"""
