# Prontuno Python SDK

Typed Python client for the [Prontuno API](https://prontuno.com/api-reference/general/introduction/). It supports email delivery, sending domains, suppressions, webhook endpoints, API keys, SMTP credentials, usage, cursor pagination, and signed webhook events, with both a sync and an async client. It also includes a [Django email backend](#django-email-backend).

## Installation

```bash
pip install prontuno
```

Python 3.11 or newer is required. The only runtime dependency is [httpx](https://www.python-httpx.org/).

## Quick start

Prontuno has two kinds of API key: a **sending key**, which can only send email from one verified domain, and a **management key**, which can do everything else. Give the client both and it uses the right one for each call:

```python
import os
import uuid

from prontuno import Prontuno

prontuno = Prontuno(
    sending_key=os.environ["PRONTUNO_SENDING_KEY"],  # emails.send() and emails.send_batch()
    management_key=os.environ["PRONTUNO_MANAGEMENT_KEY"],  # everything else
)

result = prontuno.emails.send(
    {
        "from": "Acme <hello@mg.example.com>",
        "to": "ada@example.com",
        "subject": "Welcome to Acme",
        "html": "<h1>Welcome!</h1>",
    },
    idempotency_key=str(uuid.uuid4()),
)

print(result["emails"])
```

Requests and responses are plain `dict`s that use the API's snake_case field names, so they match the Prontuno API directly. They're described by `TypedDict`s in `prontuno.types` for type checkers and editors. Because `from` is a Python keyword, emails are always passed as dicts.

The client keeps a connection pool open. Use it as a context manager, or call `prontuno.close()` when you're done:

```python
with Prontuno(api_key=os.environ["PRONTUNO_API_KEY"]) as prontuno:
    ...
```

## API keys and routing

| Method                                                             | Key used         |
| ------------------------------------------------------------------ | ---------------- |
| `emails.send()`, `emails.send_batch()`                             | `sending_key`    |
| Everything else, including `emails.list()` and `emails.retrieve()` | `management_key` |

- **One key for everything:** `Prontuno(api_key)` or `Prontuno(api_key=api_key)` uses that key for every request, for example a send-only app with just a sending key. `sending_key` and `management_key` take precedence over `api_key`.
- **Missing keys fail early:** calling a method whose key isn't configured raises a `ProntunoConfigError` before any request is made. A send-only client calling `domains.list()` gets "GET /domains requires a management API key; pass management_key (or api_key)" instead of a `403` from the API.
- **Blank keys count as unset**, so an empty environment variable doesn't send an empty `Authorization` header.
- **Several sending domains:** each sending key belongs to one domain. Use `with_sending_key()` to get a client for another domain that keeps all other settings, including the management key. The new client shares the original's connection pool, so close the original when you're done:

```python
billing = prontuno.with_sending_key(os.environ["PRONTUNO_BILLING_SENDING_KEY"])
billing.emails.send({"from": "billing@billing.example.com", ...})
```

## Configuration

```python
prontuno = Prontuno(
    sending_key=os.environ["PRONTUNO_SENDING_KEY"],
    management_key=os.environ["PRONTUNO_MANAGEMENT_KEY"],
    base_url="https://api.prontuno.net/v1",
    timeout=30.0,  # seconds, per attempt
    max_retries=2,
    max_response_size=10 * 1024 * 1024,  # bytes
    app_info="my-app/1.2.0",
)
```

`app_info` identifies your application in Prontuno's logs. It's added after the SDK's own User-Agent, so requests are sent as `prontuno-python/0.1.0 my-app/1.2.0`.

The base URL defaults to `https://api.prontuno.net/v1`. To point every client at a different endpoint without code changes, set `PRONTUNO_BASE_URL` in the environment; an explicit `base_url` takes precedence, and a blank value falls back to the default.

Custom API endpoints must use HTTPS. Plain HTTP is accepted only for `localhost`, `127.0.0.1`, and `[::1]`.

GET and DELETE requests are retried for transient responses (`408`, `429`, and `5xx`), network errors, and timeouts. Sends are retried only when an `idempotency_key` is present; other POST and PATCH requests are never automatically retried. Retries back off exponentially with jitter, and `Retry-After` is honoured up to 60 seconds. The timeout applies to each attempt, including reading the response body, so waiting between retries doesn't count against it. If a DELETE is retried after an attempt whose outcome is unknown (a network error, timeout, `408`, or `5xx`) and the retry finds the resource already gone (`404`, or `409 already_revoked`), the call succeeds.

Identifiers are checked before any request, so an empty ID raises a `ProntunoConfigError`. Responses are limited to 10 MiB by default; use `max_response_size` to choose a different positive byte limit.

The metadata for the most recently completed response is available on `prontuno.last_response`, including the request ID and rate-limit values:

```python
prontuno.domains.list()
print(prontuno.last_response.request_id, prontuno.last_response.rate_limit.remaining)
```

To customise the HTTP layer (proxies, transports, event hooks), pass your own `httpx.Client` as `http_client`. The SDK sets its own timeout, headers, and URL on every request, and doesn't close a client you pass in.

## Emails

### Send one email

```python
from pathlib import Path

prontuno.emails.send(
    {
        "from": "Acme <hello@mg.example.com>",
        "to": ["ada@example.com", "grace@example.com"],
        "cc": "team@example.com",
        "reply_to": "support@example.com",
        "subject": "Your report",
        "text": "The report is attached.",
        "attachments": [
            {
                "filename": "report.pdf",
                "content": Path("report.pdf").read_bytes(),
                "content_type": "application/pdf",
            },
        ],
    }
)
```

`bytes` attachment content is automatically base64-encoded. String content is read as base64 unless you set `encoding`, so pass `"encoding": "utf8"` for plain text. Every email needs a `text` body, an `html` body, or both. Each email can have up to 100 recipients across `to`, `cc`, and `bcc`, and must be 25 MB or less once encoded with its attachments (larger emails are rejected with `413 message_too_large`). A batch holds up to 1,000 emails; if any item is invalid, nothing is sent.

### Send a batch

```python
prontuno.emails.send_batch(
    [
        {
            "from": "hello@mg.example.com",
            "to": "ada@example.com",
            "subject": "Hello",
            "text": "Hi Ada",
        },
        {
            "from": "hello@mg.example.com",
            "to": "grace@example.com",
            "subject": "Hello",
            "text": "Hi Grace",
        },
    ],
    idempotency_key=str(uuid.uuid4()),
)
```

### Retrieve and list

```python
email = prontuno.emails.retrieve("email_01kx...")
print(email["status"], email["text"], email["html"])  # bodies are None when absent or unavailable

page = prontuno.emails.list(limit=50, status="delivered", domain_id="dom_01kx...")
print(page["data"], page["pagination"]["next_cursor"])

for email in prontuno.emails.list_all(status="bounced"):
    print(email["id"], email["rejection_reason"])
```

`list_all()` fetches pages lazily as you iterate. It rejects repeated cursors and inconsistent pagination metadata, and reads at most 1,000 pages by default; pass `max_pages` to choose a different positive limit.

`retrieve()` returns the full email, including its stored `text` and `html` bodies and its `attachments`. List results contain only the status and metadata, so call `retrieve()` when you need the content.

### Attachments

Attachments on a sent email come with a short-lived signed `download_url` that is valid for one hour, until `expires_at`. Both are `None` while a file hasn't finished uploading, and `emails.attachments.retrieve()` raises a `403 attachment_unavailable` error until it has.

```python
import httpx

page = prontuno.emails.attachments.list("email_01kx...", limit=20)

for attachment in prontuno.emails.attachments.list_all("email_01kx..."):
    print(attachment["filename"], attachment["size"], attachment["download_url"])

# Fetch a fresh link for one attachment, then download it.
attachment = prontuno.emails.attachments.retrieve("email_01kx...", "att_01kx...")
if attachment["download_url"]:
    data = httpx.get(attachment["download_url"]).content
```

Download links expire, so request a fresh one with `emails.attachments.retrieve()` (or `emails.retrieve()`) instead of storing them. Treat `download_url` as opaque: it may be served from Prontuno's CDN or directly from storage, so don't parse it or depend on its host or path. Fetch it directly, without your API key. `content_disposition` (`inline` or `attachment`) describes how the file was attached to the email, not how the link is served. A temporary storage outage returns a retryable `503 storage_unavailable`, which the SDK retries automatically.

## Domains

```python
domain = prontuno.domains.create({"domain": "mg.example.com"})
print(domain["dns_records"])

current = prontuno.domains.retrieve(domain["id"])
page = prontuno.domains.list(limit=50)

for domain in prontuno.domains.list_all():
    print(domain["domain"], domain["is_verified"])
```

## Suppressions

```python
suppression = prontuno.suppressions.create({"email": "user@example.com"})

prontuno.suppressions.retrieve(suppression["id"])
prontuno.suppressions.retrieve("user@example.com")
prontuno.suppressions.delete(suppression["id"])

for suppression in prontuno.suppressions.list_all(email="user@example.com"):
    print(suppression["email"], suppression["type"])
```

Only manual suppressions can be deleted through the API.

## Webhook endpoints

```python
webhook = prontuno.webhooks.create(
    {
        "name": "Production app",
        "url": "https://example.com/webhooks/prontuno",
        "events": ["email.delivered", "email.bounced", "email.complained"],
        # Omit domain_id for a team-wide webhook, or scope it to one verified domain:
        # "domain_id": "dom_01kx...",
    }
)

# The signing secret is returned only once. Store it securely.
print(webhook["secret"])

prontuno.webhooks.retrieve(webhook["id"])
prontuno.webhooks.update(webhook["id"], {"is_enabled": False})
# Switching scope needs is_global as well as domain_id:
prontuno.webhooks.update(webhook["id"], {"is_global": False, "domain_id": "dom_01kx..."})

secret = prontuno.webhooks.rotate_secret(webhook["id"])["secret"]

for item in prontuno.webhooks.list_all():
    print(item["name"], item["events"])

prontuno.webhooks.delete(webhook["id"])
```

### Event types

| Event              | Sent when                                                                                                   |
| ------------------ | ----------------------------------------------------------------------------------------------------------- |
| `email.sent`       | Prontuno's outbound mail server accepted the email for delivery.                                            |
| `email.delivered`  | The recipient's mail server accepted the email.                                                             |
| `email.deferred`   | The recipient's mail server temporarily refused the email. Delivery is retried.                             |
| `email.bounced`    | The recipient's mail server permanently refused the email.                                                  |
| `email.expired`    | Delivery was retried until the retry period ran out without success.                                        |
| `email.rejected`   | Prontuno refused the email before sending it, for example because the recipient is on the suppression list. |
| `email.complained` | The recipient reported the email as spam to their mailbox provider.                                         |

Subscribe to any combination with `events`. Each event's `data` describes the email it relates to.

Rotating a secret invalidates the previous one immediately, so update your receiver right away.

## API keys

Managing API keys requires a `management` API key.

```python
# Key permissions (scopes) come from its type and can't be chosen individually.
sending_key = prontuno.api_keys.create(
    {
        "name": "Production sender",
        "type": "sending",  # email:send from one verified domain
        "domain_id": "dom_01kx...",
    }
)

# The plaintext key is returned only once. Store it securely.
print(sending_key["key"])

prontuno.api_keys.create({"name": "Support agent", "type": "mcp"})
prontuno.api_keys.create(
    {
        "name": "Agent that sends",
        "type": "mcp",
        "allow_email_sending": True,
        "domain_id": "dom_01kx...",
    }
)
prontuno.api_keys.create({"name": "Ops automation", "type": "management"})

prontuno.api_keys.retrieve(sending_key["id"])  # includes revoked keys

for key in prontuno.api_keys.list_all(status="all", type="sending"):
    print(key["name"], key["status"], key["last_used_at"])

# Requests using a revoked key fail immediately. Revoking twice raises 409 already_revoked.
prontuno.api_keys.revoke(sending_key["id"])
```

| Type         | Scopes                                                                                                                                         |
| ------------ | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| `sending`    | `email:send` for one verified domain (`domain_id` required)                                                                                    |
| `mcp`        | `domains:*`, `emails:read`, `suppressions:*`, `usage:read`, `webhooks:*`, plus `email:send` with `allow_email_sending: True` and a `domain_id` |
| `management` | The `mcp` account scopes without `email:send`, plus `api_keys:*` and `smtp_credentials:*`                                                      |

`list` and `list_all` return active keys by default; pass `status="revoked"` or `"all"` to include others.

## SMTP credentials

```python
credential = prontuno.smtp_credentials.create({"name": "Legacy CRM", "domain_id": "dom_01kx..."})

# Use these as the SMTP login. The password is returned only once.
print(credential["username"], credential["password"])

# The old password stops working immediately.
password = prontuno.smtp_credentials.reset_password(credential["id"])["password"]

prontuno.smtp_credentials.retrieve(credential["id"])
for item in prontuno.smtp_credentials.list_all(status="all"):
    print(item["username"], item["status"])

prontuno.smtp_credentials.revoke(credential["id"])  # SMTP logins fail immediately
```

Creating API keys and SMTP credentials, and resetting passwords, are never retried automatically, so a timeout can't create a duplicate secret.

## Usage

```python
usage = prontuno.usage.retrieve()

if usage["subscription"] and usage["subscription"]["is_active"]:
    print(usage["subscription"]["recipients_remaining"])  # None on the unlimited plan
print(usage["credits"]["balance"])  # prepaid credits; one covers one recipient
print(usage["limits"]["domains"])  # {"used": 12, "limit": 1000}, limit is None when unlimited
```

Sends draw on the subscription allowance first while it's active, then on prepaid credits. `subscription` is `None` when the team has no plan, and `recipients_remaining` is `0` while the subscription isn't active.

## Errors

```python
from prontuno import ProntunoApiError

try:
    prontuno.emails.retrieve("email_missing")
except ProntunoApiError as error:
    print(error.status)  # 404
    print(error.code)  # "not_found"
    print(error.message)
    print(error.request_id)  # x-request-id
    print(error.retryable)
    print(error.suggested_action)
    print(error.details)  # validation/batch details, when present
    print(error.retry_after)  # seconds, when the API sends Retry-After
    print(error.rate_limit)  # RateLimit(limit=..., remaining=..., reset=...)
```

Every exception the SDK raises is a `ProntunoError`:

| Exception                           | Raised when                                                                                  |
| ----------------------------------- | -------------------------------------------------------------------------------------------- |
| `ProntunoConfigError`               | The client or a call is misconfigured: a missing key, an invalid option, or an empty ID.     |
| `ProntunoApiError`                  | The API returned an error response.                                                          |
| `ProntunoConnectionError`           | The request failed, or the response was empty, not JSON, or larger than `max_response_size`. |
| `ProntunoTimeoutError`              | An attempt took longer than `timeout`. A subclass of `ProntunoConnectionError`.              |
| `WebhookSignatureVerificationError` | A webhook signature is missing, malformed, doesn't match, or is too old.                     |
| `WebhookPayloadError`               | A correctly signed webhook body isn't a valid event.                                         |

## Webhooks

Prontuno signs the exact raw request body with HMAC-SHA256. Verify the raw bytes; don't parse and re-serialize the body first.

### Flask

```python
import os

from flask import Flask, request

from prontuno import WebhookPayloadError, WebhookSignatureVerificationError, construct_webhook_event

app = Flask(__name__)
webhook_secret = os.environ["PRONTUNO_WEBHOOK_SIGNING_SECRET"].strip()


@app.post("/webhooks/prontuno")
def prontuno_webhook():
    try:
        event = construct_webhook_event(
            request.get_data(),  # the raw body
            request.headers.get("Prontuno-Signature"),
            webhook_secret,
        )
    except (WebhookSignatureVerificationError, WebhookPayloadError):
        return "Invalid webhook", 400

    match event["type"]:
        case "email.delivered":
            print(event["data"]["email_id"], event["data"]["delivered_at"])
        case "email.bounced":
            print(event["data"]["reason"], event["data"]["bounce"]["type"])
        case "email.complained":
            print("Recipient marked the email as spam", event["data"]["to_email"])
        case _:
            # Event types added after this SDK version arrive here; acknowledge them.
            pass

    return "", 204
```

### FastAPI

```python
import os

from fastapi import FastAPI, HTTPException, Request, Response

from prontuno import WebhookPayloadError, WebhookSignatureVerificationError, construct_webhook_event

app = FastAPI()
webhook_secret = os.environ["PRONTUNO_WEBHOOK_SIGNING_SECRET"].strip()


@app.post("/webhooks/prontuno", status_code=204)
async def prontuno_webhook(request: Request) -> Response:
    try:
        event = construct_webhook_event(
            await request.body(),  # the raw body
            request.headers.get("prontuno-signature"),
            webhook_secret,
        )
    except (WebhookSignatureVerificationError, WebhookPayloadError):
        raise HTTPException(status_code=400, detail="Invalid webhook")

    if event["type"] == "email.bounced":
        print(event["data"]["reason"])
    return Response(status_code=204)
```

The default timestamp tolerance is five minutes. Pass `tolerance=0` to skip the timestamp check. To verify without parsing, call `verify_webhook_signature(raw_body, signature, secret)` or `prontuno.webhooks.verify_signature(...)`. The standalone functions don't need an API key or a client.

Webhook requests include these useful headers:

- `Prontuno-Event`
- `Prontuno-Event-Id`
- `Prontuno-Webhook-Id`
- `Prontuno-Signature` (`t=<unix-seconds>,v1=<hex-hmac>`)
- `Prontuno-Delivery-Attempt`
- `Idempotency-Key` (the event ID)

### Django

```python
import os

from django.http import HttpResponse, HttpResponseBadRequest
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from prontuno import WebhookPayloadError, WebhookSignatureVerificationError, construct_webhook_event

webhook_secret = os.environ["PRONTUNO_WEBHOOK_SIGNING_SECRET"].strip()


@csrf_exempt
@require_POST
def prontuno_webhook(request):
    try:
        event = construct_webhook_event(
            request.body,  # the raw body
            request.headers.get("Prontuno-Signature"),
            webhook_secret,
        )
    except (WebhookSignatureVerificationError, WebhookPayloadError):
        return HttpResponseBadRequest("Invalid webhook")

    if event["type"] == "email.bounced":
        print(event["data"]["reason"], event["data"]["bounce"]["type"])

    return HttpResponse(status=204)
```

See [Event types](#event-types) for every event and when it's sent.

Respond with any `2xx` status after processing. Use the event ID to make your handler idempotent because deliveries can be retried.

## Django email backend

The package includes a Django email backend, so `send_mail()`, `EmailMessage.send()`, password reset emails, and anything else built on Django's email API send through Prontuno. Install the `django` extra:

```bash
pip install "prontuno[django]"
```

On Django 6.1 or newer, add a mailer:

```python
# settings.py
MAILERS = {
    "default": {
        "BACKEND": "prontuno.django.EmailBackend",
        "OPTIONS": {"api_key": os.environ["PRONTUNO_SENDING_KEY"]},
    },
}
DEFAULT_FROM_EMAIL = "Acme <hello@mg.example.com>"
```

On Django 4.2 to 6.0, set the backend and key instead:

```python
# settings.py
EMAIL_BACKEND = "prontuno.django.EmailBackend"
PRONTUNO_API_KEY = os.environ["PRONTUNO_SENDING_KEY"]
DEFAULT_FROM_EMAIL = "Acme <hello@mg.example.com>"
```

Then send email the usual Django way:

```python
from django.core.mail import EmailMultiAlternatives

message = EmailMultiAlternatives(
    subject="Your report",
    body="The report is attached.",
    to=["ada@example.com"],
    reply_to=["support@example.com"],
    headers={"X-Entity-Ref-ID": "order-1234"},
)
message.attach_alternative("<p>The report is attached.</p>", "text/html")
message.attach_file("report.pdf")
message.send()

print(message.prontuno_response["emails"])  # the API's response, with each email's ID
```

Use a sending key bound to the domain in `DEFAULT_FROM_EMAIL`. The backend takes these options, as `OPTIONS` on Django 6.1 or newer or as `get_connection()` arguments on earlier versions. Each falls back to the setting in brackets:

| Option          | Setting                | Description                                                                  |
| --------------- | ---------------------- | ---------------------------------------------------------------------------- |
| `api_key`       | `PRONTUNO_API_KEY`     | Sending key. Required.                                                       |
| `base_url`      | `PRONTUNO_BASE_URL`    | API endpoint. Falls back to the `PRONTUNO_BASE_URL` environment variable.    |
| `timeout`       | `PRONTUNO_TIMEOUT`     | Seconds allowed for each attempt (default 30).                               |
| `max_retries`   | `PRONTUNO_MAX_RETRIES` | Retries for transient failures (default 2).                                  |
| `fail_silently` |                        | Return instead of raising when a send fails.                                 |

Each message is sent in its own request with a fresh idempotency key, so a timeout or `5xx` is retried without sending the email twice. Attachments, inline images with a `Content-ID`, `cc`, `bcc`, and custom headers are supported. A message Prontuno can't send raises `prontuno.django.UnsupportedMessageError` before any request is made, even with `fail_silently`: one with only `cc` or `bcc` recipients, more than one reply-to address, or an alternative body other than `text/html`.

## Async usage

`AsyncProntuno` takes the same options and has the same resources and methods as `Prontuno`; await each call and iterate `list_all()` with `async for`:

```python
import asyncio
import os

from prontuno import AsyncProntuno


async def main() -> None:
    async with AsyncProntuno(
        sending_key=os.environ["PRONTUNO_SENDING_KEY"],
        management_key=os.environ["PRONTUNO_MANAGEMENT_KEY"],
    ) as prontuno:
        await prontuno.emails.send(
            {"from": "hello@mg.example.com", "to": "ada@example.com", "subject": "Hi", "text": "Hi"}
        )

        async for email in prontuno.emails.list_all(status="delivered"):
            print(email["id"])


asyncio.run(main())
```

Pass an `httpx.AsyncClient` as `http_client` to customise the async HTTP layer. The async client waits between retries with `asyncio.sleep`, so it needs an asyncio event loop.

## Request options

Every resource method accepts per-request keyword options for the timeout, retry count, response size limit, and extra headers. Sends also accept `idempotency_key`:

```python
prontuno.emails.retrieve(
    "email_01kx...",
    timeout=10.0,
    max_retries=1,
    max_response_size=2 * 1024 * 1024,
    headers={"X-Correlation-Id": "job_123"},
)
```

## Development

```bash
uv sync
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest --cov
```

## License

The Prontuno Python SDK is open-sourced software licensed under the [MIT license](LICENSE.md).
