"""Django email backend that sends through the Prontuno API.

Install the extra, then point Django at the backend. On Django 6.1 and later::

    MAILERS = {
        "default": {
            "BACKEND": "prontuno.django.EmailBackend",
            "OPTIONS": {"api_key": os.environ["PRONTUNO_API_KEY"]},
        },
    }

On earlier versions::

    EMAIL_BACKEND = "prontuno.django.EmailBackend"
    PRONTUNO_API_KEY = os.environ["PRONTUNO_API_KEY"]

Then ``send_mail()``, ``EmailMessage.send()`` and everything built on them send through
Prontuno.
"""

from __future__ import annotations

import mimetypes
import uuid
from collections.abc import Sequence
from email.message import Message
from typing import Any

try:
    from django.conf import settings
    from django.core.mail.backends.base import BaseEmailBackend
    from django.core.mail.message import EmailMessage
except ImportError as error:  # pragma: no cover - exercised only without Django installed
    raise ImportError(
        'prontuno.django needs Django. Install it with: pip install "prontuno[django]"'
    ) from error

from ._client import Prontuno
from .errors import ProntunoError
from .types import AttachmentInput, EmailInput

__all__ = ["EmailBackend", "UnsupportedMessageError"]

_RECIPIENT_HEADERS = frozenset({"to", "cc", "bcc", "subject"})


class UnsupportedMessageError(ProntunoError, ValueError):
    """A Django message uses something the Prontuno API can't send.

    Raised even when ``fail_silently`` is set, because retrying won't help.
    """


class EmailBackend(BaseEmailBackend):
    """Sends Django email through the Prontuno API, one request per message.

    Takes these options, as ``MAILERS`` ``OPTIONS`` on Django 6.1 and later, or as keyword
    arguments to ``get_connection()``. An option you leave out falls back to the Django setting
    in brackets.

    - ``api_key`` (``PRONTUNO_API_KEY``): a sending key bound to the domain you send from.
      Required unless you pass ``client``.
    - ``base_url`` (``PRONTUNO_BASE_URL``): API endpoint. Falls back to the
      ``PRONTUNO_BASE_URL`` environment variable, then the production API.
    - ``timeout`` (``PRONTUNO_TIMEOUT``): seconds allowed for each attempt (default 30).
    - ``max_retries`` (``PRONTUNO_MAX_RETRIES``): retries for transient failures (default 2).
    - ``fail_silently``: return without raising when a send fails. Messages Prontuno can't
      represent still raise ``UnsupportedMessageError``.

    Pass ``client`` to send with a ``Prontuno`` client you configured yourself. The backend
    doesn't close a client you pass in.

    Each send gets a fresh idempotency key, so the SDK can safely retry it after a timeout or a
    5xx without sending the email twice. After sending, the API's response is stored on the
    message as ``message.prontuno_response``.
    """

    def __init__(
        self,
        fail_silently: bool = False,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        client: Prontuno | None = None,
        **kwargs: Any,
    ) -> None:
        # Django 6.1 deprecated passing fail_silently to BaseEmailBackend, so keep it here.
        super().__init__(**kwargs)
        self.fail_silently = fail_silently
        self.api_key = api_key if api_key is not None else _setting("PRONTUNO_API_KEY")
        self.base_url = base_url if base_url is not None else _setting("PRONTUNO_BASE_URL")
        self.timeout = timeout if timeout is not None else _setting("PRONTUNO_TIMEOUT")
        self.max_retries = (
            max_retries if max_retries is not None else _setting("PRONTUNO_MAX_RETRIES")
        )
        self.client = client
        self._owns_client = False

    def open(self) -> bool:
        """Creates the API client. Returns True if it created one, as Django expects."""
        if self.client is not None:
            return False
        try:
            self.client = Prontuno(
                sending_key=self.api_key,
                base_url=self.base_url,
                timeout=self.timeout,
                max_retries=self.max_retries,
                app_info=f"django/{_django_version()}",
            )
        except ProntunoError:
            if not self.fail_silently:
                raise
            return False
        self._owns_client = True
        return True

    def close(self) -> None:
        """Closes the API client if this backend created it."""
        if self.client is not None and self._owns_client:
            try:
                self.client.close()
            finally:
                self.client = None
                self._owns_client = False

    def send_messages(self, email_messages: Sequence[EmailMessage]) -> int:
        """Sends each message and returns how many the API accepted."""
        if not email_messages:
            return 0
        created = self.open()
        if self.client is None:
            return 0
        sent = 0
        try:
            for message in email_messages:
                if self._send(self.client, message):
                    sent += 1
        finally:
            if created:
                self.close()
        return sent

    def _send(self, client: Prontuno, message: EmailMessage) -> bool:
        if not message.recipients():
            return False
        email = build_email(message)
        try:
            response = client.emails.send(email, idempotency_key=str(uuid.uuid4()))
        except ProntunoError:
            if not self.fail_silently:
                raise
            return False
        message.prontuno_response = response  # type: ignore[attr-defined]
        return True


def build_email(message: EmailMessage) -> EmailInput:
    """Converts a Django ``EmailMessage`` into a Prontuno send request.

    Raises:
        UnsupportedMessageError: The message has no ``to`` recipient, more than one reply-to
            address, a non-HTML alternative, or a header Prontuno sets itself.
    """
    if not message.to:
        raise UnsupportedMessageError(
            "Prontuno needs at least one 'to' recipient; cc and bcc alone aren't enough."
        )

    headers: dict[str, str | int | float | bool | None] = {}
    sender = message.from_email
    reply_to = list(message.reply_to)
    for name, value in message.extra_headers.items():
        lowered = name.lower()
        if lowered == "from":
            sender = str(value)
        elif lowered == "reply-to":
            reply_to = [address.strip() for address in str(value).split(",") if address.strip()]
        elif lowered in _RECIPIENT_HEADERS:
            raise UnsupportedMessageError(
                f"Prontuno doesn't support overriding the {name} header; "
                "set it on the message instead."
            )
        else:
            headers[name] = value

    # str() resolves lazy translations, such as a subject built with gettext_lazy().
    email: EmailInput = {"from": sender, "to": list(message.to), "subject": str(message.subject)}
    if message.cc:
        email["cc"] = list(message.cc)
    if message.bcc:
        email["bcc"] = list(message.bcc)
    if len(reply_to) > 1:
        raise UnsupportedMessageError("Prontuno supports only one reply-to address.")
    if reply_to:
        email["reply_to"] = reply_to[0]
    if headers:
        email["headers"] = headers

    if message.body:
        email["html" if message.content_subtype == "html" else "text"] = str(message.body)
    for content, mimetype in getattr(message, "alternatives", ()):
        if mimetype != "text/html":
            raise UnsupportedMessageError(
                f"Prontuno supports only text/html alternatives, not {mimetype}."
            )
        if "html" in email:
            raise UnsupportedMessageError("Prontuno supports only one HTML body per message.")
        email["html"] = content.decode() if isinstance(content, bytes) else str(content)

    attachments = [_attachment(item) for item in message.attachments]
    if attachments:
        email["attachments"] = attachments
    return email


def _attachment(item: Any) -> AttachmentInput:
    if isinstance(item, Message):
        return _mime_attachment(item)
    filename, content, mimetype = item
    data = content.encode() if isinstance(content, str) else bytes(content)
    if not mimetype:
        mimetype = mimetypes.guess_type(filename or "")[0] or "application/octet-stream"
    return {"filename": filename, "content": data, "content_type": mimetype}


def _mime_attachment(part: Message) -> AttachmentInput:
    filename = part.get_filename()
    content_id = part.get("Content-ID")
    if not filename and not content_id:
        raise UnsupportedMessageError(
            "Prontuno needs a filename or Content-ID for each attachment."
        )
    payload = part.get_payload(decode=True)
    if not isinstance(payload, bytes):
        raise UnsupportedMessageError("Prontuno can't attach multipart MIME parts.")
    attachment: AttachmentInput = {
        "filename": filename or str(content_id).strip("<>"),
        "content": payload,
        "content_type": part.get_content_type(),
    }
    if content_id:
        attachment["content_id"] = str(content_id).strip("<>")
    return attachment


def _setting(name: str) -> Any:
    return getattr(settings, name, None)


def _django_version() -> str:
    import django

    return django.get_version()
