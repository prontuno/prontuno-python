from __future__ import annotations

import pytest

from prontuno import _http as http_module


@pytest.fixture(autouse=True)
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Records retry delays instead of sleeping."""
    delays: list[float] = []

    async def async_sleep(seconds: float) -> None:
        delays.append(seconds)

    monkeypatch.setattr(http_module, "_sleep", delays.append)
    monkeypatch.setattr(http_module, "_async_sleep", async_sleep)
    monkeypatch.delenv("PRONTUNO_BASE_URL", raising=False)
    return delays


def pytest_configure() -> None:
    """Configures a minimal Django for the email backend tests."""
    import django
    from django.conf import settings

    if not settings.configured:
        settings.configure(DEFAULT_FROM_EMAIL="Acme <hello@mg.example.com>")
        django.setup()
