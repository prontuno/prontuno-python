from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from datetime import datetime
from typing import Literal, Unpack, cast

from .._base import path_id
from .._pagination import aiterate_pages, iterate_pages
from ..types import (
    CreateWebhookInput,
    ListResponse,
    RequestOptions,
    UpdateWebhookInput,
    Webhook,
    WebhookEvent,
    WebhookSecret,
    WebhookWithSecret,
)
from ..webhooks import (
    DEFAULT_TOLERANCE,
    Payload,
    construct_webhook_event,
    verify_webhook_signature,
)
from ._resource import AsyncResource, SyncResource

__all__ = ["AsyncWebhooks", "Webhooks"]


def _webhook_path(webhook_id: str) -> str:
    return f"webhooks/{path_id('A webhook', webhook_id)}"


class _SignatureHelpers:
    @staticmethod
    def verify_signature(
        payload: Payload,
        signature: str | None,
        secret: str,
        *,
        tolerance: float = DEFAULT_TOLERANCE,
        now: float | datetime | None = None,
    ) -> Literal[True]:
        """Same as ``prontuno.verify_webhook_signature()``."""
        return verify_webhook_signature(payload, signature, secret, tolerance=tolerance, now=now)

    @staticmethod
    def construct_event(
        payload: Payload,
        signature: str | None,
        secret: str,
        *,
        tolerance: float = DEFAULT_TOLERANCE,
        now: float | datetime | None = None,
    ) -> WebhookEvent:
        """Same as ``prontuno.construct_webhook_event()``."""
        return construct_webhook_event(payload, signature, secret, tolerance=tolerance, now=now)


class Webhooks(SyncResource, _SignatureHelpers):
    def create(
        self, input: CreateWebhookInput, **options: Unpack[RequestOptions]
    ) -> WebhookWithSecret:
        """The signing ``secret`` is returned only once, so store it securely."""
        return cast(
            "WebhookWithSecret", self._transport.request("POST", "webhooks", body=input, **options)
        )

    def retrieve(self, webhook_id: str, **options: Unpack[RequestOptions]) -> Webhook:
        return cast("Webhook", self._transport.request("GET", _webhook_path(webhook_id), **options))

    def update(
        self, webhook_id: str, input: UpdateWebhookInput, **options: Unpack[RequestOptions]
    ) -> Webhook:
        """Changes some fields. Never retried automatically."""
        return cast(
            "Webhook",
            self._transport.request("PATCH", _webhook_path(webhook_id), body=input, **options),
        )

    def delete(self, webhook_id: str, **options: Unpack[RequestOptions]) -> None:
        self._transport.request("DELETE", _webhook_path(webhook_id), **options)

    def rotate_secret(self, webhook_id: str, **options: Unpack[RequestOptions]) -> WebhookSecret:
        """Issues a new signing secret. The previous one stops working immediately."""
        return cast(
            "WebhookSecret",
            self._transport.request(
                "POST", f"{_webhook_path(webhook_id)}/rotate-secret", **options
            ),
        )

    def list(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        **options: Unpack[RequestOptions],
    ) -> ListResponse[Webhook]:
        return cast(
            "ListResponse[Webhook]",
            self._transport.request(
                "GET", "webhooks", query={"limit": limit, "cursor": cursor}, **options
            ),
        )

    def list_all(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        max_pages: int | None = None,
        **options: Unpack[RequestOptions],
    ) -> Iterator[Webhook]:
        return iterate_pages(
            lambda page: self.list(limit=limit, cursor=page, **options), cursor, max_pages
        )


class AsyncWebhooks(AsyncResource, _SignatureHelpers):
    async def create(
        self, input: CreateWebhookInput, **options: Unpack[RequestOptions]
    ) -> WebhookWithSecret:
        """The signing ``secret`` is returned only once, so store it securely."""
        return cast(
            "WebhookWithSecret",
            await self._transport.request("POST", "webhooks", body=input, **options),
        )

    async def retrieve(self, webhook_id: str, **options: Unpack[RequestOptions]) -> Webhook:
        return cast(
            "Webhook", await self._transport.request("GET", _webhook_path(webhook_id), **options)
        )

    async def update(
        self, webhook_id: str, input: UpdateWebhookInput, **options: Unpack[RequestOptions]
    ) -> Webhook:
        """Changes some fields. Never retried automatically."""
        return cast(
            "Webhook",
            await self._transport.request(
                "PATCH", _webhook_path(webhook_id), body=input, **options
            ),
        )

    async def delete(self, webhook_id: str, **options: Unpack[RequestOptions]) -> None:
        await self._transport.request("DELETE", _webhook_path(webhook_id), **options)

    async def rotate_secret(
        self, webhook_id: str, **options: Unpack[RequestOptions]
    ) -> WebhookSecret:
        """Issues a new signing secret. The previous one stops working immediately."""
        return cast(
            "WebhookSecret",
            await self._transport.request(
                "POST", f"{_webhook_path(webhook_id)}/rotate-secret", **options
            ),
        )

    async def list(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        **options: Unpack[RequestOptions],
    ) -> ListResponse[Webhook]:
        return cast(
            "ListResponse[Webhook]",
            await self._transport.request(
                "GET", "webhooks", query={"limit": limit, "cursor": cursor}, **options
            ),
        )

    def list_all(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        max_pages: int | None = None,
        **options: Unpack[RequestOptions],
    ) -> AsyncIterator[Webhook]:
        return aiterate_pages(
            lambda page: self.list(limit=limit, cursor=page, **options), cursor, max_pages
        )
