from __future__ import annotations

from importlib import resources

import prontuno
from prontuno import types


def test_exports_the_public_api() -> None:
    assert sorted(prontuno.__all__) == sorted(
        [
            "AsyncProntuno",
            "Prontuno",
            "ProntunoApiError",
            "ProntunoConfigError",
            "ProntunoConnectionError",
            "ProntunoError",
            "ProntunoTimeoutError",
            "RateLimit",
            "ResponseMetadata",
            "WebhookPayloadError",
            "WebhookSignatureVerificationError",
            "__version__",
            "construct_webhook_event",
            "verify_webhook_signature",
        ]
    )
    for name in prontuno.__all__:
        assert hasattr(prontuno, name)


def test_error_hierarchy() -> None:
    assert issubclass(prontuno.ProntunoTimeoutError, prontuno.ProntunoConnectionError)
    for error in (
        prontuno.ProntunoApiError,
        prontuno.ProntunoConfigError,
        prontuno.ProntunoConnectionError,
        prontuno.WebhookPayloadError,
        prontuno.WebhookSignatureVerificationError,
    ):
        assert issubclass(error, prontuno.ProntunoError)


def test_version_matches_the_user_agent() -> None:
    assert prontuno.__version__ == "0.2.0"


def test_ships_type_information() -> None:
    assert resources.files("prontuno").joinpath("py.typed").is_file()
    for name in types.__all__:
        assert hasattr(types, name), name


def test_has_no_inbound_surface() -> None:
    names = " ".join([*prontuno.__all__, *types.__all__, *dir(prontuno.Prontuno)]).lower()
    assert "inbound" not in names
