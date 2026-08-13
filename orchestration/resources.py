"""Injectable source, path, clock, and run resources for Dagster assets."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from dagster import AssetExecutionContext

from ingestion.schemas import SecSource, validate_sec_payload
from ingestion.sec_client import SecClient, SecResponse
from ingestion.snapshots import hash_content

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FIXTURE_ROOT = PROJECT_ROOT / "tests" / "fixtures" / "sec"


class SecGateway(Protocol):
    """Source access required by the ingestion assets."""

    def get_company_tickers(self) -> SecResponse: ...

    def get_submissions(self, cik: int | str) -> SecResponse: ...

    def get_company_facts(self, cik: int | str) -> SecResponse: ...


@dataclass(frozen=True)
class IngestionPaths:
    """Generated-data locations used by one materialization."""

    data_root: Path

    @property
    def parquet_root(self) -> Path:
        return self.data_root / "parquet"

    @property
    def warehouse_root(self) -> Path:
        return self.data_root / "warehouse"

    @property
    def metadata_root(self) -> Path:
        return self.data_root / "metadata"

    @property
    def active_snapshot(self) -> Path:
        return self.warehouse_root / "active.duckdb"


@dataclass(frozen=True)
class RuntimeContext:
    """Injectable execution clock and optional stable run identity."""

    now: Callable[[], datetime]
    monotonic: Callable[[], float]
    run_id: str | None = None

    def resolve_run_id(self, context: AssetExecutionContext) -> str:
        run_id = (self.run_id or context.run_id).strip()
        if not run_id:
            raise ValueError("ingestion run ID must not be empty")
        return run_id


class FixtureSecGateway:
    """Serve committed SEC-shaped fixtures through the live client contract."""

    def __init__(self, fixture_root: Path, *, now: Callable[[], datetime]) -> None:
        self._fixture_root = fixture_root
        self._now = now
        manifest = json.loads((fixture_root / "manifest.json").read_text(encoding="utf-8"))
        self._entries = {
            (entry["source"], entry["company_ticker"]): entry for entry in manifest["fixtures"]
        }

    def get_company_tickers(self) -> SecResponse:
        return self._response(SecSource.COMPANY_TICKERS_EXCHANGE, None)

    def get_submissions(self, cik: int | str) -> SecResponse:
        return self._company_response(SecSource.SUBMISSIONS, cik)

    def get_company_facts(self, cik: int | str) -> SecResponse:
        return self._company_response(SecSource.COMPANY_FACTS, cik)

    def _company_response(self, source: SecSource, cik: int | str) -> SecResponse:
        normalized_cik = str(cik).zfill(10)
        matches = [
            entry
            for (entry_source, _), entry in self._entries.items()
            if entry_source == source.value and entry["cik"] == normalized_cik
        ]
        if len(matches) != 1:
            raise ValueError(f"fixture not found for {source.value} CIK {normalized_cik}")
        return self._response(source, matches[0]["company_ticker"])

    def _response(self, source: SecSource, ticker: str | None) -> SecResponse:
        entry = self._entries[(source.value, ticker)]
        fixture_path = self._fixture_root / entry["path"]
        content = fixture_path.read_bytes()
        if hash_content(content) != entry["sha256"]:
            raise ValueError(f"fixture hash does not match manifest: {fixture_path}")
        payload = json.loads(content)
        validate_sec_payload(source, payload)
        if not isinstance(payload, dict):
            raise ValueError(f"fixture must contain a JSON object: {fixture_path}")
        retrieved_at = self._now()
        if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
            raise ValueError("fixture clock must return a timezone-aware datetime")
        return SecResponse(
            source=source,
            url=entry["original_url"],
            status_code=200,
            retrieved_at=retrieved_at,
            content=content,
            payload=payload,
        )


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _resolve_project_path(raw_path: str) -> Path:
    path = Path(raw_path)
    return path if path.is_absolute() else PROJECT_ROOT / path


def build_resource_values(
    *,
    mode: str,
    data_root: Path,
    fixture_root: Path = DEFAULT_FIXTURE_ROOT,
    user_agent: str | None = None,
    max_requests_per_second: float = 2,
    now: Callable[[], datetime] = _utc_now,
    monotonic: Callable[[], float] = time.monotonic,
    run_id: str | None = None,
) -> dict[str, Any]:
    """Build resource values for either intentional live access or safe fixtures."""

    normalized_mode = mode.strip().lower()
    if normalized_mode == "fixtures":
        gateway: SecGateway = FixtureSecGateway(fixture_root, now=now)
    elif normalized_mode == "live":
        if user_agent is None:
            raise ValueError("SEC_USER_AGENT is required in live mode")
        gateway = SecClient(
            user_agent=user_agent,
            max_requests_per_second=max_requests_per_second,
            now=now,
            monotonic=monotonic,
        )
    else:
        raise ValueError("SEC_DATA_MODE must be 'fixtures' or 'live'")

    return {
        "sec_gateway": gateway,
        "paths": IngestionPaths(data_root=data_root),
        "runtime": RuntimeContext(now=now, monotonic=monotonic, run_id=run_id),
    }


def resource_values_from_environment() -> dict[str, Any]:
    """Resolve CLI resource values with fixture mode as the safe default."""

    mode = os.getenv("SEC_DATA_MODE", "fixtures")
    data_root = _resolve_project_path(os.getenv("SEC_DATA_ROOT", "data"))
    rate = float(os.getenv("SEC_MAX_REQUESTS_PER_SECOND", "2"))
    return build_resource_values(
        mode=mode,
        data_root=data_root,
        user_agent=os.getenv("SEC_USER_AGENT"),
        max_requests_per_second=rate,
    )
