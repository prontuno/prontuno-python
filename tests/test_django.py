from __future__ import annotations

import base64
from email.message import MIMEPart
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any

import django
import httpx
import pytest
from django.core import mail
from django.core.mail import EmailMessage, EmailMultiAlternatives
from django.test import override_settings
from django.utils.translation import gettext_lazy

import prontuno.django as prontuno_django
from prontuno import Prontuno, ProntunoApiError, ProntunoConfigError
from prontuno.django import EmailBackend, UnsupportedMessageError, build_email

from .helpers import BASE, Recorder, api_error, json_response, make_client, sequence

BACKEND = "prontuno.django.EmailBackend"
ACCEPTED = {
    "emails": [
        {
            "id": "email_1",
            "to": "ada@example.com",
            "status": "queued",
            "rejection_code": None,
            "rejection_reason": None,
        }
    ]
}


def accepted() -> httpx.Response:
    return json_response(ACCEPTED, 202)


def send_mail_with(client: Prontuno) -> int:
    """Sends through Django's own send_mail(), configured the way each Django version expects."""
    if django.VERSION >= (6, 1):
        mailers = {"default": {"BACKEND": BACKEND, "OPTIONS": {"client": client}}}
        with override_settings(MAILERS=mailers):
            return mail.send_mail("Hello", "Hi Ada", None, ["ada@example.com"])
    connection = mail.get_connection(BACKEND, client=client)
    return mail.send_mail("Hello", "Hi Ada", None, ["ada@example.com"], connection=connection)


def test_send_mail_sends_through_the_api() -> None:
    recorder, client = make_client(lambda _attempt, _request: accepted(), sending_key="pno_send")

    assert send_mail_with(client) == 1
    assert recorder.lines == [f"POST {BASE}/emails"]
    assert recorder.auth() == ["Bearer pno_send"]
    assert recorder.calls[0].headers["idempotency-key"]
    assert recorder.body(0) == {
        "from": "Acme <hello@mg.example.com>",
        "to": ["ada@example.com"],
        "subject": "Hello",
        "text": "Hi Ada",
    }


def test_converts_a_full_message() -> None:
    recorder, client = make_client(lambda _attempt, _request: accepted())
    message = EmailMultiAlternatives(
        subject="Your report",
        body="The report is attached.",
        from_email="Reports <reports@mg.example.com>",
        to=["ada@example.com"],
        cc=["team@example.com"],
        bcc=["audit@example.com"],
        reply_to=["support@example.com"],
        headers={"X-Entity-Ref-ID": "order-1234"},
    )
    message.attach_alternative("<p>The report is attached.</p>", "text/html")
    message.attach("report.pdf", b"%PDF-1.7", "application/pdf")
    message.attach("notes.txt", "plain notes", "text/plain")
    # Django 6.0+ attaches MIMEPart objects; earlier versions attach MIMEBase ones.
    logo = MIMEPart()
    logo.set_content(
        b"\x89PNG\r\n", "image", "png", disposition="inline", filename="logo.png", cid="<logo>"
    )
    banner = MIMEImage(b"GIF89a", "gif")
    banner.add_header("Content-ID", "<banner>")
    terms = MIMEText("Terms apply.")
    terms.add_header("Content-Disposition", "attachment", filename="terms.txt")
    message.attachments.extend([logo, banner, terms])

    assert EmailBackend(client=client).send_messages([message]) == 1

    def encoded(data: bytes) -> str:
        return base64.b64encode(data).decode()

    assert recorder.body(0) == {
        "from": "Reports <reports@mg.example.com>",
        "to": ["ada@example.com"],
        "cc": ["team@example.com"],
        "bcc": ["audit@example.com"],
        "reply_to": "support@example.com",
        "subject": "Your report",
        "headers": {"X-Entity-Ref-ID": "order-1234"},
        "text": "The report is attached.",
        "html": "<p>The report is attached.</p>",
        "attachments": [
            {
                "filename": "report.pdf",
                "content": encoded(b"%PDF-1.7"),
                "content_type": "application/pdf",
                "encoding": "base64",
            },
            {
                "filename": "notes.txt",
                "content": encoded(b"plain notes"),
                "content_type": "text/plain",
                "encoding": "base64",
            },
            {
                "filename": "logo.png",
                "content": encoded(b"\x89PNG\r\n"),
                "content_type": "image/png",
                "content_id": "logo",
                "encoding": "base64",
            },
            {
                "filename": "banner",
                "content": encoded(b"GIF89a"),
                "content_type": "image/gif",
                "content_id": "banner",
                "encoding": "base64",
            },
            {
                "filename": "terms.txt",
                "content": encoded(b"Terms apply."),
                "content_type": "text/plain",
                "encoding": "base64",
            },
        ],
    }
    assert message.prontuno_response == ACCEPTED  # type: ignore[attr-defined]


def test_resolves_lazy_translations() -> None:
    message = EmailMessage(gettext_lazy("Welcome"), gettext_lazy("Hi"), to=["ada@example.com"])

    email = build_email(message)

    assert email["subject"] == "Welcome"
    assert email["text"] == "Hi"


def test_html_content_subtype_is_the_html_body() -> None:
    message = EmailMessage("Hi", "<p>Hi</p>", to=["ada@example.com"])
    message.content_subtype = "html"

    email = build_email(message)

    assert email["html"] == "<p>Hi</p>"
    assert "text" not in email


def test_html_only_alternative_and_bytes_content() -> None:
    message = EmailMultiAlternatives("Hi", "", to=["ada@example.com"])
    message.alternatives = [(b"<p>Hi</p>", "text/html")]

    email = build_email(message)

    assert email["html"] == "<p>Hi</p>"
    assert "text" not in email


def test_from_and_reply_to_headers_override_the_message() -> None:
    message = EmailMessage(
        "Hi",
        "Hi",
        "hello@mg.example.com",
        ["ada@example.com"],
        reply_to=["ignored@example.com"],
        headers={"From": "Acme <news@mg.example.com>", "Reply-To": "Help <help@example.com>"},
    )

    email = build_email(message)

    assert email["from"] == "Acme <news@mg.example.com>"
    assert email["reply_to"] == "Help <help@example.com>"
    assert "headers" not in email


def test_guesses_a_missing_attachment_type() -> None:
    message = EmailMessage("Hi", "Hi", to=["ada@example.com"])
    # Django's attach() guesses the type itself, so add the attachments directly.
    message.attachments.extend([("photo.jpg", b"jpg", None), ("", b"data", None)])

    email = build_email(message)

    assert [item["content_type"] for item in email["attachments"]] == [
        "image/jpeg",
        "application/octet-stream",
    ]


@pytest.mark.parametrize(
    ("message", "error"),
    [
        (EmailMessage("Hi", "Hi", bcc=["ada@example.com"]), "at least one 'to' recipient"),
        (
            EmailMessage("Hi", "Hi", to=["a@example.com"], reply_to=["b@example.com", "c@x.com"]),
            "only one reply-to",
        ),
        (
            EmailMessage("Hi", "Hi", to=["a@x.com"], headers={"Reply-To": "b@x.com, c@x.com"}),
            "only one reply-to",
        ),
        (
            EmailMessage("Hi", "Hi", to=["a@example.com"], headers={"To": "b@example.com"}),
            "overriding the To header",
        ),
    ],
)
def test_rejects_unsupported_messages(message: EmailMessage, error: str) -> None:
    with pytest.raises(UnsupportedMessageError, match=error):
        build_email(message)


def test_rejects_unsupported_alternatives() -> None:
    calendar = EmailMultiAlternatives("Hi", "Hi", to=["ada@example.com"])
    calendar.attach_alternative("BEGIN:VCALENDAR", "text/calendar")
    with pytest.raises(UnsupportedMessageError, match="not text/calendar"):
        build_email(calendar)

    two_html = EmailMultiAlternatives("Hi", "<p>Hi</p>", to=["ada@example.com"])
    two_html.content_subtype = "html"
    two_html.attach_alternative("<p>Hi again</p>", "text/html")
    with pytest.raises(UnsupportedMessageError, match="one HTML body"):
        build_email(two_html)


def test_rejects_unsupported_mime_attachments() -> None:
    unnamed = EmailMessage("Hi", "Hi", to=["ada@example.com"])
    unnamed.attachments.append(MIMEText("no name"))
    with pytest.raises(UnsupportedMessageError, match="filename or Content-ID"):
        build_email(unnamed)

    nested = EmailMessage("Hi", "Hi", to=["ada@example.com"])
    part = MIMEMultipart()
    part.add_header("Content-Disposition", "attachment", filename="nested.eml")
    nested.attachments.append(part)
    with pytest.raises(UnsupportedMessageError, match="multipart"):
        build_email(nested)


def test_unsupported_messages_raise_even_when_failing_silently() -> None:
    recorder, client = make_client(lambda _attempt, _request: accepted())
    backend = EmailBackend(fail_silently=True, client=client)

    with pytest.raises(UnsupportedMessageError):
        backend.send_messages([EmailMessage("Hi", "Hi", bcc=["ada@example.com"])])
    assert recorder.calls == []


def test_skips_messages_without_recipients() -> None:
    recorder, client = make_client(lambda _attempt, _request: accepted())
    backend = EmailBackend(client=client)

    assert backend.send_messages([]) == 0
    assert backend.send_messages([EmailMessage("Hi", "Hi")]) == 0
    assert recorder.calls == []


def test_api_errors_raise_unless_failing_silently() -> None:
    def respond() -> Any:
        return sequence(api_error(422, "validation_error"), accepted())

    messages = [
        EmailMessage("One", "Hi", to=["ada@example.com"]),
        EmailMessage("Two", "Hi", to=["grace@example.com"]),
    ]
    _, client = make_client(respond())
    with pytest.raises(ProntunoApiError):
        EmailBackend(client=client).send_messages(messages)

    recorder, client = make_client(respond())
    assert EmailBackend(fail_silently=True, client=client).send_messages(messages) == 1
    assert len(recorder.calls) == 2


def test_creates_its_client_from_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    recorder = Recorder(lambda _attempt, _request: accepted())
    created: list[dict[str, Any]] = []

    def factory(**options: Any) -> Prontuno:
        created.append(options)
        transport = httpx.MockTransport(recorder.handle)
        return Prontuno(http_client=httpx.Client(transport=transport), **options)

    monkeypatch.setattr(prontuno_django, "Prontuno", factory)
    messages = [EmailMessage("Hi", "Hi", to=["ada@example.com"])] * 2

    with override_settings(
        PRONTUNO_API_KEY="pno_settings",
        PRONTUNO_BASE_URL="https://api.example.test/v1",
        PRONTUNO_TIMEOUT=7,
        PRONTUNO_MAX_RETRIES=5,
    ):
        backend = EmailBackend()
        assert backend.send_messages(messages) == 2
        assert backend.client is None

    assert len(created) == 1
    assert created[0]["sending_key"] == "pno_settings"
    assert created[0]["base_url"] == "https://api.example.test/v1"
    assert created[0]["timeout"] == 7
    assert created[0]["max_retries"] == 5
    assert created[0]["app_info"].startswith("django/")
    assert recorder.auth() == ["Bearer pno_settings"] * 2

    with override_settings(PRONTUNO_API_KEY="pno_settings", PRONTUNO_TIMEOUT=7):
        backend = EmailBackend(api_key="pno_kwarg", timeout=3, max_retries=0)
        with backend:
            assert backend.open() is False
            backend.send_messages(messages[:1])
            assert backend.client is not None
        assert backend.client is None

    assert created[1]["sending_key"] == "pno_kwarg"
    assert created[1]["timeout"] == 3
    assert created[1]["max_retries"] == 0


def test_missing_api_key() -> None:
    message = EmailMessage("Hi", "Hi", to=["ada@example.com"])

    with pytest.raises(ProntunoConfigError):
        EmailBackend().send_messages([message])
    assert EmailBackend(fail_silently=True).send_messages([message]) == 0


def test_does_not_close_a_client_it_was_given() -> None:
    recorder, client = make_client(lambda _attempt, _request: accepted())
    backend = EmailBackend(client=client)

    with backend:
        backend.send_messages([EmailMessage("Hi", "Hi", to=["ada@example.com"])])
    backend.close()

    assert backend.client is client
    assert len(recorder.calls) == 1
