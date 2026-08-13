"""Integration coverage for validation and atomic API snapshot publication."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest

from orchestration.publication import (
    CandidateBuildError,
    PublicationError,
    ValidationError,
    build_candidate_database,
    business_checksum,
    file_sha256,
    publish_candidate,
    unique_candidate_path,
    validate_candidate,
)

TICKERS = ("AAPL", "AMZN", "GOOGL", "META", "MSFT")
METRICS = (
    "capital_expenditures",
    "free_cash_flow",
    "gross_profit",
    "net_income",
    "operating_cash_flow",
    "operating_income",
    "research_and_development_expense",
    "revenue",
)
PUBLISHED_AT = datetime(2026, 8, 6, 15, 30, tzinfo=UTC)


def _candidate(
    path: Path,
    *,
    revenue: int = 520,
    critical_failure: bool = False,
    ingestion_run_id: str = "fixture-run",
) -> Path:
    connection = duckdb.connect(path.as_posix())
    connection.execute("create schema marts")
    connection.execute("create schema core")
    connection.execute(
        """
        create table marts.mart_company_annual as
        select 'msft-key' as company_key, 'MSFT' as company_ticker,
               2025 as fiscal_year, ?::decimal(38, 9) as revenue,
               135::decimal(38, 9) as free_cash_flow
        """,
        [revenue],
    )
    connection.execute(
        """
        create table marts.mart_company_quarterly as
        select 'msft-key' as company_key, 'MSFT' as company_ticker,
               2025 as fiscal_year, 'Q4' as fiscal_period,
               160::decimal(38, 9) as revenue
        """
    )
    connection.execute(
        """
        create table marts.mart_metric_lineage as
        select 'metric-key' as company_metric_key, 'msft-key' as company_key,
               'MSFT' as company_ticker, 'revenue' as metric_key,
               520::decimal(38, 9) as metric_value,
               '0000789019-25-000004' as accession_number,
               'fixture.json' as source_snapshot,
               ? as ingestion_run_id
        """,
        [ingestion_run_id],
    )
    connection.execute(
        """
        create table marts.mart_data_quality (
            company_key varchar,
            company_ticker varchar,
            metric_id varchar,
            metric_key varchar,
            validation_status varchar,
            dbt_validation_status varchar
        )
        """
    )
    rows = [
        (
            f"{ticker.lower()}-key",
            ticker,
            metric,
            metric,
            "fail" if critical_failure and ticker == "MSFT" and metric == "revenue" else "pass",
            "validated_by_dbt_build",
        )
        for ticker in TICKERS
        for metric in METRICS
    ]
    connection.executemany("insert into marts.mart_data_quality values (?, ?, ?, ?, ?, ?)", rows)
    connection.close()
    return path


def _publication_row(path: Path) -> tuple[Any, ...]:
    connection = duckdb.connect(path.as_posix(), read_only=True)
    row = connection.execute(
        """
        select run_id, build_hash, business_checksum, published_at
        from governance.snapshot_publication
        """
    ).fetchone()
    connection.close()
    assert row is not None
    return row


def _failure_record(metadata_root: Path, run_id: str) -> dict[str, object]:
    path = metadata_root / "warehouse_runs" / f"{run_id}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_successful_first_publication(tmp_path: Path) -> None:
    candidate = _candidate(tmp_path / "candidate.duckdb")
    active = tmp_path / "active.duckdb"
    metadata_root = tmp_path / "metadata"

    validated = validate_candidate(candidate, run_id="first-run")
    result = publish_candidate(
        validated,
        active_path=active,
        metadata_root=metadata_root,
        published_at=PUBLISHED_AT,
    )

    assert result.outcome == "published"
    assert active.exists()
    assert not candidate.exists()
    run_id, build_hash, business_checksum, published_at = _publication_row(active)
    assert run_id == "first-run"
    assert build_hash == validated.build_hash
    assert business_checksum == validated.business_checksum
    assert published_at == PUBLISHED_AT.replace(tzinfo=None)


def test_business_checksum_is_independent_of_process_timezone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    candidate = _candidate(tmp_path / "timezone-candidate.duckdb")
    connection = duckdb.connect(candidate.as_posix())
    connection.execute(
        "alter table marts.mart_company_annual add column data_freshness_at timestamptz"
    )
    connection.execute(
        "update marts.mart_company_annual "
        "set data_freshness_at = '2026-08-07 22:30:00+00'::timestamptz"
    )
    connection.close()

    checksums = []
    for timezone in ("America/New_York", "UTC"):
        monkeypatch.setenv("TZ", timezone)
        checksums.append(business_checksum(candidate))

    assert checksums[0] == checksums[1]


def test_every_refresh_gets_a_unique_candidate_path(tmp_path: Path) -> None:
    first = unique_candidate_path(tmp_path, "fixture/run")
    second = unique_candidate_path(tmp_path, "fixture/run")

    assert first != second
    assert first.parent == tmp_path / "candidates"
    assert first.name.startswith("fixture-run-")


@pytest.mark.parametrize(
    ("mode", "expected_exclusion"),
    [("fixtures", False), ("live", True)],
)
def test_candidate_build_selects_mode_specific_dbt_tests(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    expected_exclusion: bool,
) -> None:
    captured: dict[str, object] = {}

    def run_command(command: list[str], **kwargs: object) -> object:
        captured["command"] = command
        captured["environment"] = kwargs["env"]
        environment = kwargs["env"]
        assert isinstance(environment, dict)
        candidate_path = Path(str(environment["DBT_DUCKDB_PATH"]))
        duckdb.connect(candidate_path.as_posix()).close()
        return type("Completed", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    monkeypatch.setenv("DBT_DATA_MODE", mode)
    result = build_candidate_database(
        project_root=tmp_path / "warehouse",
        parquet_root=tmp_path / "parquet",
        warehouse_root=tmp_path / "output",
        run_id=f"{mode}-run",
        dbt_executable=tmp_path / "dbt",
        run_command=run_command,  # type: ignore[arg-type]
    )

    command = captured["command"]
    environment = captured["environment"]
    assert isinstance(command, list)
    assert isinstance(environment, dict)
    assert environment["DBT_DATA_MODE"] == mode
    assert ("--exclude" in command) is expected_exclusion
    assert ("tag:fixture_only" in command) is expected_exclusion
    assert result.candidate_path.exists()


def test_candidate_build_rejects_unknown_data_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DBT_DATA_MODE", "production")

    with pytest.raises(CandidateBuildError, match="DBT_DATA_MODE"):
        build_candidate_database(
            project_root=tmp_path / "warehouse",
            parquet_root=tmp_path / "parquet",
            warehouse_root=tmp_path / "output",
            run_id="invalid-mode",
            dbt_executable=tmp_path / "dbt",
        )


def test_api_marts_must_be_portable_physical_tables(tmp_path: Path) -> None:
    candidate = _candidate(tmp_path / "view-candidate.duckdb")
    connection = duckdb.connect(candidate.as_posix())
    connection.execute("create schema intermediate")
    connection.execute(
        "create table intermediate.lineage as select * from marts.mart_metric_lineage"
    )
    connection.execute("drop table marts.mart_metric_lineage")
    connection.execute(
        "create view marts.mart_metric_lineage as select * from intermediate.lineage"
    )
    connection.close()

    with pytest.raises(ValidationError, match="must be physical tables"):
        validate_candidate(candidate, run_id="view-candidate")


def test_successful_replacement_changes_active_snapshot(tmp_path: Path) -> None:
    active = tmp_path / "active.duckdb"
    metadata_root = tmp_path / "metadata"
    first = validate_candidate(_candidate(tmp_path / "first.duckdb"), run_id="first")
    publish_candidate(
        first, active_path=active, metadata_root=metadata_root, published_at=PUBLISHED_AT
    )
    first_bytes = active.read_bytes()

    second = validate_candidate(
        _candidate(tmp_path / "second.duckdb", revenue=525), run_id="second"
    )
    result = publish_candidate(
        second, active_path=active, metadata_root=metadata_root, published_at=PUBLISHED_AT
    )

    assert result.outcome == "published"
    assert active.read_bytes() != first_bytes
    assert _publication_row(active)[0] == "second"


def test_failed_validation_retains_active_snapshot(tmp_path: Path) -> None:
    active = tmp_path / "active.duckdb"
    metadata_root = tmp_path / "metadata"
    first = validate_candidate(_candidate(tmp_path / "first.duckdb"), run_id="first")
    publish_candidate(
        first, active_path=active, metadata_root=metadata_root, published_at=PUBLISHED_AT
    )
    active_hash = file_sha256(active)

    invalid = _candidate(tmp_path / "invalid.duckdb", critical_failure=True)
    with pytest.raises(ValidationError, match="critical validation row"):
        validate_candidate(
            invalid,
            run_id="invalid",
            metadata_root=metadata_root,
            failed_asset_context="warehouse_validation",
        )

    assert file_sha256(active) == active_hash
    record = _failure_record(metadata_root, "invalid")
    assert record["failure_class"] == "dbt_model_or_test_failure"
    assert record["failed_asset_context"] == "warehouse_validation"


def test_simulated_publication_failure_retains_active_snapshot(tmp_path: Path) -> None:
    active = tmp_path / "active.duckdb"
    metadata_root = tmp_path / "metadata"
    first = validate_candidate(_candidate(tmp_path / "first.duckdb"), run_id="first")
    publish_candidate(
        first, active_path=active, metadata_root=metadata_root, published_at=PUBLISHED_AT
    )
    active_hash = file_sha256(active)
    replacement = validate_candidate(
        _candidate(tmp_path / "replacement.duckdb", revenue=525), run_id="replacement"
    )

    def fail_replace(
        source: str | bytes | os.PathLike[str], target: str | bytes | os.PathLike[str]
    ) -> None:
        raise OSError(f"simulated replacement failure: {source!r} -> {target!r}")

    with pytest.raises(PublicationError, match="simulated replacement failure"):
        publish_candidate(
            replacement,
            active_path=active,
            metadata_root=metadata_root,
            published_at=PUBLISHED_AT,
            replace=fail_replace,
        )

    assert file_sha256(active) == active_hash
    record = _failure_record(metadata_root, "replacement")
    assert record["failure_class"] == "api_snapshot_publication_failure"
    assert record["failed_asset_context"] == "api_ready_snapshot"


def test_unchanged_refresh_preserves_active_database_bytes(tmp_path: Path) -> None:
    active = tmp_path / "active.duckdb"
    metadata_root = tmp_path / "metadata"
    first = validate_candidate(_candidate(tmp_path / "first.duckdb"), run_id="first")
    publish_candidate(
        first, active_path=active, metadata_root=metadata_root, published_at=PUBLISHED_AT
    )
    active_hash = file_sha256(active)

    unchanged = validate_candidate(
        _candidate(tmp_path / "unchanged.duckdb", ingestion_run_id="another-run"),
        run_id="unchanged",
    )
    result = publish_candidate(
        unchanged, active_path=active, metadata_root=metadata_root, published_at=PUBLISHED_AT
    )

    assert result.outcome == "unchanged"
    assert file_sha256(active) == active_hash
    assert not unchanged.candidate_path.exists()
    assert _publication_row(active)[0] == "first"
