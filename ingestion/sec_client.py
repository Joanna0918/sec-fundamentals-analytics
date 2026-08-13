"""Resilient, source-aware HTTP client for the approved SEC JSON endpoints."""

from __future__ import annotations

import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
from pydantic import ValidationError

from ingestion.schemas import SecSource, validate_sec_payload

COMPANY_TICKERS_EXCHANGE_URL = "https://www.sec.gov/files/company_tickers_exchange.json"
SUBMISSIONS_URL_TEMPLATE = "https://data.sec.gov/submissions/CIK{cik}.json"
COMPANY_FACTS_URL_TEMPLATE = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"


class SecClientError(RuntimeError):
    """Base error for SEC client policy or payload failures."""


class SecPayloadError(SecClientError):
    """An SEC response was successful but not an accepted JSON payload."""


class SecRetryExhaustedError(SecClientError):
    """A transient SEC or network failure exceeded the bounded retry policy."""


@dataclass(frozen=True)
class RetryPolicy:
    """Bounded exponential-backoff settings for transient failures."""

    max_attempts: int = 4
    backoff_base_seconds: float = 0.5
    backoff_max_seconds: float = 8.0
    jitter_seconds: float = 0.25

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least one")
        if self.backoff_base_seconds < 0:
            raise ValueError("backoff_base_seconds must not be negative")
        if self.backoff_max_seconds < self.backoff_base_seconds:
            raise ValueError("backoff_max_seconds must be at least backoff_base_seconds")
        if self.jitter_seconds < 0:
            raise ValueError("jitter_seconds must not be negative")


@dataclass(frozen=True)
class SecResponse:
    """Accepted SEC response with exact bytes and retrieval evidence."""

    source: SecSource
    url: str
    status_code: int
    retrieved_at: datetime
    content: bytes
    payload: dict[str, Any]


class RequestRateLimiter:
    """Thread-safe minimum-interval limiter shared by one SEC client."""

    def __init__(
        self,
        requests_per_second: float,
        *,
        monotonic: Callable[[], float],
        sleep: Callable[[float], None],
    ) -> None:
        if not 0 < requests_per_second <= 2:
            raise ValueError(
                "SEC request rate must be greater than zero and at most two per second"
            )
        self._minimum_interval = 1 / requests_per_second
        self._monotonic = monotonic
        self._sleep = sleep
        self._last_request_at: float | None = None
        self._lock = threading.Lock()

    def wait(self) -> None:
        """Wait until the next request stays within the configured rate."""

        with self._lock:
            now = self._monotonic()
            if self._last_request_at is not None:
                delay = self._minimum_interval - (now - self._last_request_at)
                if delay > 0:
                    self._sleep(delay)
                    now = self._monotonic()
            self._last_request_at = now


def format_cik(cik: int | str) -> str:
    """Return an SEC CIK as exactly ten digits."""

    if isinstance(cik, bool):
        raise ValueError("CIK must be a positive integer or digit string")
    raw_cik = str(cik)
    if not raw_cik.isdigit() or not raw_cik:
        raise ValueError("CIK must contain digits only")
    if len(raw_cik) > 10:
        raise ValueError("CIK must contain at most ten digits")
    if int(raw_cik) == 0:
        raise ValueError("CIK must be greater than zero")
    return raw_cik.zfill(10)


def is_retryable_status(status_code: int) -> bool:
    """Return whether an HTTP response represents a temporary SEC failure."""

    return status_code == 429 or 500 <= status_code < 600


class SecClient:
    """Synchronous SEC client with identification, pacing, retries, and validation."""

    def __init__(
        self,
        *,
        user_agent: str,
        max_requests_per_second: float = 2,
        retry_policy: RetryPolicy | None = None,
        timeout: httpx.Timeout | None = None,
        transport: httpx.BaseTransport | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        jitter: Callable[[], float] = random.random,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        normalized_user_agent = user_agent.strip()
        if (
            len(normalized_user_agent) < 10
            or "@" not in normalized_user_agent
            or " " not in normalized_user_agent
            or "\n" in normalized_user_agent
            or "\r" in normalized_user_agent
        ):
            raise ValueError("user_agent must identify the application and include a contact email")

        self._retry_policy = retry_policy or RetryPolicy()
        self._sleep = sleep
        self._jitter = jitter
        self._now = now or (lambda: datetime.now(UTC))
        self._rate_limiter = RequestRateLimiter(
            max_requests_per_second,
            monotonic=monotonic,
            sleep=sleep,
        )
        self._client = httpx.Client(
            headers={
                "User-Agent": normalized_user_agent,
                "Accept": "application/json",
            },
            timeout=timeout or httpx.Timeout(connect=5.0, read=30.0, write=5.0, pool=5.0),
            transport=transport,
            follow_redirects=False,
        )

    def __enter__(self) -> SecClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying HTTP connection pool."""

        self._client.close()

    def get_company_tickers(self) -> SecResponse:
        """Fetch the SEC company/ticker/exchange association resource."""

        return self._get(SecSource.COMPANY_TICKERS_EXCHANGE, COMPANY_TICKERS_EXCHANGE_URL)

    def get_submissions(self, cik: int | str) -> SecResponse:
        """Fetch the filing-history resource for one SEC CIK."""

        url = SUBMISSIONS_URL_TEMPLATE.format(cik=format_cik(cik))
        return self._get(SecSource.SUBMISSIONS, url)

    def get_company_facts(self, cik: int | str) -> SecResponse:
        """Fetch the reported XBRL company facts resource for one SEC CIK."""

        url = COMPANY_FACTS_URL_TEMPLATE.format(cik=format_cik(cik))
        return self._get(SecSource.COMPANY_FACTS, url)

    def _get(self, source: SecSource, url: str) -> SecResponse:
        policy = self._retry_policy
        for attempt in range(1, policy.max_attempts + 1):
            self._rate_limiter.wait()
            try:
                response = self._client.get(url)
            except httpx.TimeoutException as error:
                if attempt == policy.max_attempts:
                    raise SecRetryExhaustedError(
                        f"SEC request failed after {attempt} attempts: {url}"
                    ) from error
                self._sleep_before_retry(attempt)
                continue

            if is_retryable_status(response.status_code):
                if attempt == policy.max_attempts:
                    raise SecRetryExhaustedError(
                        "SEC request failed after "
                        f"{attempt} attempts with status {response.status_code}: {url}"
                    )
                self._sleep_before_retry(attempt)
                continue

            response.raise_for_status()
            payload = self._parse_and_validate(source, response)
            return SecResponse(
                source=source,
                url=str(response.request.url),
                status_code=response.status_code,
                retrieved_at=self._now(),
                content=response.content,
                payload=payload,
            )

        raise AssertionError("bounded retry loop exited unexpectedly")

    def _sleep_before_retry(self, failed_attempt: int) -> None:
        policy = self._retry_policy
        exponential_delay = min(
            policy.backoff_base_seconds * (2 ** (failed_attempt - 1)),
            policy.backoff_max_seconds,
        )
        self._sleep(exponential_delay + self._jitter() * policy.jitter_seconds)

    @staticmethod
    def _parse_and_validate(source: SecSource, response: httpx.Response) -> dict[str, Any]:
        try:
            payload = response.json()
        except ValueError as error:
            raise SecPayloadError(
                f"SEC response is not valid JSON: {response.request.url}"
            ) from error

        try:
            validate_sec_payload(source, payload)
        except ValidationError as error:
            raise SecPayloadError(
                f"SEC {source.value} response failed schema validation: {response.request.url}"
            ) from error
        if not isinstance(payload, dict):
            raise SecPayloadError(f"SEC response must be a JSON object: {response.request.url}")
        return payload
