from __future__ import annotations

from typing import Any

import pytest

from prontuno import ProntunoConfigError, ProntunoConnectionError
from tests.helpers import json_response, make_async_client, make_client, page

LIST_ALL_CALLS: list[Any] = [
    lambda c, **kw: c.emails.list_all(**kw),
    lambda c, **kw: c.emails.attachments.list_all("email_1", **kw),
    lambda c, **kw: c.domains.list_all(**kw),
    lambda c, **kw: c.suppressions.list_all(**kw),
    lambda c, **kw: c.webhooks.list_all(**kw),
    lambda c, **kw: c.api_keys.list_all(**kw),
    lambda c, **kw: c.smtp_credentials.list_all(**kw),
]


@pytest.mark.parametrize("list_all", LIST_ALL_CALLS)
def test_rejects_repeated_cursors(list_all: Any) -> None:
    recorder, client = make_client(
        lambda *_: json_response(page([], has_more=True, next_cursor="repeat")), max_retries=0
    )
    with pytest.raises(ProntunoConnectionError, match="repeated pagination cursor"):
        list(list_all(client, limit=1))
    assert len(recorder.calls) == 2


@pytest.mark.parametrize("list_all", LIST_ALL_CALLS)
async def test_async_rejects_repeated_cursors(list_all: Any) -> None:
    recorder, client = make_async_client(
        lambda *_: json_response(page([], has_more=True, next_cursor="repeat")), max_retries=0
    )
    with pytest.raises(ProntunoConnectionError, match="repeated pagination cursor"):
        async for _ in list_all(client, limit=1):
            pass  # pragma: no cover
    assert len(recorder.calls) == 2


def test_treats_the_starting_cursor_as_seen() -> None:
    recorder, client = make_client(
        lambda *_: json_response(page([{"id": "x"}], has_more=True, next_cursor="start"))
    )
    with pytest.raises(ProntunoConnectionError, match="repeated pagination cursor"):
        list(client.emails.list_all(cursor="start"))
    assert len(recorder.calls) == 1


def test_caps_the_number_of_pages() -> None:
    counter = iter(range(100))
    recorder, client = make_client(
        lambda *_: json_response(page([], has_more=True, next_cursor=f"c{next(counter)}"))
    )
    with pytest.raises(ProntunoConnectionError, match="exceeded the maximum of 3 pages"):
        list(client.emails.list_all(max_pages=3))
    assert len(recorder.calls) == 3

    with pytest.raises(ProntunoConnectionError, match="maximum of 1 pages"):
        list(client.emails.list_all(max_pages=1))


def test_defaults_to_one_thousand_pages() -> None:
    counter = iter(range(2000))
    recorder, client = make_client(
        lambda *_: json_response(page([], has_more=True, next_cursor=f"c{next(counter)}"))
    )
    with pytest.raises(ProntunoConnectionError, match="maximum of 1000 pages"):
        list(client.domains.list_all())
    assert len(recorder.calls) == 1000


@pytest.mark.parametrize("max_pages", [0, -1, 1.5, True, "10"])
def test_validates_max_pages_when_iteration_starts(max_pages: Any) -> None:
    recorder, client = make_client(lambda *_: json_response(page([])))
    iterator = client.emails.list_all(max_pages=max_pages)
    with pytest.raises(ProntunoConfigError, match="max_pages must be a positive integer"):
        next(iterator)
    assert recorder.calls == []


def test_rejects_has_more_without_a_next_cursor() -> None:
    _, client = make_client(lambda *_: json_response(page([], has_more=True)))
    with pytest.raises(ProntunoConnectionError, match="more results without a next cursor"):
        list(client.emails.list_all())


def test_stops_when_has_more_is_false_even_with_a_cursor() -> None:
    recorder, client = make_client(
        lambda *_: json_response(page([{"id": "a"}], has_more=False, next_cursor="ignored"))
    )
    assert list(client.emails.list_all()) == [{"id": "a"}]
    assert len(recorder.calls) == 1


def test_yields_items_lazily() -> None:
    recorder, client = make_client(
        lambda *_: json_response(page([{"id": "a"}, {"id": "b"}], has_more=True, next_cursor="n"))
    )
    iterator = client.emails.list_all()
    assert recorder.calls == []
    assert next(iterator) == {"id": "a"}
    assert next(iterator) == {"id": "b"}
    assert len(recorder.calls) == 1
