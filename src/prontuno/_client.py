from __future__ import annotations

from types import TracebackType
from typing import Self

import httpx

from ._base import ClientConfig, ResponseMetadata, build_config
from ._http import AsyncTransport, SyncTransport
from .errors import ProntunoConfigError
from .resources.api_keys import ApiKeys, AsyncApiKeys
from .resources.domains import AsyncDomains, Domains
from .resources.emails import AsyncEmails, Emails
from .resources.smtp_credentials import AsyncSmtpCredentials, SmtpCredentials
from .resources.suppressions import AsyncSuppressions, Suppressions
from .resources.usage import AsyncUsage, Usage
from .resources.webhooks import AsyncWebhooks, Webhooks

__all__ = ["AsyncProntuno", "Prontuno"]


class Prontuno:
    """Client for the Prontuno API.

    Pass one API key for every request, or separate keys:
    ``Prontuno(sending_key=..., management_key=...)``. Sends use the sending key and every other
    request uses the management key.

    Args:
        api_key: One key for every request. ``sending_key`` and ``management_key`` take
            precedence over it.
        sending_key: Domain-bound sending key, used for ``emails.send()`` and
            ``emails.send_batch()``.
        management_key: Management key, used for every other request.
        base_url: API endpoint. Defaults to ``PRONTUNO_BASE_URL``, then
            ``https://api.prontuno.net/v1``. Must use HTTPS except for loopback hosts.
        timeout: Seconds allowed for each attempt (default 30).
        max_retries: Retries for transient failures (default 2).
        max_response_size: Largest response body accepted, in bytes (default 10 MiB).
        app_info: Identifies your application, for example ``"my-app/1.2.0"``. It's added after
            the SDK's own ``prontuno-python/<version>`` User-Agent.
        http_client: An ``httpx.Client`` to send requests with. The SDK doesn't close a client
            you pass in.
    """

    emails: Emails
    domains: Domains
    suppressions: Suppressions
    webhooks: Webhooks
    api_keys: ApiKeys
    smtp_credentials: SmtpCredentials
    usage: Usage

    def __init__(
        self,
        api_key: str | None = None,
        *,
        sending_key: str | None = None,
        management_key: str | None = None,
        base_url: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        max_response_size: int | None = None,
        app_info: str | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        config = build_config(
            api_key=api_key,
            sending_key=sending_key,
            management_key=management_key,
            base_url=base_url,
            timeout=timeout,
            max_retries=max_retries,
            max_response_size=max_response_size,
            app_info=app_info,
        )
        if http_client is not None and not isinstance(http_client, httpx.Client):
            raise ProntunoConfigError("http_client must be an httpx.Client")
        owns_client = http_client is None
        self._setup(config, http_client or httpx.Client(), owns_client=owns_client)

    def _setup(self, config: ClientConfig, client: httpx.Client, *, owns_client: bool) -> None:
        self._transport = SyncTransport(config, client, owns_client=owns_client)
        self.emails = Emails(self._transport)
        self.domains = Domains(self._transport)
        self.suppressions = Suppressions(self._transport)
        self.webhooks = Webhooks(self._transport)
        self.api_keys = ApiKeys(self._transport)
        self.smtp_credentials = SmtpCredentials(self._transport)
        self.usage = Usage(self._transport)

    def with_sending_key(self, sending_key: str) -> Prontuno:
        """Returns a client that sends with another domain's sending key.

        Every other setting, including the management key, is kept. The new client shares this
        client's connection pool, so close this client (not the copy) when you're done.
        """
        copy = object.__new__(type(self))
        copy._setup(
            self._transport.config.with_sending_key(sending_key),
            self._transport.client,
            owns_client=False,
        )
        return copy

    @property
    def base_url(self) -> str:
        return self._transport.config.base_url

    @property
    def last_response(self) -> ResponseMetadata | None:
        """Request ID and rate-limit values from the most recently completed response."""
        return self._transport.last_response

    def close(self) -> None:
        """Closes the connection pool, unless you passed in your own ``http_client``."""
        self._transport.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def __repr__(self) -> str:
        return f"Prontuno(base_url={self.base_url!r})"


class AsyncProntuno:
    """Async client for the Prontuno API, with the same options and resources as ``Prontuno``.

    Use it with ``async with`` or call ``await client.close()`` when you're done.
    ``http_client`` must be an ``httpx.AsyncClient``.
    """

    emails: AsyncEmails
    domains: AsyncDomains
    suppressions: AsyncSuppressions
    webhooks: AsyncWebhooks
    api_keys: AsyncApiKeys
    smtp_credentials: AsyncSmtpCredentials
    usage: AsyncUsage

    def __init__(
        self,
        api_key: str | None = None,
        *,
        sending_key: str | None = None,
        management_key: str | None = None,
        base_url: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        max_response_size: int | None = None,
        app_info: str | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        config = build_config(
            api_key=api_key,
            sending_key=sending_key,
            management_key=management_key,
            base_url=base_url,
            timeout=timeout,
            max_retries=max_retries,
            max_response_size=max_response_size,
            app_info=app_info,
        )
        if http_client is not None and not isinstance(http_client, httpx.AsyncClient):
            raise ProntunoConfigError("http_client must be an httpx.AsyncClient")
        owns_client = http_client is None
        self._setup(config, http_client or httpx.AsyncClient(), owns_client=owns_client)

    def _setup(self, config: ClientConfig, client: httpx.AsyncClient, *, owns_client: bool) -> None:
        self._transport = AsyncTransport(config, client, owns_client=owns_client)
        self.emails = AsyncEmails(self._transport)
        self.domains = AsyncDomains(self._transport)
        self.suppressions = AsyncSuppressions(self._transport)
        self.webhooks = AsyncWebhooks(self._transport)
        self.api_keys = AsyncApiKeys(self._transport)
        self.smtp_credentials = AsyncSmtpCredentials(self._transport)
        self.usage = AsyncUsage(self._transport)

    def with_sending_key(self, sending_key: str) -> AsyncProntuno:
        """Returns a client that sends with another domain's sending key.

        Every other setting, including the management key, is kept. The new client shares this
        client's connection pool, so close this client (not the copy) when you're done.
        """
        copy = object.__new__(type(self))
        copy._setup(
            self._transport.config.with_sending_key(sending_key),
            self._transport.client,
            owns_client=False,
        )
        return copy

    @property
    def base_url(self) -> str:
        return self._transport.config.base_url

    @property
    def last_response(self) -> ResponseMetadata | None:
        """Request ID and rate-limit values from the most recently completed response."""
        return self._transport.last_response

    async def close(self) -> None:
        """Closes the connection pool, unless you passed in your own ``http_client``."""
        await self._transport.close()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.close()

    def __repr__(self) -> str:
        return f"AsyncProntuno(base_url={self.base_url!r})"
