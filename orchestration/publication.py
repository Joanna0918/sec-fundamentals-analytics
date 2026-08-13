"""Candidate validation and atomic publication for the read-only API snapshot."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import duckdb

SUPPORTED_COMPANIES = frozenset({"AAPL", "AMZN", "GOOGL", "META", "MSFT"})
SUPPORTED_METRICS = frozenset(
    {
        "capital_expenditures",
        "free_cash_flow",
        "gross_profit",
        "net_income",
        "operating_cash_flow",
        "operating_income",
        "research_and_development_expense",
        "revenue",
    }
)
REQUIRED_MART_COLUMNS: Mapping[str, frozenset[str]] = {
    "mart_company_annual": frozenset(
        {"company_key", "company_ticker", "fiscal_year", "revenue", "free_cash_flow"}
    ),
    "mart_company_quarterly": frozenset(
        {"company_key", "company_ticker", "fiscal_year", "fiscal_period", "revenue"}
    ),
    "mart_metric_lineage": frozenset(
        {
            "company_metric_key",
            "company_key",
            "company_ticker",
            "metric_key",
            "metric_value",
            "accession_number",
            "source_snapshot",
        }
    ),
    "mart_data_quality": frozenset(
        {
            "company_key",
            "company_ticker",
            "metric_id",
            "metric_key",
            "validation_status",
            "dbt_validation_status",
        }
    ),
}
BUSINESS_MARTS = tuple(sorted(REQUIRED_MART_COLUMNS))
NON_BUSINESS_CHECKSUM_COLUMNS = frozenset({"ingestion_run_id"})


class CandidateBuildError(RuntimeError):
    """dbt could not produce a complete candidate database."""


class ValidationError(RuntimeError):
    """A candidate database is not safe for API consumption."""


class PublicationError(RuntimeError):
    """A validated candidate could not cross the publication boundary."""


@dataclass(frozen=True)
class CandidateDatabase:
    candidate_path: Path
    run_id: str
    build_hash: str


@dataclass(frozen=True)
class ValidatedCandidate:
    candidate_path: Path
    run_id: str
    build_hash: str
    business_checksum: str


@dataclass(frozen=True)
class PublicationResult:
    active_path: Path
    run_id: str
    build_hash: str
    business_checksum: str
    published_at: datetime
    outcome: str


def file_sha256(path: Path) -> str:
    """Return a streaming SHA-256 digest for one file."""

    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def unique_candidate_path(warehouse_root: Path, run_id: str) -> Path:
    """Allocate a non-existing candidate path scoped to one refresh."""

    safe_run_id = re.sub(r"[^A-Za-z0-9_.-]+", "-", run_id).strip("-.") or "run"
    return warehouse_root / "candidates" / f"{safe_run_id}-{uuid.uuid4().hex}.duckdb"


def build_candidate_database(
    *,
    project_root: Path,
    parquet_root: Path,
    warehouse_root: Path,
    run_id: str,
    dbt_executable: Path,
    run_command: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> CandidateDatabase:
    """Run the complete dbt build against a unique, isolated database."""

    candidate_path = unique_candidate_path(warehouse_root, run_id)
    candidate_path.parent.mkdir(parents=True, exist_ok=True)
    environment = os.environ.copy()
    data_mode = (
        environment.get("DBT_DATA_MODE", environment.get("SEC_DATA_MODE", "fixtures"))
        .strip()
        .lower()
    )
    if data_mode not in {"fixtures", "live"}:
        raise CandidateBuildError("DBT_DATA_MODE must be 'fixtures' or 'live'")
    environment["DBT_DATA_MODE"] = data_mode
    environment["DBT_DUCKDB_PATH"] = candidate_path.as_posix()
    environment["DBT_PARQUET_ROOT"] = parquet_root.as_posix()
    command = [
        dbt_executable.as_posix(),
        "build",
        "--project-dir",
        project_root.as_posix(),
        "--profiles-dir",
        project_root.as_posix(),
        "--target-path",
        (candidate_path.parent / f"{candidate_path.stem}-target").as_posix(),
    ]
    if data_mode == "live":
        command.extend(["--exclude", "tag:fixture_only"])
    try:
        completed = run_command(
            command,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as error:
        raise CandidateBuildError(f"could not start dbt build: {error}") from error
    if completed.returncode != 0:
        diagnostic = (completed.stderr or completed.stdout).strip()[-4000:]
        raise CandidateBuildError(f"dbt build failed: {diagnostic}")
    if not candidate_path.is_file():
        raise CandidateBuildError("dbt build completed without creating the candidate database")
    return CandidateDatabase(candidate_path, run_id, file_sha256(candidate_path))


def _canonical_value(value: object) -> object:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.hex()
    return value


def business_checksum(path: Path) -> str:
    """Hash ordered API-visible mart rows without depending on DuckDB file bytes."""

    digest = hashlib.sha256()
    connection = duckdb.connect(path.as_posix(), read_only=True)
    try:
        connection.execute("set TimeZone = 'UTC'")
        for relation in BUSINESS_MARTS:
            available_columns = [
                str(row[0])
                for row in connection.execute(
                    """
                    select column_name
                    from information_schema.columns
                    where table_schema = 'marts' and table_name = ?
                    order by ordinal_position
                    """,
                    [relation],
                ).fetchall()
            ]
            checksum_columns = [
                column
                for column in available_columns
                if column not in NON_BUSINESS_CHECKSUM_COLUMNS
            ]
            projection = ", ".join(f'"{column}"' for column in checksum_columns)
            cursor = connection.execute(f'select {projection} from marts."{relation}" order by all')
            columns = [description[0] for description in cursor.description]
            digest.update(
                json.dumps(
                    {"relation": relation, "columns": columns},
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode()
            )
            for row in cursor.fetchall():
                digest.update(
                    json.dumps(
                        [_canonical_value(value) for value in row],
                        sort_keys=True,
                        separators=(",", ":"),
                    ).encode()
                )
    finally:
        connection.close()
    return digest.hexdigest()


def _stored_business_checksum(path: Path) -> str | None:
    connection = duckdb.connect(path.as_posix(), read_only=True)
    try:
        row = connection.execute(
            """
            select business_checksum
            from governance.snapshot_publication
            """
        ).fetchone()
    except duckdb.Error:
        return None
    finally:
        connection.close()
    return None if row is None else str(row[0])


def _write_run_record(metadata_root: Path, run_id: str, record: Mapping[str, object]) -> None:
    destination = metadata_root / "warehouse_runs" / f"{run_id}.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{uuid.uuid4().hex}.tmp")
    payload = json.dumps(record, sort_keys=True, indent=2, default=str) + "\n"
    try:
        temporary.write_text(payload, encoding="utf-8")
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


def record_failure(
    *,
    metadata_root: Path,
    run_id: str,
    failure_class: str,
    failed_asset_context: str,
    error: Exception,
    recorded_at: datetime | None = None,
) -> None:
    """Persist concise classified context without touching the active snapshot."""

    timestamp = recorded_at or datetime.now(UTC)
    _write_run_record(
        metadata_root,
        run_id,
        {
            "run_id": run_id,
            "status": "failed",
            "failure_class": failure_class,
            "failed_asset_context": failed_asset_context,
            "error": str(error),
            "recorded_at": timestamp.astimezone(UTC).isoformat(),
        },
    )


def _validate_relations(connection: duckdb.DuckDBPyConnection) -> None:
    rows = connection.execute(
        """
        select table_name, table_type
        from information_schema.tables
        where table_schema = 'marts'
        """
    ).fetchall()
    relation_types = {str(row[0]): str(row[1]) for row in rows}
    present = set(relation_types)
    missing = set(REQUIRED_MART_COLUMNS) - present
    if missing:
        raise ValidationError(f"required marts are missing: {', '.join(sorted(missing))}")
    non_tables = {
        relation for relation in REQUIRED_MART_COLUMNS if relation_types[relation] != "BASE TABLE"
    }
    if non_tables:
        raise ValidationError(
            "API marts must be physical tables before publication: " + ", ".join(sorted(non_tables))
        )

    for relation, expected_columns in REQUIRED_MART_COLUMNS.items():
        rows = connection.execute(
            """
            select column_name
            from information_schema.columns
            where table_schema = 'marts' and table_name = ?
            """,
            [relation],
        ).fetchall()
        present_columns = {str(row[0]) for row in rows}
        missing_columns = expected_columns - present_columns
        if missing_columns:
            raise ValidationError(
                f"required columns are missing from {relation}: "
                + ", ".join(sorted(missing_columns))
            )


def _validate_bounds(connection: duckdb.DuckDBPyConnection) -> None:
    tickers = {
        str(row[0])
        for row in connection.execute(
            "select distinct company_ticker from marts.mart_data_quality"
        ).fetchall()
    }
    metrics = {
        str(row[0])
        for row in connection.execute(
            "select distinct metric_key from marts.mart_data_quality"
        ).fetchall()
    }
    if tickers != SUPPORTED_COMPANIES:
        raise ValidationError(
            f"supported company boundary mismatch: expected {sorted(SUPPORTED_COMPANIES)}, "
            f"found {sorted(tickers)}"
        )
    if metrics != SUPPORTED_METRICS:
        raise ValidationError(
            f"supported metric boundary mismatch: expected {sorted(SUPPORTED_METRICS)}, "
            f"found {sorted(metrics)}"
        )


def _validate_quality(connection: duckdb.DuckDBPyConnection) -> None:
    failure_count = connection.execute(
        """
        select count(*)
        from marts.mart_data_quality
        where validation_status = 'fail'
           or dbt_validation_status <> 'validated_by_dbt_build'
           or dbt_validation_status is null
        """
    ).fetchone()
    if failure_count is None or int(failure_count[0]) > 0:
        count = "unknown" if failure_count is None else str(failure_count[0])
        raise ValidationError(f"candidate contains {count} critical validation row(s)")


def validate_candidate(
    candidate: CandidateDatabase | Path,
    *,
    run_id: str | None = None,
    metadata_root: Path | None = None,
    failed_asset_context: str = "warehouse_validation",
) -> ValidatedCandidate:
    """Apply the explicit API-readiness checks to one closed candidate database."""

    if isinstance(candidate, CandidateDatabase):
        candidate_path = candidate.candidate_path
        resolved_run_id = candidate.run_id
        build_hash = candidate.build_hash
    else:
        candidate_path = candidate
        resolved_run_id = (run_id or "").strip()
        build_hash = file_sha256(candidate_path)
    if not resolved_run_id:
        raise ValueError("run_id is required when validating a candidate path")

    try:
        connection = duckdb.connect(candidate_path.as_posix(), read_only=True)
        try:
            _validate_relations(connection)
            _validate_bounds(connection)
            _validate_quality(connection)
        finally:
            connection.close()
        checksum = business_checksum(candidate_path)
    except (duckdb.Error, OSError, ValidationError) as error:
        validation_error = (
            error
            if isinstance(error, ValidationError)
            else ValidationError(f"candidate validation failed: {error}")
        )
        if metadata_root is not None:
            record_failure(
                metadata_root=metadata_root,
                run_id=resolved_run_id,
                failure_class="dbt_model_or_test_failure",
                failed_asset_context=failed_asset_context,
                error=validation_error,
            )
        raise validation_error from error

    return ValidatedCandidate(candidate_path, resolved_run_id, build_hash, checksum)


def _write_publication_table(candidate: ValidatedCandidate, published_at: datetime) -> None:
    connection = duckdb.connect(candidate.candidate_path.as_posix())
    try:
        connection.execute("create schema if not exists governance")
        connection.execute("drop table if exists governance.snapshot_publication")
        connection.execute(
            """
            create table governance.snapshot_publication (
                run_id varchar not null,
                build_hash varchar not null,
                business_checksum varchar not null,
                published_at timestamp not null
            )
            """
        )
        utc_timestamp = published_at.astimezone(UTC).replace(tzinfo=None)
        connection.execute(
            "insert into governance.snapshot_publication values (?, ?, ?, ?)",
            [candidate.run_id, candidate.build_hash, candidate.business_checksum, utc_timestamp],
        )
        connection.execute("checkpoint")
    finally:
        connection.close()


def publish_candidate(
    candidate: ValidatedCandidate,
    *,
    active_path: Path,
    metadata_root: Path,
    published_at: datetime,
    replace: Callable[
        [str | bytes | os.PathLike[str], str | bytes | os.PathLike[str]], None
    ] = os.replace,
) -> PublicationResult:
    """Publish with one atomic visibility change, or preserve the prior active bytes."""

    active_path.parent.mkdir(parents=True, exist_ok=True)
    if active_path.exists():
        try:
            active_checksum = business_checksum(active_path)
            stored_checksum = _stored_business_checksum(active_path)
        except (duckdb.Error, OSError):
            active_checksum = None
            stored_checksum = None
        if active_checksum == candidate.business_checksum == stored_checksum:
            candidate.candidate_path.unlink(missing_ok=True)
            return PublicationResult(
                active_path,
                candidate.run_id,
                candidate.build_hash,
                candidate.business_checksum,
                published_at,
                "unchanged",
            )

    try:
        _write_publication_table(candidate, published_at)
        replace(candidate.candidate_path, active_path)
    except (duckdb.Error, OSError) as error:
        publication_error = PublicationError(str(error))
        record_failure(
            metadata_root=metadata_root,
            run_id=candidate.run_id,
            failure_class="api_snapshot_publication_failure",
            failed_asset_context="api_ready_snapshot",
            error=publication_error,
            recorded_at=published_at,
        )
        raise publication_error from error

    return PublicationResult(
        active_path,
        candidate.run_id,
        candidate.build_hash,
        candidate.business_checksum,
        published_at,
        "published",
    )
