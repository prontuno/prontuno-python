from __future__ import annotations

import time
from datetime import UTC, datetime
from email.utils import format_datetime
from typing import Any

import httpx
import pytest

from prontuno import (
    ProntunoApiError,
    ProntunoConfigError,
    ProntunoConnectionError,
    ProntunoTimeoutError,
)
from prontuno import _base as base_module
from tests.helpers import api_error, json_response, make_client, sequence

EMAIL: Any = {"from": "a@example.com", "to": "b@example.com", "subject": "Hi", "text": "Hi"}


def failing(error: Exception, then: httpx.Response | None = None, times: int = 1) -> Any:
    def responder(attempt: int, request: httpx.Request) -> httpx.Response:
        if attempt <= times or then is None:
            raise error
        return then

    return responder


class TestRetryableRequests:
    def test_retries_get_requests_after_a_server_error(self, sleeps: list[float]) -> None:
        recorder, client = make_client(
            sequence(
                api_error(500, "internal_server_error", headers={"Retry-After": "0"}),
                json_response({"id": "email_1"}),
            )
        )

        assert client.emails.retrieve("email_1") == {"id": "email_1"}
        assert len(recorder.calls) == 2
        assert sleeps == [0.0]

    @pytest.mark.parametrize("status", [408, 429, 500, 502, 503, 504])
    def test_retries_transient_statuses(self, status: int) -> None:
        recorder, client = make_client(
            sequence(api_error(status, "transient"), json_response({"id": "x"}))
        )
        client.domains.retrieve("dom_1")
        assert len(recorder.calls) == 2

    @pytest.mark.parametrize("status", [400, 401, 403, 404, 409, 422])
    def test_does_not_retry_client_errors(self, status: int) -> None:
        recorder, client = make_client(sequence(api_error(status, "nope")))
        with pytest.raises(ProntunoApiError):
            client.domains.retrieve("dom_1")
        assert len(recorder.calls) == 1

    def test_gives_up_after_max_retries(self, sleeps: list[float]) -> None:
        recorder, client = make_client(lambda *_: api_error(503, "down"), max_retries=3)
        with pytest.raises(ProntunoApiError) as excinfo:
            client.emails.list()
        assert excinfo.value.status == 503
        assert len(recorder.calls) == 4
        assert len(sleeps) == 3

    def test_per_request_max_retries_overrides_the_client(self) -> None:
        recorder, client = make_client(lambda *_: api_error(503, "down"), max_retries=3)
        with pytest.raises(ProntunoApiError):
            client.emails.list(max_retries=0)
        assert len(recorder.calls) == 1

    def test_retries_network_errors_with_exponential_backoff(self, sleeps: list[float]) -> None:
        recorder, client = make_client(
            failing(httpx.ConnectError("refused"), json_response({"id": "email_1"}), times=2)
        )

        assert client.emails.retrieve("email_1") == {"id": "email_1"}
        assert len(recorder.calls) == 3
        assert 0.375 <= sleeps[0] <= 0.625
        assert 0.75 <= sleeps[1] <= 1.25

    def test_backoff_is_capped_at_five_seconds(self) -> None:
        for _ in range(20):
            assert 3.75 <= base_module.retry_delay(10) <= 6.25

    def test_retries_timed_out_reads(self) -> None:
        recorder, client = make_client(
            failing(httpx.ReadTimeout("slow"), json_response({"id": "email_1"}))
        )
        assert client.emails.retrieve("email_1") == {"id": "email_1"}
        assert len(recorder.calls) == 2

    def test_retries_idempotent_sends(self) -> None:
        recorder, client = make_client(
            sequence(api_error(500, "internal"), json_response({"emails": []}, 202))
        )
        client.emails.send(EMAIL, idempotency_key="key-1")
        assert len(recorder.calls) == 2
        assert {call.headers["idempotency-key"] for call in recorder.calls} == {"key-1"}

    def test_retries_sends_while_the_same_idempotency_key_is_in_progress(self) -> None:
        recorder, client = make_client(
            sequence(
                api_error(
                    409,
                    "idempotency_request_in_progress",
                    retryable=True,
                    headers={"Retry-After": "0"},
                ),
                json_response({"emails": []}, 202),
            ),
            max_retries=1,
        )
        client.emails.send(EMAIL, idempotency_key="key-1")
        assert len(recorder.calls) == 2

    def test_does_not_retry_other_conflicts(self) -> None:
        recorder, client = make_client(sequence(api_error(409, "idempotency_key_reused")))
        with pytest.raises(ProntunoApiError):
            client.emails.send(EMAIL, idempotency_key="key-1")
        assert len(recorder.calls) == 1


class TestNonRetryableRequests:
    def test_does_not_retry_sends_without_an_idempotency_key(self) -> None:
        recorder, client = make_client(lambda *_: api_error(500, "internal"))
        with pytest.raises(ProntunoApiError):
            client.emails.send(EMAIL)
        assert len(recorder.calls) == 1

    def test_does_not_retry_timed_out_sends_without_an_idempotency_key(self) -> None:
        recorder, client = make_client(failing(httpx.ReadTimeout("slow"), times=99), timeout=0.02)
        with pytest.raises(ProntunoTimeoutError) as excinfo:
            client.emails.send(EMAIL)
        assert excinfo.value.timeout == 0.02
        assert str(excinfo.value) == "Prontuno API request timed out after 0.02s"
        assert isinstance(excinfo.value.__cause__, httpx.ReadTimeout)
        assert len(recorder.calls) == 1

    @pytest.mark.parametrize(
        "call",
        [
            lambda c: c.domains.create({"domain": "example.com"}),
            lambda c: c.api_keys.create({"name": "Admin", "type": "management"}),
            lambda c: c.smtp_credentials.create({"name": "x", "domain_id": "dom_1"}),
            lambda c: c.smtp_credentials.reset_password("smtp_1"),
            lambda c: c.webhooks.rotate_secret("whk_1"),
            lambda c: c.webhooks.update("whk_1", {"name": "x"}),
            lambda c: c.suppressions.create({"email": "x@example.com"}),
        ],
    )
    def test_does_not_retry_creates_updates_or_secret_rotations(self, call: Any) -> None:
        recorder, client = make_client(lambda *_: api_error(503, "internal", retryable=True))
        with pytest.raises(ProntunoApiError):
            call(client)
        assert len(recorder.calls) == 1

    def test_rejects_idempotency_keys_on_requests_that_do_not_support_them(self) -> None:
        recorder, client = make_client(lambda *_: json_response({}))
        with pytest.raises(ProntunoConfigError, match=r"only supported by emails\.send"):
            client.domains.create(
                {"domain": "example.com"},
                idempotency_key="key-1",  # type: ignore[call-arg]
            )
        assert recorder.calls == []

    def test_wraps_network_errors_for_requests_that_are_not_retried(self) -> None:
        cause = httpx.ConnectError("fetch failed")
        recorder, client = make_client(failing(cause, times=99))

        with pytest.raises(ProntunoConnectionError) as excinfo:
            client.domains.create({"domain": "example.com"})

        assert type(excinfo.value) is ProntunoConnectionError
        assert str(excinfo.value) == "Could not connect to the Prontuno API"
        assert excinfo.value.__cause__ is cause
        assert len(recorder.calls) == 1

    def test_wraps_os_errors(self) -> None:
        _, client = make_client(failing(ConnectionResetError("reset"), times=99), max_retries=0)
        with pytest.raises(ProntunoConnectionError):
            client.emails.retrieve("email_1")

    def test_rethrows_connection_errors_raised_by_a_transport(self) -> None:
        original = ProntunoConnectionError("custom failure")
        _, client = make_client(failing(original, times=99), max_retries=0)
        with pytest.raises(ProntunoConnectionError) as excinfo:
            client.emails.retrieve("email_1")
        assert excinfo.value is original

    def test_lets_programming_errors_propagate(self) -> None:
        _, client = make_client(failing(RuntimeError("bug"), times=99))
        with pytest.raises(RuntimeError, match="bug"):
            client.emails.retrieve("email_1")


class TestRetryAfter:
    def test_honours_retry_after_seconds(self, sleeps: list[float]) -> None:
        _, client = make_client(
            sequence(
                api_error(429, "rate_limited", headers={"Retry-After": "0.05"}),
                api_error(429, "rate_limited", headers={"Retry-After": "7"}),
                json_response({"id": "email_1"}),
            )
        )
        client.emails.retrieve("email_1")
        assert sleeps == [0.05, 7.0]

    def test_caps_retry_after_at_sixty_seconds(self, sleeps: list[float]) -> None:
        _, client = make_client(
            sequence(
                api_error(503, "down", headers={"Retry-After": "3600"}),
                json_response({"id": "email_1"}),
            )
        )
        client.emails.retrieve("email_1")
        assert sleeps == [60.0]

    def test_honours_http_date_retry_after(self, sleeps: list[float]) -> None:
        past = format_datetime(datetime.fromtimestamp(time.time() - 1, UTC), usegmt=True)
        future = format_datetime(datetime.fromtimestamp(time.time() + 30, UTC), usegmt=True)
        far = format_datetime(datetime.fromtimestamp(time.time() + 3600, UTC), usegmt=True)
        _, client = make_client(
            sequence(
                api_error(429, "rate_limited", headers={"Retry-After": past}),
                api_error(429, "rate_limited", headers={"Retry-After": future}),
                api_error(429, "rate_limited", headers={"Retry-After": far}),
                json_response({"id": "email_1"}),
            ),
            max_retries=3,
        )
        client.emails.retrieve("email_1")
        assert sleeps[0] == 0.0
        assert 25 < sleeps[1] <= 30
        assert sleeps[2] == 60.0

    @pytest.mark.parametrize("value", ["soon", "-5", "nan", "Mon, 99 Foo 2026 00:00:00"])
    def test_falls_back_to_backoff_for_unusable_retry_after(
        self, value: str, sleeps: list[float]
    ) -> None:
        _, client = make_client(
            sequence(
                api_error(503, "down", headers={"Retry-After": value}),
                json_response({"id": "email_1"}),
            )
        )
        client.emails.retrieve("email_1")
        assert 0.375 <= sleeps[0] <= 0.625

    def test_ignores_retry_after_dates_without_a_timezone(self) -> None:
        delay = base_module.retry_delay(0, httpx.Headers({"Retry-After": "Mon, 1 Jan 2026 00:00"}))
        assert 0.375 <= delay <= 0.625


class TestDeletesAfterAnUncertainAttempt:
    def test_treat_a_404_after_a_server_error_as_success(self) -> None:
        recorder, client = make_client(
            sequence(api_error(503, "unavailable"), api_error(404, "not_found")), max_retries=1
        )
        assert client.webhooks.delete("whk_1") is None
        assert len(recorder.calls) == 2

    def test_treat_a_404_after_a_timeout_status_as_success(self) -> None:
        _, client = make_client(
            sequence(api_error(408, "timeout"), api_error(404, "not_found")), max_retries=1
        )
        assert client.suppressions.delete("sup_1") is None

    def test_treat_already_revoked_after_a_network_error_as_success(self) -> None:
        recorder, client = make_client(
            failing(httpx.RemoteProtocolError("socket hang up"), api_error(409, "already_revoked")),
            max_retries=1,
        )
        assert client.api_keys.revoke("key_1") is None
        assert len(recorder.calls) == 2

    def test_treat_a_404_after_a_read_timeout_as_success(self) -> None:
        _, client = make_client(
            failing(httpx.ReadTimeout("slow"), api_error(404, "not_found")), max_retries=1
        )
        assert client.smtp_credentials.revoke("smtp_1") is None

    def test_still_reject_a_404_on_the_first_attempt(self) -> None:
        _, client = make_client(sequence(api_error(404, "not_found")), max_retries=1)
        with pytest.raises(ProntunoApiError):
            client.webhooks.delete("whk_1")

    def test_still_reject_a_404_after_a_rate_limit(self) -> None:
        recorder, client = make_client(
            sequence(api_error(429, "rate_limited"), api_error(404, "not_found")), max_retries=1
        )
        with pytest.raises(ProntunoApiError):
            client.suppressions.delete("sup_1")
        assert len(recorder.calls) == 2

    def test_still_reject_other_conflicts_after_a_server_error(self) -> None:
        _, client = make_client(
            sequence(api_error(500, "internal_error"), api_error(409, "conflict")), max_retries=1
        )
        with pytest.raises(ProntunoApiError):
            client.smtp_credentials.revoke("smtp_1")

    def test_only_applies_to_deletes(self) -> None:
        _, client = make_client(
            sequence(api_error(503, "down"), api_error(404, "not_found")), max_retries=1
        )
        with pytest.raises(ProntunoApiError):
            client.webhooks.retrieve("whk_1")

    def test_remembers_uncertainty_across_later_rate_limits(self) -> None:
        _, client = make_client(
            sequence(
                api_error(503, "down"), api_error(429, "rate_limited"), api_error(404, "not_found")
            ),
            max_retries=2,
        )
        assert client.webhooks.delete("whk_1") is None
