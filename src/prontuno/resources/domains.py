from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from typing import Unpack, cast

from .._base import path_id
from .._pagination import aiterate_pages, iterate_pages
from ..types import CreateDomainInput, Domain, DomainDetails, ListResponse, RequestOptions
from ._resource import AsyncResource, SyncResource

__all__ = ["AsyncDomains", "Domains"]


def _domain_path(domain_id: str) -> str:
    return f"domains/{path_id('A domain', domain_id)}"


class Domains(SyncResource):
    def create(self, input: CreateDomainInput, **options: Unpack[RequestOptions]) -> DomainDetails:
        """Adds a sending domain. The response lists the DNS records to publish."""
        return cast(
            "DomainDetails", self._transport.request("POST", "domains", body=input, **options)
        )

    def retrieve(self, domain_id: str, **options: Unpack[RequestOptions]) -> DomainDetails:
        return cast(
            "DomainDetails", self._transport.request("GET", _domain_path(domain_id), **options)
        )

    def list(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        **options: Unpack[RequestOptions],
    ) -> ListResponse[Domain]:
        return cast(
            "ListResponse[Domain]",
            self._transport.request(
                "GET", "domains", query={"limit": limit, "cursor": cursor}, **options
            ),
        )

    def list_all(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        max_pages: int | None = None,
        **options: Unpack[RequestOptions],
    ) -> Iterator[Domain]:
        return iterate_pages(
            lambda page: self.list(limit=limit, cursor=page, **options), cursor, max_pages
        )


class AsyncDomains(AsyncResource):
    async def create(
        self, input: CreateDomainInput, **options: Unpack[RequestOptions]
    ) -> DomainDetails:
        """Adds a sending domain. The response lists the DNS records to publish."""
        return cast(
            "DomainDetails", await self._transport.request("POST", "domains", body=input, **options)
        )

    async def retrieve(self, domain_id: str, **options: Unpack[RequestOptions]) -> DomainDetails:
        return cast(
            "DomainDetails",
            await self._transport.request("GET", _domain_path(domain_id), **options),
        )

    async def list(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        **options: Unpack[RequestOptions],
    ) -> ListResponse[Domain]:
        return cast(
            "ListResponse[Domain]",
            await self._transport.request(
                "GET", "domains", query={"limit": limit, "cursor": cursor}, **options
            ),
        )

    def list_all(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        max_pages: int | None = None,
        **options: Unpack[RequestOptions],
    ) -> AsyncIterator[Domain]:
        return aiterate_pages(
            lambda page: self.list(limit=limit, cursor=page, **options), cursor, max_pages
        )
