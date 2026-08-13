"""In-process fixture pipeline harness and deterministic business fingerprints."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
from collections.abc import Mapping, Sequence
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import cast
from unittest.mock import patch

import duckdb
from dagster import DagsterInstance, materialize
from fastapi.testclient import TestClient

from api.app import create_app
from orchestration.assets import ALL_ASSETS
from orchestration.publication import business_checksum, file_sha256
from orchestration.resources import DEFAULT_FIXTURE_ROOT, FixtureSecGateway, build_resource_values

FIXED_NOW = datetime(2026, 8, 6, 12, 0, tzinfo=UTC)
EXPECTED_ASSETS = frozenset(asset.key.to_user_string() for asset in ALL_ASSETS)


def _fixed_now() -> datetime:
    return FIXED_NOW


def _fixed_monotonic() -> float:
    return 100.0


def _deny_network(*args: object, **kwargs: object) -> None:
    del args, kwargs
    raise AssertionError("fixture pipeline attempted live network access")


def _scalar(value: object) -> object:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.hex()
    return value


def _rows(
    connection: duckdb.DuckDBPyConnection,
    sql: str,
    parameters: Sequence[object] = (),
) -> list[dict[str, object]]:
    cursor = connection.execute(sql, list(parameters))
    columns = [str(column[0]) for column in cursor.description]
    return [
        {column: _scalar(value) for column, value in zip(columns, row, strict=True)}
        for row in cursor.fetchall()
    ]


def _one(
    connection: duckdb.DuckDBPyConnection,
    sql: str,
    parameters: Sequence[object] = (),
) -> dict[str, object]:
    rows = _rows(connection, sql, parameters)
    if len(rows) != 1:
        raise AssertionError(f"expected one row, found {len(rows)}")
    return rows[0]


def _logical_hash(columns: Sequence[str], rows: Sequence[Mapping[str, object]]) -> str:
    payload = {"columns": list(columns), "rows": list(rows)}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def _parquet_fingerprint(parquet_root: Path, relation: str) -> dict[str, object]:
    files = sorted((parquet_root / relation).rglob("*.parquet"))
    pattern = (parquet_root / relation / "**" / "*.parquet").as_posix()
    connection = duckdb.connect()
    try:
        connection.execute("set TimeZone = 'UTC'")
        cursor = connection.execute("select * from read_parquet(?) limit 0", [pattern])
        columns = [
            str(column[0])
            for column in cursor.description
            if str(column[0]) not in {"ingestion_run_id", "source_snapshot"}
        ]
        projection = ", ".join(f'"{column}"' for column in columns)
        rows = _rows(
            connection,
            f"select {projection} from read_parquet(?) order by all",
            [pattern],
        )
    finally:
        connection.close()
    return {
        "file_count": len(files),
        "row_count": len(rows),
        "logical_hash": _logical_hash(columns, rows),
    }


def _metadata_value(value: object) -> object:
    for attribute in ("value", "data", "path"):
        if hasattr(value, attribute):
            return getattr(value, attribute)
    return str(value)


@dataclass(frozen=True)
class PipelineRun:
    success: bool
    materialized_assets: frozenset[str]
    metadata: Mapping[str, Mapping[str, object]]
    active_snapshot: Path
    failure_record: Mapping[str, object] | None


@dataclass(frozen=True)
class PipelineFingerprint:
    business: Mapping[str, object]
    business_checksum: str
    raw_snapshot_count: int
    observation_metadata_count: int
    active_file_hash: str
    publication_row: Mapping[str, object]
    api_golden: Mapping[str, object]


@dataclass(frozen=True)
class PublishedState:
    active_file_hash: str
    business_checksum: str
    publication_row: Mapping[str, object]
    api_golden: Mapping[str, object]


class PipelineHarness:
    """Materialize the production asset graph without touching repository data."""

    def __init__(self, root: Path, *, fixture_root: Path = DEFAULT_FIXTURE_ROOT) -> None:
        self.root = root
        self.data_root = root / "data"
        self.fixture_root = fixture_root

    @property
    def active_snapshot(self) -> Path:
        return self.data_root / "warehouse" / "active.duckdb"

    def clone_to(self, root: Path) -> PipelineHarness:
        clone = PipelineHarness(root, fixture_root=self.fixture_root)
        shutil.copytree(self.data_root, clone.data_root)
        return clone

    def fixture_gateway(self) -> FixtureSecGateway:
        return FixtureSecGateway(self.fixture_root, now=_fixed_now)

    def materialize(self, run_id: str, *, gateway: object | None = None) -> PipelineRun:
        resources = build_resource_values(
            mode="fixtures",
            data_root=self.data_root,
            fixture_root=self.fixture_root,
            now=_fixed_now,
            monotonic=_fixed_monotonic,
            run_id=run_id,
        )
        if gateway is not None:
            resources["sec_gateway"] = gateway
        dagster_root = self.root / "dagster" / run_id
        dagster_root.mkdir(parents=True, exist_ok=True)
        with ExitStack() as stack:
            stack.enter_context(
                patch.dict(
                    os.environ,
                    {"SEC_DATA_MODE": "fixtures", "DBT_DATA_MODE": "fixtures"},
                )
            )
            stack.enter_context(patch("orchestration.resources.SecClient", _deny_network))
            stack.enter_context(patch.object(socket.socket, "connect", _deny_network))
            instance = DagsterInstance.ephemeral(tempdir=dagster_root.as_posix())
            result = materialize(
                ALL_ASSETS,
                instance=instance,
                resources=resources,
                raise_on_error=False,
            )

        metadata: dict[str, dict[str, object]] = {}
        materialized_assets: set[str] = set()
        for asset in ALL_ASSETS:
            asset_name = asset.key.to_user_string()
            events = result.asset_materializations_for_node(asset.op.name)
            if not events:
                continue
            materialized_assets.add(asset_name)
            event_metadata = events[-1].metadata
            metadata[asset_name] = {
                key: _metadata_value(value) for key, value in event_metadata.items()
            }

        failure_path = self.data_root / "metadata" / "warehouse_runs" / f"{run_id}.json"
        failure_record = (
            json.loads(failure_path.read_text(encoding="utf-8")) if failure_path.is_file() else None
        )
        return PipelineRun(
            success=result.success,
            materialized_assets=frozenset(materialized_assets),
            metadata=metadata,
            active_snapshot=self.active_snapshot,
            failure_record=failure_record,
        )

    def fingerprint(self) -> PipelineFingerprint:
        active = self.active_snapshot
        parquet = {
            relation: _parquet_fingerprint(self.data_root / "parquet", relation)
            for relation in ("facts", "filings", "rejections")
        }
        connection = duckdb.connect(active.as_posix(), read_only=True)
        try:
            mart_counts = {
                relation: cast(
                    int,
                    _one(connection, f"select count(*) as count from marts.{relation}")["count"],
                )
                for relation in (
                    "mart_company_annual",
                    "mart_company_quarterly",
                    "mart_metric_lineage",
                    "mart_data_quality",
                )
            }
            companies = [
                str(row["company_ticker"])
                for row in _rows(
                    connection,
                    "select distinct company_ticker from marts.mart_data_quality order by 1",
                )
            ]
            metrics = [
                str(row["metric_key"])
                for row in _rows(
                    connection,
                    "select distinct metric_key from marts.mart_data_quality order by 1",
                )
            ]
            grains = {
                relation: cast(
                    int,
                    _one(
                        connection,
                        f"select count(*) - count(distinct {key}) as duplicates "
                        f"from marts.{relation}",
                    )["duplicates"],
                )
                for relation, key in {
                    "mart_company_annual": "company_year_key",
                    "mart_company_quarterly": "company_quarter_key",
                    "mart_metric_lineage": "company_metric_key",
                    "mart_data_quality": "data_quality_key",
                }.items()
            }
            annual = _one(
                connection,
                """
                select company_ticker, fiscal_year, revenue, operating_income, free_cash_flow
                from marts.mart_company_annual
                where company_ticker = 'MSFT' and fiscal_year = 2025
                """,
            )
            quarters = _rows(
                connection,
                """
                select fiscal_period, revenue
                from marts.mart_company_quarterly
                where company_ticker = 'MSFT' and fiscal_year = 2025
                order by fiscal_quarter
                """,
            )
            lineage = _rows(
                connection,
                """
                select metric_key, fiscal_period, metric_value, accession_number,
                       value_source, derivation_method
                from marts.mart_metric_lineage
                where company_ticker = 'MSFT'
                  and fiscal_year = 2025
                  and ((metric_key = 'revenue' and fiscal_period in ('FY', 'Q4'))
                       or (metric_key = 'free_cash_flow' and fiscal_period = 'FY'))
                order by metric_key, fiscal_period
                """,
            )
            quality = _rows(
                connection,
                """
                select company_ticker, metric_key, rejected_candidate_count,
                       normalization_rejection_count, conflicting_fact_count,
                       derived_quarter_count, validation_status
                from marts.mart_data_quality
                where fiscal_year = 2025
                  and ((company_ticker = 'AMZN' and metric_key = 'revenue')
                       or (company_ticker = 'META' and metric_key = 'revenue'))
                order by company_ticker
                """,
            )
            publication = _one(
                connection,
                """
                select run_id, build_hash, business_checksum, published_at
                from governance.snapshot_publication
                """,
            )
        finally:
            connection.close()

        rejection_pattern = (
            self.data_root / "parquet" / "rejections" / "**" / "*.parquet"
        ).as_posix()
        rejection_connection = duckdb.connect()
        try:
            rejection = _one(
                rejection_connection,
                """
                select company_ticker, reason_code, concept, unit, accession_number
                from read_parquet(?)
                order by company_ticker, concept
                """,
                [rejection_pattern],
            )
        finally:
            rejection_connection.close()

        api_golden = self.api_golden()
        business = {
            "parquet": parquet,
            "marts": {
                "row_counts": mart_counts,
                "companies": companies,
                "metrics": metrics,
                "duplicate_grain_counts": grains,
            },
            "golden": {
                "msft_annual": annual,
                "msft_quarterly_revenue": quarters,
                "msft_lineage": lineage,
                "quality_exceptions": quality,
                "normalization_rejection": rejection,
                "api": api_golden,
            },
        }
        return PipelineFingerprint(
            business=business,
            business_checksum=business_checksum(active),
            raw_snapshot_count=len(list((self.data_root / "raw").rglob("*.json"))),
            observation_metadata_count=len(
                list((self.data_root / "metadata" / "ingestion_observations").rglob("*.json"))
            ),
            active_file_hash=file_sha256(active),
            publication_row=publication,
            api_golden=api_golden,
        )

    def api_golden(self) -> Mapping[str, object]:
        with TestClient(create_app(self.active_snapshot)) as client:
            companies = client.get("/api/companies")
            metadata = client.get("/api/metadata/metrics")
            annual = client.get(
                "/api/companies/MSFT/metrics",
                params={
                    "metric": "revenue",
                    "period": "annual",
                    "start_year": 2025,
                    "end_year": 2025,
                },
            )
            quarterly = client.get(
                "/api/companies/MSFT/metrics",
                params={
                    "metric": "revenue",
                    "period": "quarterly",
                    "start_year": 2025,
                    "end_year": 2025,
                },
            )
            free_cash_flow = client.get(
                "/api/companies/MSFT/metrics",
                params={
                    "metric": "free_cash_flow",
                    "period": "annual",
                    "start_year": 2025,
                    "end_year": 2025,
                },
            )
            health = client.get("/api/data-health", params={"ticker": "AMZN", "metric": "revenue"})
        responses = (companies, metadata, annual, quarterly, free_cash_flow, health)
        assert all(response.status_code == 200 for response in responses)
        quarter_rows = quarterly.json()["data"]
        observation_fields = (
            "ticker",
            "metric",
            "value",
            "fiscal_year",
            "fiscal_period",
            "accession_number",
            "sec_filing_url",
            "value_source",
            "derivation_method",
        )

        def observation(response_row: Mapping[str, object]) -> dict[str, object]:
            return {field: response_row[field] for field in observation_fields}

        health_fields = (
            "ticker",
            "metric",
            "fiscal_year",
            "latest_annual_value",
            "accession_number",
            "rejected_candidate_count",
            "normalization_rejection_count",
            "conflicting_fact_count",
            "validation_status",
        )
        annual_row = annual.json()["data"][0]
        q4_row = next(row for row in quarter_rows if row["fiscal_period"] == "Q4")
        free_cash_flow_row = free_cash_flow.json()["data"][0]
        health_row = health.json()["data"]["quality"][0]
        golden = {
            "company_count": companies.json()["meta"]["count"],
            "metric_count": metadata.json()["meta"]["count"],
            "msft_annual_revenue": observation(annual_row),
            "msft_q4_revenue": observation(q4_row),
            "msft_annual_free_cash_flow": observation(free_cash_flow_row),
            "amzn_revenue_health": {field: health_row[field] for field in health_fields},
        }
        return golden

    def published_state(self) -> PublishedState:
        fingerprint = self.fingerprint()
        return PublishedState(
            active_file_hash=fingerprint.active_file_hash,
            business_checksum=fingerprint.business_checksum,
            publication_row=fingerprint.publication_row,
            api_golden=fingerprint.api_golden,
        )


def expected_manifest(fingerprint: PipelineFingerprint) -> dict[str, object]:
    return {
        "first_run_provenance": {
            "raw_snapshot_count": fingerprint.raw_snapshot_count,
            "observation_metadata_count": fingerprint.observation_metadata_count,
        },
        "business": fingerprint.business,
    }


def manifest_differences(
    expected: object,
    actual: object,
    *,
    path: str = "$",
) -> list[str]:
    """Return compact field-level differences without rewriting expectations."""

    if isinstance(expected, dict) and isinstance(actual, Mapping):
        differences: list[str] = []
        keys = sorted(set(expected) | set(actual))
        for key in keys:
            child_path = f"{path}.{key}"
            if key not in expected:
                differences.append(f"{child_path}: unexpected {actual[key]!r}")
            elif key not in actual:
                differences.append(f"{child_path}: missing expected {expected[key]!r}")
            else:
                differences.extend(
                    manifest_differences(expected[key], actual[key], path=child_path)
                )
        return differences
    if isinstance(expected, list) and isinstance(actual, list):
        differences = []
        if len(expected) != len(actual):
            differences.append(f"{path}: expected length {len(expected)}, found {len(actual)}")
        for index, (expected_item, actual_item) in enumerate(zip(expected, actual, strict=False)):
            differences.extend(
                manifest_differences(expected_item, actual_item, path=f"{path}[{index}]")
            )
        return differences
    return [] if expected == actual else [f"{path}: expected {expected!r}, found {actual!r}"]


def load_expected_manifest(project_root: Path) -> dict[str, object]:
    path = project_root / "tests" / "fixtures" / "expected" / "fixture_pipeline_manifest.json"
    return json.loads(path.read_text(encoding="utf-8"))


def write_manifest_for_review(path: Path, fingerprint: PipelineFingerprint) -> None:
    """Explicit developer utility; production tests never call this function."""

    path.write_text(
        json.dumps(expected_manifest(fingerprint), sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
