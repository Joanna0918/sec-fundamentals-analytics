"""Tests for the fixture-backed Dagster ingestion asset graph."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
from dagster import AssetKey, materialize

from ingestion.sec_client import SecPayloadError, SecResponse
from orchestration.assets import (
    ALL_ASSETS,
    INGESTION_ASSETS,
    WAREHOUSE_ASSETS,
    api_ready_snapshot,
    company_universe,
    dbt_models,
    normalized_parquet,
    sec_companyfacts_raw,
    sec_submissions_raw,
    warehouse_validation,
)
from orchestration.resources import (
    FixtureSecGateway,
    IngestionPaths,
    RuntimeContext,
)

FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "sec"


def _resources(tmp_path: Path, *, run_id: str) -> dict[str, object]:
    def now() -> datetime:
        return datetime(2026, 8, 6, 12, tzinfo=UTC)

    return {
        "sec_gateway": FixtureSecGateway(FIXTURE_ROOT, now=now),
        "paths": IngestionPaths(data_root=tmp_path / "data"),
        "runtime": RuntimeContext(now=now, monotonic=lambda: 10.0, run_id=run_id),
    }


def _metadata(result: Any, asset_name: str) -> dict[str, Any]:
    materializations = result.asset_materializations_for_node(asset_name)
    assert len(materializations) == 1
    return materializations[0].metadata


def _business_rows(parquet_root: Path, dataset: str) -> list[dict[str, object]]:
    excluded = {"ingestion_run_id", "source_snapshot"}
    rows: list[dict[str, object]] = []
    for path in sorted((parquet_root / dataset).rglob("*.parquet")):
        rows.extend(
            {key: value for key, value in row.items() if key not in excluded}
            for row in pq.read_table(path).to_pylist()
        )
    return rows


def test_asset_graph_and_retry_boundaries_match_approved_design() -> None:
    assert {asset.key for asset in INGESTION_ASSETS} == {
        AssetKey("company_universe"),
        AssetKey("sec_submissions_raw"),
        AssetKey("sec_companyfacts_raw"),
        AssetKey("normalized_parquet"),
    }
    assert company_universe.op.retry_policy is not None
    assert sec_submissions_raw.op.retry_policy is not None
    assert sec_companyfacts_raw.op.retry_policy is not None
    assert normalized_parquet.op.retry_policy is None


def test_warehouse_asset_graph_matches_atomic_publication_boundary() -> None:
    assert {asset.key for asset in WAREHOUSE_ASSETS} == {
        AssetKey("dbt_models"),
        AssetKey("warehouse_validation"),
        AssetKey("api_ready_snapshot"),
    }
    assert [*INGESTION_ASSETS, *WAREHOUSE_ASSETS] == ALL_ASSETS
    assert dbt_models.keys_by_input_name["normalized_parquet"] == AssetKey("normalized_parquet")
    assert warehouse_validation.keys_by_input_name["dbt_models"] == AssetKey("dbt_models")
    assert api_ready_snapshot.keys_by_input_name["warehouse_validation"] == AssetKey(
        "warehouse_validation"
    )


def test_ingestion_failure_records_approved_class_and_asset_context(tmp_path: Path) -> None:
    class MalformedGateway(FixtureSecGateway):
        def get_company_tickers(self) -> SecResponse:
            raise SecPayloadError("malformed association payload")

    resources = _resources(tmp_path, run_id="failed-ingestion")
    resources["sec_gateway"] = MalformedGateway(
        FIXTURE_ROOT,
        now=lambda: datetime(2026, 8, 6, 12, tzinfo=UTC),
    )

    result = materialize([company_universe], resources=resources, raise_on_error=False)

    assert not result.success
    record_path = tmp_path / "data" / "metadata" / "warehouse_runs" / "failed-ingestion.json"
    record = json.loads(record_path.read_text(encoding="utf-8"))
    assert record["failure_class"] == "malformed_source_payload"
    assert record["failed_asset_context"] == "company_universe"


def test_materializes_fixture_graph_twice_without_duplicate_business_records(
    tmp_path: Path,
) -> None:
    first = materialize(INGESTION_ASSETS, resources=_resources(tmp_path, run_id="fixture-run-1"))
    assert first.success

    parquet_root = tmp_path / "data" / "parquet"
    first_filings = _business_rows(parquet_root, "filings")
    first_facts = _business_rows(parquet_root, "facts")
    first_rejections = _business_rows(parquet_root, "rejections")
    assert first_filings
    assert first_facts
    assert first_rejections

    submissions_metadata = _metadata(first, "sec_submissions_raw")
    assert submissions_metadata["companies"].data == ["AAPL", "AMZN", "GOOGL", "META", "MSFT"]
    assert len(submissions_metadata["urls"].data) == 5
    assert len(submissions_metadata["snapshot_hashes"].data) == 5
    assert submissions_metadata["records_accepted"].value == 5
    assert submissions_metadata["records_rejected"].value == 0
    assert submissions_metadata["unchanged_count"].value == 0
    assert submissions_metadata["elapsed_seconds"].value == 0.0

    normalized_metadata = _metadata(first, "normalized_parquet")
    assert normalized_metadata["records_accepted"].value == len(first_filings) + len(first_facts)
    assert normalized_metadata["records_rejected"].value == len(first_rejections)
    assert normalized_metadata["output_paths"].data

    second = materialize(
        INGESTION_ASSETS,
        resources=_resources(tmp_path, run_id="fixture-run-2"),
    )
    assert second.success
    assert _metadata(second, "sec_submissions_raw")["unchanged_count"].value == 5
    assert _metadata(second, "sec_companyfacts_raw")["unchanged_count"].value == 5

    assert _business_rows(parquet_root, "filings") == first_filings
    assert _business_rows(parquet_root, "facts") == first_facts
    assert _business_rows(parquet_root, "rejections") == first_rejections
    assert len(list((parquet_root / "facts").rglob("*.parquet"))) == 5
