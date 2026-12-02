from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from typing import Any, Unpack, cast

from .._base import path_id
from .._pagination import aiterate_pages, iterate_pages
from ..types import (
    ApiKey,
    ApiKeyType,
    ApiKeyWithSecret,
    CreateApiKeyInput,
    CredentialStatusFilter,
    ListResponse,
    RequestOptions,
)
from ._resource import AsyncResource, SyncResource

__all__ = ["ApiKeys", "AsyncApiKeys"]


def _api_key_path(api_key_id: str) -> str:
    return f"api-keys/{path_id('An API key', api_key_id)}"


def _query(
    limit: int | None,
    cursor: str | None,
    status: CredentialStatusFilter | None,
    type: ApiKeyType | None,
) -> dict[str, Any]:
    return {"limit": limit, "cursor": cursor, "status": status, "type": type}


class ApiKeys(SyncResource):
    """Managing API keys requires a ``management`` API key."""

    def create(
        self, input: CreateApiKeyInput, **options: Unpack[RequestOptions]
    ) -> ApiKeyWithSecret:
        """The plaintext ``key`` is returned only once, so store it securely. Never retried."""
        return cast(
            "ApiKeyWithSecret", self._transport.request("POST", "api-keys", body=input, **options)
        )

    def retrieve(self, api_key_id: str, **options: Unpack[RequestOptions]) -> ApiKey:
        return cast("ApiKey", self._transport.request("GET", _api_key_path(api_key_id), **options))

    def revoke(self, api_key_id: str, **options: Unpack[RequestOptions]) -> None:
        """Permanently revokes the key. Requests using it fail immediately."""
        self._transport.request("DELETE", _api_key_path(api_key_id), **options)

    def list(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        status: CredentialStatusFilter | None = None,
        type: ApiKeyType | None = None,
        **options: Unpack[RequestOptions],
    ) -> ListResponse[ApiKey]:
        """Active keys by default; pass ``status="revoked"`` or ``"all"`` to include others."""
        return cast(
            "ListResponse[ApiKey]",
            self._transport.request(
                "GET", "api-keys", query=_query(limit, cursor, status, type), **options
            ),
        )

    def list_all(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        status: CredentialStatusFilter | None = None,
        type: ApiKeyType | None = None,
        max_pages: int | None = None,
        **options: Unpack[RequestOptions],
    ) -> Iterator[ApiKey]:
        return iterate_pages(
            lambda page: self.list(limit=limit, cursor=page, status=status, type=type, **options),
            cursor,
            max_pages,
        )


class AsyncApiKeys(AsyncResource):
    """Managing API keys requires a ``management`` API key."""

    async def create(
        self, input: CreateApiKeyInput, **options: Unpack[RequestOptions]
    ) -> ApiKeyWithSecret:
        """The plaintext ``key`` is returned only once, so store it securely. Never retried."""
        return cast(
            "ApiKeyWithSecret",
            await self._transport.request("POST", "api-keys", body=input, **options),
        )

    async def retrieve(self, api_key_id: str, **options: Unpack[RequestOptions]) -> ApiKey:
        return cast(
            "ApiKey", await self._transport.request("GET", _api_key_path(api_key_id), **options)
        )

    async def revoke(self, api_key_id: str, **options: Unpack[RequestOptions]) -> None:
        """Permanently revokes the key. Requests using it fail immediately."""
        await self._transport.request("DELETE", _api_key_path(api_key_id), **options)

    async def list(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        status: CredentialStatusFilter | None = None,
        type: ApiKeyType | None = None,
        **options: Unpack[RequestOptions],
    ) -> ListResponse[ApiKey]:
        return cast(
            "ListResponse[ApiKey]",
            await self._transport.request(
                "GET", "api-keys", query=_query(limit, cursor, status, type), **options
            ),
        )

    def list_all(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        status: CredentialStatusFilter | None = None,
        type: ApiKeyType | None = None,
        max_pages: int | None = None,
        **options: Unpack[RequestOptions],
    ) -> AsyncIterator[ApiKey]:
        return aiterate_pages(
            lambda page: self.list(limit=limit, cursor=page, status=status, type=type, **options),
            cursor,
            max_pages,
        )
