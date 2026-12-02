from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from typing import Unpack, cast

from .._base import path_id
from .._pagination import aiterate_pages, iterate_pages
from ..types import CreateSuppressionInput, ListResponse, RequestOptions, Suppression
from ._resource import AsyncResource, SyncResource

__all__ = ["AsyncSuppressions", "Suppressions"]


def _suppression_path(id_or_email: str) -> str:
    return f"suppressions/{path_id('A suppression', id_or_email)}"


class Suppressions(SyncResource):
    def create(
        self, input: CreateSuppressionInput, **options: Unpack[RequestOptions]
    ) -> Suppression:
        return cast(
            "Suppression", self._transport.request("POST", "suppressions", body=input, **options)
        )

    def retrieve(self, id_or_email: str, **options: Unpack[RequestOptions]) -> Suppression:
        """Looks up a suppression by its ID or by email address."""
        return cast(
            "Suppression", self._transport.request("GET", _suppression_path(id_or_email), **options)
        )

    def delete(self, id_or_email: str, **options: Unpack[RequestOptions]) -> None:
        """Removes a manual suppression by its ID or by email address."""
        self._transport.request("DELETE", _suppression_path(id_or_email), **options)

    def list(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        email: str | None = None,
        **options: Unpack[RequestOptions],
    ) -> ListResponse[Suppression]:
        return cast(
            "ListResponse[Suppression]",
            self._transport.request(
                "GET",
                "suppressions",
                query={"limit": limit, "cursor": cursor, "email": email},
                **options,
            ),
        )

    def list_all(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        email: str | None = None,
        max_pages: int | None = None,
        **options: Unpack[RequestOptions],
    ) -> Iterator[Suppression]:
        return iterate_pages(
            lambda page: self.list(limit=limit, cursor=page, email=email, **options),
            cursor,
            max_pages,
        )


class AsyncSuppressions(AsyncResource):
    async def create(
        self, input: CreateSuppressionInput, **options: Unpack[RequestOptions]
    ) -> Suppression:
        return cast(
            "Suppression",
            await self._transport.request("POST", "suppressions", body=input, **options),
        )

    async def retrieve(self, id_or_email: str, **options: Unpack[RequestOptions]) -> Suppression:
        """Looks up a suppression by its ID or by email address."""
        return cast(
            "Suppression",
            await self._transport.request("GET", _suppression_path(id_or_email), **options),
        )

    async def delete(self, id_or_email: str, **options: Unpack[RequestOptions]) -> None:
        """Removes a manual suppression by its ID or by email address."""
        await self._transport.request("DELETE", _suppression_path(id_or_email), **options)

    async def list(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        email: str | None = None,
        **options: Unpack[RequestOptions],
    ) -> ListResponse[Suppression]:
        return cast(
            "ListResponse[Suppression]",
            await self._transport.request(
                "GET",
                "suppressions",
                query={"limit": limit, "cursor": cursor, "email": email},
                **options,
            ),
        )

    def list_all(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        email: str | None = None,
        max_pages: int | None = None,
        **options: Unpack[RequestOptions],
    ) -> AsyncIterator[Suppression]:
        return aiterate_pages(
            lambda page: self.list(limit=limit, cursor=page, email=email, **options),
            cursor,
            max_pages,
        )
