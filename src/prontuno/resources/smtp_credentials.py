from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from typing import Unpack, cast

from .._base import path_id
from .._pagination import aiterate_pages, iterate_pages
from ..types import (
    CreateSmtpCredentialInput,
    CredentialStatusFilter,
    ListResponse,
    RequestOptions,
    SmtpCredential,
    SmtpCredentialWithPassword,
)
from ._resource import AsyncResource, SyncResource

__all__ = ["AsyncSmtpCredentials", "SmtpCredentials"]


def _credential_path(smtp_credential_id: str) -> str:
    return f"smtp-credentials/{path_id('An SMTP credential', smtp_credential_id)}"


class SmtpCredentials(SyncResource):
    def create(
        self, input: CreateSmtpCredentialInput, **options: Unpack[RequestOptions]
    ) -> SmtpCredentialWithPassword:
        """The ``password`` is returned only once, so store it securely. Never retried."""
        return cast(
            "SmtpCredentialWithPassword",
            self._transport.request("POST", "smtp-credentials", body=input, **options),
        )

    def retrieve(
        self, smtp_credential_id: str, **options: Unpack[RequestOptions]
    ) -> SmtpCredential:
        return cast(
            "SmtpCredential",
            self._transport.request("GET", _credential_path(smtp_credential_id), **options),
        )

    def revoke(self, smtp_credential_id: str, **options: Unpack[RequestOptions]) -> None:
        """Permanently revokes the credential. SMTP logins using it fail immediately."""
        self._transport.request("DELETE", _credential_path(smtp_credential_id), **options)

    def reset_password(
        self, smtp_credential_id: str, **options: Unpack[RequestOptions]
    ) -> SmtpCredentialWithPassword:
        """Replaces the password. The old password stops working immediately. Never retried."""
        return cast(
            "SmtpCredentialWithPassword",
            self._transport.request(
                "POST", f"{_credential_path(smtp_credential_id)}/reset-password", **options
            ),
        )

    def list(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        status: CredentialStatusFilter | None = None,
        **options: Unpack[RequestOptions],
    ) -> ListResponse[SmtpCredential]:
        return cast(
            "ListResponse[SmtpCredential]",
            self._transport.request(
                "GET",
                "smtp-credentials",
                query={"limit": limit, "cursor": cursor, "status": status},
                **options,
            ),
        )

    def list_all(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        status: CredentialStatusFilter | None = None,
        max_pages: int | None = None,
        **options: Unpack[RequestOptions],
    ) -> Iterator[SmtpCredential]:
        return iterate_pages(
            lambda page: self.list(limit=limit, cursor=page, status=status, **options),
            cursor,
            max_pages,
        )


class AsyncSmtpCredentials(AsyncResource):
    async def create(
        self, input: CreateSmtpCredentialInput, **options: Unpack[RequestOptions]
    ) -> SmtpCredentialWithPassword:
        """The ``password`` is returned only once, so store it securely. Never retried."""
        return cast(
            "SmtpCredentialWithPassword",
            await self._transport.request("POST", "smtp-credentials", body=input, **options),
        )

    async def retrieve(
        self, smtp_credential_id: str, **options: Unpack[RequestOptions]
    ) -> SmtpCredential:
        return cast(
            "SmtpCredential",
            await self._transport.request("GET", _credential_path(smtp_credential_id), **options),
        )

    async def revoke(self, smtp_credential_id: str, **options: Unpack[RequestOptions]) -> None:
        """Permanently revokes the credential. SMTP logins using it fail immediately."""
        await self._transport.request("DELETE", _credential_path(smtp_credential_id), **options)

    async def reset_password(
        self, smtp_credential_id: str, **options: Unpack[RequestOptions]
    ) -> SmtpCredentialWithPassword:
        """Replaces the password. The old password stops working immediately. Never retried."""
        return cast(
            "SmtpCredentialWithPassword",
            await self._transport.request(
                "POST", f"{_credential_path(smtp_credential_id)}/reset-password", **options
            ),
        )

    async def list(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        status: CredentialStatusFilter | None = None,
        **options: Unpack[RequestOptions],
    ) -> ListResponse[SmtpCredential]:
        return cast(
            "ListResponse[SmtpCredential]",
            await self._transport.request(
                "GET",
                "smtp-credentials",
                query={"limit": limit, "cursor": cursor, "status": status},
                **options,
            ),
        )

    def list_all(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        status: CredentialStatusFilter | None = None,
        max_pages: int | None = None,
        **options: Unpack[RequestOptions],
    ) -> AsyncIterator[SmtpCredential]:
        return aiterate_pages(
            lambda page: self.list(limit=limit, cursor=page, status=status, **options),
            cursor,
            max_pages,
        )
