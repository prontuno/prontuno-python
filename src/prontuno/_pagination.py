"""Automatic cursor pagination for the ``list_all()`` generators."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from typing import TypeVar

from .errors import ProntunoConfigError, ProntunoConnectionError
from .types import CursorPagination, ListResponse

_T = TypeVar("_T")

DEFAULT_MAX_PAGES = 1_000


class PaginationGuard:
    """Stops pagination that would never end: too many pages, or a cursor seen before."""

    def __init__(self, max_pages: object, initial_cursor: str | None) -> None:
        resolved = DEFAULT_MAX_PAGES if max_pages is None else max_pages
        if not isinstance(resolved, int) or isinstance(resolved, bool) or resolved <= 0:
            raise ProntunoConfigError("max_pages must be a positive integer")
        self._max_pages = resolved
        self._pages = 0
        self._seen: set[str] = {initial_cursor} if initial_cursor else set()

    def next(self, pagination: CursorPagination) -> str | None:
        self._pages += 1
        if not pagination.get("has_more"):
            return None
        if self._pages >= self._max_pages:
            raise ProntunoConnectionError(
                f"Prontuno API pagination exceeded the maximum of {self._max_pages} pages"
            )

        cursor = pagination.get("next_cursor")
        if not cursor:
            raise ProntunoConnectionError(
                "Prontuno API pagination indicated more results without a next cursor"
            )
        if cursor in self._seen:
            raise ProntunoConnectionError("Prontuno API returned a repeated pagination cursor")

        self._seen.add(cursor)
        return cursor


def iterate_pages(
    fetch_page: Callable[[str | None], ListResponse[_T]],
    cursor: str | None,
    max_pages: int | None,
) -> Iterator[_T]:
    guard = PaginationGuard(max_pages, cursor)
    while True:
        page = fetch_page(cursor)
        yield from page["data"]
        cursor = guard.next(page["pagination"])
        if cursor is None:
            return


async def aiterate_pages(
    fetch_page: Callable[[str | None], Awaitable[ListResponse[_T]]],
    cursor: str | None,
    max_pages: int | None,
) -> AsyncIterator[_T]:
    guard = PaginationGuard(max_pages, cursor)
    while True:
        page = await fetch_page(cursor)
        for item in page["data"]:
            yield item
        cursor = guard.next(page["pagination"])
        if cursor is None:
            return
