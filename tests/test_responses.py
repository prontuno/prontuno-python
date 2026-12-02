from __future__ import annotations

from collections.abc import Iterator

import httpx
import pytest

from prontuno import (
    ProntunoApiError,
    ProntunoConnectionError,
    ProntunoError,
    ProntunoTimeoutError,
    RateLimit,
)
from prontuno import _http as http_module
from tests.helpers import api_error, json_response, make_client, sequence


class TestSuccessfulResponses:
    def test_returns_none_for_204(self) -> None:
        _, client = make_client(sequence(None))
        assert client.webhooks.delete("whk_1") is None

    @pytest.mark.parametrize(
        "response",
        [
            lambda: httpx.Response(200),
            lambda: httpx.Response(200, content=b""),
            lambda: httpx.Response(200, content=b"not json"),
            lambda: httpx.Response(201, content=b"{"),
        ],
    )
    def test_rejects_empty_and_invalid_successful_responses(self, response: object) -> None:
        recorder, client = make_client(lambda *_: response())  # type: ignore[operator]
        with pytest.raises(ProntunoConnectionError, match=r"empty response|invalid JSON"):
            client.emails.retrieve("email_1")
        assert len(recorder.calls) == 3, "unusable responses are retried like network errors"

    def test_tolerates_invalid_utf8(self) -> None:
        _, client = make_client(sequence(httpx.Response(200, content=b'{"id":"\xff"}')))
        assert client.emails.retrieve("email_1") == {"id": "�"}

    def test_records_last_response_metadata(self) -> None:
        _, client = make_client(
            sequence(
                json_response(
                    {"id": "email_1"},
                    headers={"RateLimit-Limit": "lots", "RateLimit-Remaining": "5.9"},
                )
            )
        )
        assert client.last_response is None
        client.emails.retrieve("email_1")
        assert client.last_response is not None
        assert client.last_response.request_id is None
        assert client.last_response.rate_limit == RateLimit(limit=None, remaining=5, reset=None)

    def test_records_metadata_for_error_responses(self) -> None:
        _, client = make_client(
            sequence(api_error(404, "not_found", headers={"x-request-id": "req_404"}))
        )
        with pytest.raises(ProntunoApiError):
            client.emails.retrieve("email_1")
        assert client.last_response is not None
        assert client.last_response.request_id == "req_404"


class TestErrorResponses:
    def test_exposes_structured_api_errors(self) -> None:
        _, client = make_client(
            sequence(
                json_response(
                    {
                        "error": {
                            "code": "validation_failed",
                            "message": "Request validation failed",
                            "suggested_action": "fix_input",
                        },
                        "errors": [
                            {
                                "code": "missing_subject",
                                "message": "subject is required",
                                "field": "subject",
                            }
                        ],
                    },
                    400,
                    {
                        "x-request-id": "req_error",
                        "Retry-After": "12",
                        "RateLimit-Limit": "100",
                        "RateLimit-Remaining": "0",
                        "RateLimit-Reset": "30",
                    },
                )
            ),
            max_retries=0,
        )

        with pytest.raises(ProntunoApiError) as excinfo:
            client.emails.send(
                {"from": "a@example.com", "to": "b@example.com", "subject": "", "text": "Hi"}
            )

        error = excinfo.value
        assert isinstance(error, ProntunoError)
        assert error.status == 400
        assert error.code == "validation_failed"
        assert error.message == "Request validation failed"
        assert str(error) == "Request validation failed"
        assert error.request_id == "req_error"
        assert error.retryable is False
        assert error.suggested_action == "fix_input"
        assert error.details is not None
        assert error.details[0]["code"] == "missing_subject"
        assert error.body["error"]["code"] == "validation_failed"
        assert error.headers["x-request-id"] == "req_error"
        assert error.retry_after == 12
        assert error.rate_limit == RateLimit(limit=100, remaining=0, reset=30)
        assert "status=400" in repr(error)
        assert "req_error" in repr(error)

    @pytest.mark.parametrize(
        ("response", "code", "message", "retryable"),
        [
            (
                lambda: httpx.Response(404, content=b""),
                "api_error",
                "Prontuno API request failed with status 404",
                False,
            ),
            (
                lambda: httpx.Response(502, content=b"Bad gateway"),
                "invalid_response",
                "Bad gateway",
                False,
            ),
            (
                lambda: json_response(["unexpected"], 503),
                "api_error",
                "Prontuno API request failed with status 503",
                True,
            ),
            (
                lambda: json_response({"error": "oops"}, 400),
                "api_error",
                "Prontuno API request failed with status 400",
                False,
            ),
            (
                lambda: json_response({"error": {"retryable": "yes"}}, 500),
                "api_error",
                "Prontuno API request failed with status 500",
                True,
            ),
            (
                lambda: json_response(
                    {"error": {"code": "x", "message": "y", "retryable": True}}, 400
                ),
                "x",
                "y",
                True,
            ),
        ],
    )
    def test_normalizes_unusual_error_bodies(
        self, response: object, code: str, message: str, retryable: bool
    ) -> None:
        _, client = make_client(lambda *_: response(), max_retries=0)  # type: ignore[operator]
        with pytest.raises(ProntunoApiError) as excinfo:
            client.emails.retrieve("email_1")
        assert excinfo.value.code == code
        assert excinfo.value.message == message
        assert excinfo.value.retryable is retryable
        assert excinfo.value.details is None
        assert excinfo.value.suggested_action is None
        assert excinfo.value.retry_after is None


class TestResponseSize:
    def test_rejects_oversized_streamed_responses_without_retrying(self) -> None:
        recorder, client = make_client(
            lambda *_: httpx.Response(200, content=iter([b'{"data":"', b"x" * 64, b'"}'])),
            max_response_size=32,
        )
        with pytest.raises(ProntunoConnectionError, match="exceeded the maximum size of 32 bytes"):
            client.emails.retrieve("email_1")
        assert len(recorder.calls) == 1

    def test_rejects_bodies_larger_than_their_declared_length(self) -> None:
        recorder, client = make_client(
            lambda *_: httpx.Response(200, content=b"x" * 64, headers={"Content-Length": "1"}),
            max_response_size=32,
        )
        with pytest.raises(ProntunoConnectionError, match="exceeded the maximum size"):
            client.emails.retrieve("email_1")
        assert len(recorder.calls) == 1

    def test_rejects_declared_large_responses_before_reading(self) -> None:
        def body() -> Iterator[bytes]:
            raise AssertionError("body should not be read")
            yield b""  # pragma: no cover

        _, client = make_client(
            lambda *_: httpx.Response(200, content=body(), headers={"Content-Length": "1024"}),
            max_response_size=32,
        )
        with pytest.raises(ProntunoConnectionError, match="exceeded the maximum size"):
            client.emails.retrieve("email_1")

    def test_applies_to_error_responses_and_per_request_limits(self) -> None:
        _, client = make_client(lambda *_: api_error(500, "x" * 100))
        with pytest.raises(ProntunoConnectionError, match="maximum size of 10 bytes"):
            client.emails.retrieve("email_1", max_response_size=10)

    def test_ignores_invalid_content_length(self) -> None:
        _, client = make_client(
            lambda *_: httpx.Response(
                200, content=b'{"id":"email_1"}', headers={"Content-Length": "abc"}
            )
        )
        assert client.emails.retrieve("email_1") == {"id": "email_1"}

    def test_skips_empty_chunks(self) -> None:
        _, client = make_client(
            lambda *_: httpx.Response(200, content=iter([b"", b'{"id":"email_1"}', b""]))
        )
        assert client.emails.retrieve("email_1") == {"id": "email_1"}


class TestTimeouts:
    def test_passes_the_timeout_to_httpx(self) -> None:
        recorder, client = make_client(lambda *_: json_response({}), timeout=7)
        client.emails.retrieve("email_1")
        client.emails.retrieve("email_1", timeout=2.5)
        assert recorder.calls[0].extensions["timeout"]["read"] == 7.0
        assert recorder.calls[1].extensions["timeout"]["connect"] == 2.5

    def test_applies_the_timeout_to_reading_the_body(self, monkeypatch: pytest.MonkeyPatch) -> None:
        clock = iter([0.0, 0.5, 3.0, 10.0, 10.0, 10.5])
        monkeypatch.setattr(http_module, "_monotonic", lambda: next(clock))
        recorder, client = make_client(
            lambda *_: httpx.Response(200, content=iter([b'{"id":', b'"email_1"}'])),
            timeout=2,
            max_retries=1,
        )

        assert client.emails.retrieve("email_1") == {"id": "email_1"}
        assert len(recorder.calls) == 2, "the slow first attempt timed out and was retried"

    def test_raises_timeout_errors_from_slow_bodies(self, monkeypatch: pytest.MonkeyPatch) -> None:
        clock = iter([0.0, 5.0])
        monkeypatch.setattr(http_module, "_monotonic", lambda: next(clock))
        _, client = make_client(
            lambda *_: httpx.Response(200, content=iter([b"{}"])), timeout=1, max_retries=0
        )
        with pytest.raises(ProntunoTimeoutError, match="after 1s"):
            client.emails.retrieve("email_1")

    @pytest.mark.parametrize(
        "error", [httpx.ConnectTimeout("c"), httpx.WriteTimeout("w"), httpx.PoolTimeout("p")]
    )
    def test_maps_every_httpx_timeout(self, error: Exception) -> None:
        def raise_error(*_: object) -> httpx.Response:
            raise error

        _, client = make_client(raise_error, max_retries=0)
        with pytest.raises(ProntunoTimeoutError):
            client.emails.retrieve("email_1")

    def test_maps_errors_raised_while_streaming(self) -> None:
        def body() -> Iterator[bytes]:
            yield b'{"id":'
            raise httpx.ReadError("connection reset")

        recorder, client = make_client(lambda *_: httpx.Response(200, content=body()))
        with pytest.raises(ProntunoConnectionError) as excinfo:
            client.emails.retrieve("email_1")
        assert isinstance(excinfo.value.__cause__, httpx.ReadError)
        assert len(recorder.calls) == 3
