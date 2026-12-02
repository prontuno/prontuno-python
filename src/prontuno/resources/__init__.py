"""Resource classes. Use them through ``Prontuno`` or ``AsyncProntuno``, not directly."""

from .api_keys import ApiKeys, AsyncApiKeys
from .domains import AsyncDomains, Domains
from .emails import AsyncEmailAttachments, AsyncEmails, EmailAttachments, Emails
from .smtp_credentials import AsyncSmtpCredentials, SmtpCredentials
from .suppressions import AsyncSuppressions, Suppressions
from .usage import AsyncUsage, Usage
from .webhooks import AsyncWebhooks, Webhooks

__all__ = [
    "ApiKeys",
    "AsyncApiKeys",
    "AsyncDomains",
    "AsyncEmailAttachments",
    "AsyncEmails",
    "AsyncSmtpCredentials",
    "AsyncSuppressions",
    "AsyncUsage",
    "AsyncWebhooks",
    "Domains",
    "EmailAttachments",
    "Emails",
    "SmtpCredentials",
    "Suppressions",
    "Usage",
    "Webhooks",
]
