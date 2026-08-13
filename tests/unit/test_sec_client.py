"""Unit tests for SEC URL construction, HTTP policy, and payload validation."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

import httpx
import pytest

from ingestion.sec_client import (
    RetryPolicy,
    SecClient,
    SecPayloadError,
    SecRetryExhaustedError,
    format_cik,
)

USER_AGENT = "sec-fundamentals-analytics tests analytics@example.test"
VALID_TICKERS = {
    "fields": ["cik", "name", "ticker", "exchange"],
    "data": [[789019, "MICROSOFT CORP", "MSFT", "Nasdaq"]],
}
VALID_SUBMISSIONS = {
    "cik": "0000789019",
    "name": "MICROSOFT CORP",
    "tickers": ["MSFT"],
    "exchanges": ["Nasdaq"],
    "fiscalYearEnd": "0630",
    "filings": {"recent": {"accessionNumber": [], "form": []}, "files": []},
}
VALID_COMPANY_FACTS = {
    "cik": 789019,
    "entityName": "MICROSOFT CORP",
    "facts": {"us-gaap": {}},
}


class FakeTime:
    """Controllable monotonic clock and sleeper for deterministic timing tests."""

    def __init__(self) -> None:
        self.value = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.value

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.value += seconds


def _client(
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    fake_time: FakeTime | None = None,
    retry_policy: RetryPolicy | None = None,
) -> SecClient:
    fake_time = fake_time or FakeTime()
    return SecClient(
        user_agent=USER_AGENT,
        transport=httpx.MockTransport(handler),
        monotonic=fake_time.monotonic,
        sleep=fake_time.sleep,
        jitter=lambda: 0.0,
        now=lambda: datetime(2026, 8, 4, 12, 0, tzinfo=UTC),
        retry_policy=retry_policy,
    )


@pytest.mark.parametrize(
    ("value", "expected"),
    [(789019, "0000789019"), ("789019", "0000789019"), ("0000789019", "0000789019")],
)
def test_formats_cik_as_ten_digits(value: int | str, expected: str) -> None:
    assert format_cik(value) == expected


@pytest.mark.parametrize("value", [True, -1, 0, "0000000000", "CIK789019", "12345678901", ""])
def test_rejects_invalid_cik(value: object) -> None:
    with pytest.raises(ValueError, match="CIK"):
        format_cik(value)  # type: ignore[arg-type]


@pytest.mark.parametrize("user_agent", ["", "anonymous", "application contact@example.test\nnext"])
def test_requires_identifying_single_line_user_agent(user_agent: str) -> None:
    with pytest.raises(ValueError, match="identify the application"):
        SecClient(user_agent=user_agent)


def test_rejects_rate_above_sec_project_limit() -> None:
    with pytest.raises(ValueError, match="at most two"):
        SecClient(user_agent=USER_AGENT, max_requests_per_second=2.1)


def test_sends_identifying_header_and_builds_approved_urls() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("company_tickers_exchange.json"):
            return httpx.Response(200, json=VALID_TICKERS)
        if "/submissions/" in request.url.path:
            return httpx.Response(200, json=VALID_SUBMISSIONS)
        return httpx.Response(200, json=VALID_COMPANY_FACTS)

    with _client(handler) as client:
        client.get_company_tickers()
        client.get_submissions("789019")
        client.get_company_facts(789019)

    assert [str(request.url) for request in requests] == [
        "https://www.sec.gov/files/company_tickers_exchange.json",
        "https://data.sec.gov/submissions/CIK0000789019.json",
        "https://data.sec.gov/api/xbrl/companyfacts/CIK0000789019.json",
    ]
    assert all(request.headers["User-Agent"] == USER_AGENT for request in requests)
    assert all(request.headers["Accept"] == "application/json" for request in requests)


def test_limits_requests_to_two_per_second() -> None:
    fake_time = FakeTime()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=VALID_TICKERS, request=request)

    with _client(handler, fake_time=fake_time) as client:
        client.get_company_tickers()
        client.get_company_tickers()
        client.get_company_tickers()

    assert fake_time.sleeps == [0.5, 0.5]


@pytest.mark.parametrize("retry_status", [429, 500, 502, 503, 599])
def test_retries_temporary_http_status(retry_status: int) -> None:
    fake_time = FakeTime()
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(retry_status, request=request)
        return httpx.Response(200, json=VALID_TICKERS, request=request)

    with _client(handler, fake_time=fake_time) as client:
        response = client.get_company_tickers()

    assert response.status_code == 200
    assert attempts == 2
    assert fake_time.sleeps == [0.5]


def test_retries_timeout() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise httpx.ReadTimeout("temporary timeout", request=request)
        return httpx.Response(200, json=VALID_TICKERS, request=request)

    with _client(handler) as client:
        client.get_company_tickers()

    assert attempts == 2


def test_does_not_retry_permanent_http_error() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(404, request=request)

    with _client(handler) as client, pytest.raises(httpx.HTTPStatusError):
        client.get_company_tickers()

    assert attempts == 1


def test_raises_after_bounded_retry_exhaustion() -> None:
    fake_time = FakeTime()
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(503, request=request)

    policy = RetryPolicy(
        max_attempts=3,
        backoff_base_seconds=1,
        backoff_max_seconds=4,
        jitter_seconds=0,
    )
    with (
        _client(handler, fake_time=fake_time, retry_policy=policy) as client,
        pytest.raises(SecRetryExhaustedError, match="3 attempts"),
    ):
        client.get_company_tickers()

    assert attempts == 3
    assert fake_time.sleeps == [1.0, 2.0]


@pytest.mark.parametrize(
    ("method_name", "payload"),
    [
        ("get_company_tickers", {"fields": [], "data": []}),
        ("get_submissions", {"cik": "0000789019"}),
        ("get_company_facts", {"cik": 789019, "facts": {}}),
    ],
)
def test_rejects_malformed_source_payload_without_retry(
    method_name: str, payload: dict[str, object]
) -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(200, json=payload, request=request)

    with _client(handler) as client, pytest.raises(SecPayloadError):
        method = getattr(client, method_name)
        method() if method_name == "get_company_tickers" else method("789019")

    assert attempts == 1


def test_rejects_invalid_json_without_retry() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(200, content=b"not-json", request=request)

    with _client(handler) as client, pytest.raises(SecPayloadError, match="valid JSON"):
        client.get_company_tickers()

    assert attempts == 1


def test_preserves_exact_response_bytes_and_retrieval_time() -> None:
    body = b'{"fields":["cik","name","ticker","exchange"],"data":[]}'

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=body, request=request)

    with _client(handler) as client:
        response = client.get_company_tickers()

    assert response.content == body
    assert response.retrieved_at == datetime(2026, 8, 4, 12, 0, tzinfo=UTC)
