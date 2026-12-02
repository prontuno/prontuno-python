from __future__ import annotations

import base64
from collections.abc import AsyncIterator, Iterator, Sequence
from typing import Any, Unpack, cast

from .._base import path_id
from .._http import AsyncTransport, SyncTransport
from .._pagination import aiterate_pages, iterate_pages
from ..types import (
    AttachmentInput,
    Email,
    EmailDetails,
    EmailInput,
    EmailStatus,
    ListResponse,
    RequestOptions,
    SendBatchResponse,
    SendEmailResponse,
    SentEmailAttachment,
)
from ._resource import AsyncResource, SyncResource

__all__ = ["AsyncEmailAttachments", "AsyncEmails", "EmailAttachments", "Emails"]


def _normalize_attachment(attachment: AttachmentInput) -> dict[str, Any]:
    content = attachment.get("content")
    if isinstance(content, bytes | bytearray | memoryview):
        return {
            **attachment,
            "content": base64.b64encode(bytes(content)).decode("ascii"),
            "encoding": "base64",
        }
    return dict(attachment)


def _normalize_email(email: EmailInput) -> dict[str, Any]:
    attachments = email.get("attachments")
    if not attachments:
        return dict(email)
    return {**email, "attachments": [_normalize_attachment(item) for item in attachments]}


def _email_query(
    limit: int | None, cursor: str | None, domain_id: str | None, status: EmailStatus | None
) -> dict[str, Any]:
    return {"limit": limit, "cursor": cursor, "domain_id": domain_id, "status": status}


def _email_path(email_id: str) -> str:
    return f"emails/{path_id('An email', email_id)}"


def _attachment_path(email_id: str, attachment_id: str) -> str:
    return f"{_email_path(email_id)}/attachments/{path_id('An attachment', attachment_id)}"


class EmailAttachments(SyncResource):
    """Attachments on sent emails, each with a fresh one-hour ``download_url``."""

    def list(
        self,
        email_id: str,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        **options: Unpack[RequestOptions],
    ) -> ListResponse[SentEmailAttachment]:
        """One page of a sent email's attachments.

        ``download_url`` is None while a file hasn't finished uploading.
        """
        return cast(
            "ListResponse[SentEmailAttachment]",
            self._transport.request(
                "GET",
                f"{_email_path(email_id)}/attachments",
                query={"limit": limit, "cursor": cursor},
                **options,
            ),
        )

    def list_all(
        self,
        email_id: str,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        max_pages: int | None = None,
        **options: Unpack[RequestOptions],
    ) -> Iterator[SentEmailAttachment]:
        return iterate_pages(
            lambda page: self.list(email_id, limit=limit, cursor=page, **options),
            cursor,
            max_pages,
        )

    def retrieve(
        self, email_id: str, attachment_id: str, **options: Unpack[RequestOptions]
    ) -> SentEmailAttachment:
        """Attachment metadata with a fresh signed ``download_url`` that expires after one hour.

        Raises a 403 ``attachment_unavailable`` error while the file hasn't finished uploading.
        """
        return cast(
            "SentEmailAttachment",
            self._transport.request("GET", _attachment_path(email_id, attachment_id), **options),
        )


class Emails(SyncResource):
    attachments: EmailAttachments

    def __init__(self, transport: SyncTransport) -> None:
        super().__init__(transport)
        self.attachments = EmailAttachments(transport)

    def send(
        self,
        email: EmailInput,
        *,
        idempotency_key: str | None = None,
        **options: Unpack[RequestOptions],
    ) -> SendEmailResponse:
        """Sends one email with the sending key.

        Retried automatically only when ``idempotency_key`` is set.
        """
        return cast(
            "SendEmailResponse",
            self._transport.request(
                "POST",
                "emails",
                body=_normalize_email(email),
                sending=True,
                idempotency_key=idempotency_key,
                **options,
            ),
        )

    def send_batch(
        self,
        emails: Sequence[EmailInput],
        *,
        idempotency_key: str | None = None,
        **options: Unpack[RequestOptions],
    ) -> SendBatchResponse:
        """Sends up to 1,000 separate emails in one request. If any is invalid, nothing is sent."""
        return cast(
            "SendBatchResponse",
            self._transport.request(
                "POST",
                "emails/batch",
                body={"emails": [_normalize_email(email) for email in emails]},
                sending=True,
                idempotency_key=idempotency_key,
                **options,
            ),
        )

    def retrieve(self, email_id: str, **options: Unpack[RequestOptions]) -> EmailDetails:
        """One email with its status, timestamps, stored bodies, and attachments."""
        return cast(
            "EmailDetails", self._transport.request("GET", _email_path(email_id), **options)
        )

    def list(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        domain_id: str | None = None,
        status: EmailStatus | None = None,
        **options: Unpack[RequestOptions],
    ) -> ListResponse[Email]:
        return cast(
            "ListResponse[Email]",
            self._transport.request(
                "GET", "emails", query=_email_query(limit, cursor, domain_id, status), **options
            ),
        )

    def list_all(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        domain_id: str | None = None,
        status: EmailStatus | None = None,
        max_pages: int | None = None,
        **options: Unpack[RequestOptions],
    ) -> Iterator[Email]:
        return iterate_pages(
            lambda page: self.list(
                limit=limit, cursor=page, domain_id=domain_id, status=status, **options
            ),
            cursor,
            max_pages,
        )


class AsyncEmailAttachments(AsyncResource):
    """Attachments on sent emails, each with a fresh one-hour ``download_url``."""

    async def list(
        self,
        email_id: str,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        **options: Unpack[RequestOptions],
    ) -> ListResponse[SentEmailAttachment]:
        return cast(
            "ListResponse[SentEmailAttachment]",
            await self._transport.request(
                "GET",
                f"{_email_path(email_id)}/attachments",
                query={"limit": limit, "cursor": cursor},
                **options,
            ),
        )

    def list_all(
        self,
        email_id: str,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        max_pages: int | None = None,
        **options: Unpack[RequestOptions],
    ) -> AsyncIterator[SentEmailAttachment]:
        return aiterate_pages(
            lambda page: self.list(email_id, limit=limit, cursor=page, **options),
            cursor,
            max_pages,
        )

    async def retrieve(
        self, email_id: str, attachment_id: str, **options: Unpack[RequestOptions]
    ) -> SentEmailAttachment:
        return cast(
            "SentEmailAttachment",
            await self._transport.request(
                "GET", _attachment_path(email_id, attachment_id), **options
            ),
        )


class AsyncEmails(AsyncResource):
    attachments: AsyncEmailAttachments

    def __init__(self, transport: AsyncTransport) -> None:
        super().__init__(transport)
        self.attachments = AsyncEmailAttachments(transport)

    async def send(
        self,
        email: EmailInput,
        *,
        idempotency_key: str | None = None,
        **options: Unpack[RequestOptions],
    ) -> SendEmailResponse:
        return cast(
            "SendEmailResponse",
            await self._transport.request(
                "POST",
                "emails",
                body=_normalize_email(email),
                sending=True,
                idempotency_key=idempotency_key,
                **options,
            ),
        )

    async def send_batch(
        self,
        emails: Sequence[EmailInput],
        *,
        idempotency_key: str | None = None,
        **options: Unpack[RequestOptions],
    ) -> SendBatchResponse:
        return cast(
            "SendBatchResponse",
            await self._transport.request(
                "POST",
                "emails/batch",
                body={"emails": [_normalize_email(email) for email in emails]},
                sending=True,
                idempotency_key=idempotency_key,
                **options,
            ),
        )

    async def retrieve(self, email_id: str, **options: Unpack[RequestOptions]) -> EmailDetails:
        return cast(
            "EmailDetails", await self._transport.request("GET", _email_path(email_id), **options)
        )

    async def list(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        domain_id: str | None = None,
        status: EmailStatus | None = None,
        **options: Unpack[RequestOptions],
    ) -> ListResponse[Email]:
        return cast(
            "ListResponse[Email]",
            await self._transport.request(
                "GET", "emails", query=_email_query(limit, cursor, domain_id, status), **options
            ),
        )

    def list_all(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        domain_id: str | None = None,
        status: EmailStatus | None = None,
        max_pages: int | None = None,
        **options: Unpack[RequestOptions],
    ) -> AsyncIterator[Email]:
        return aiterate_pages(
            lambda page: self.list(
                limit=limit, cursor=page, domain_id=domain_id, status=status, **options
            ),
            cursor,
            max_pages,
        )
