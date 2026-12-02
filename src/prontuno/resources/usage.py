from __future__ import annotations

from typing import Unpack, cast

from ..types import RequestOptions
from ..types import Usage as UsageResponse
from ._resource import AsyncResource, SyncResource

__all__ = ["AsyncUsage", "Usage"]


class Usage(SyncResource):
    def retrieve(self, **options: Unpack[RequestOptions]) -> UsageResponse:
        """Plan allowance, prepaid credits, and account limits."""
        return cast("UsageResponse", self._transport.request("GET", "usage", **options))


class AsyncUsage(AsyncResource):
    async def retrieve(self, **options: Unpack[RequestOptions]) -> UsageResponse:
        """Plan allowance, prepaid credits, and account limits."""
        return cast("UsageResponse", await self._transport.request("GET", "usage", **options))
