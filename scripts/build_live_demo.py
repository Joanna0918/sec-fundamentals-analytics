"""Build a portable, reviewable live-data demo from one successful local publication."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import duckdb

from ingestion.normalize import (
    NormalizedBatch,
    SnapshotProvenance,
    normalize_snapshots,
    write_normalized_parquet,
)
from ingestion.schemas import SecSource
from ingestion.snapshots import hash_content
from orchestration.publication import (
    BUSINESS_MARTS,
    build_candidate_database,
    business_checksum,
    file_sha256,
    publish_candidate,
    validate_candidate,
)
from scripts.verify_live_demo import (
    DATASETS,
    EXPECTED_COMPANIES,
    EXPECTED_METRICS,
    GRAIN_KEYS,
    logical_parquet_fingerprint,
    verify_bundle,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_ROOT = PROJECT_ROOT / "data"
DEFAULT_DESTINATION = PROJECT_ROOT / "demo" / "live-2026-08-07"
EXPECTED_INGESTION_RUN_ID = "7dc228f7-5d2d-4a3b-8d44-c5940527dd6d"
EXPECTED_ORIGINAL_PUBLICATION_RUN_ID = "7dc228f7-5d2d-4a3b-8d44-c5940527dd6d"
BUNDLE_ID = "live-2026-08-07"
PORTABLE_RUN_ID = "live-2026-08-07-portable"


class DemoBuildError(RuntimeError):
    """Source evidence cannot produce the approved portable demo."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise DemoBuildError(message)


def _count(connection: duckdb.DuckDBPyConnection, query: str) -> int:
    row = connection.execute(query).fetchone()
    _require(row is not None, f"count query returned no row: {query}")
    return int(cast(int, cast(tuple[object, ...], row)[0]))


@contextmanager
def _environment(values: Mapping[str, str]) -> Iterator[None]:
    previous = {key: os.environ.get(key) for key in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _read_observations(metadata_root: Path, run_id: str) -> list[dict[str, Any]]:
    observations: list[dict[str, Any]] = []
    for path in sorted((metadata_root / "ingestion_observations").rglob("*.json")):
        item = json.loads(path.read_text(encoding="utf-8"))
        if item.get("run_id") == run_id:
            observations.append(item)
    _require(len(observations) == 11, f"expected 11 source observations, found {len(observations)}")
    _require(
        all(item.get("schema_validation_status") == "accepted" for item in observations),
        "source observations include rejected payloads",
    )
    return observations


def _parquet_run_ids(parquet_root: Path) -> set[str]:
    run_ids: set[str] = set()
    connection = duckdb.connect()
    try:
        for dataset in DATASETS:
            pattern = (parquet_root / dataset / "**" / "*.parquet").as_posix()
            rows = connection.execute(
                "select distinct ingestion_run_id from read_parquet(?)", [pattern]
            ).fetchall()
            run_ids.update(str(row[0]) for row in rows)
    finally:
        connection.close()
    return run_ids


def _copy_sources(
    *,
    source_data_root: Path,
    observations: Sequence[Mapping[str, Any]],
    staged_bundle: Path,
    run_id: str,
) -> tuple[list[SnapshotProvenance], list[dict[str, object]]]:
    provenance: list[SnapshotProvenance] = []
    manifest_entries: list[dict[str, object]] = []
    seen: set[tuple[str, str | None]] = set()
    for item in observations:
        source = SecSource(str(item["source"]))
        ticker = None if item.get("company_ticker") is None else str(item["company_ticker"])
        identity = (source.value, ticker)
        _require(identity not in seen, f"duplicate source observation: {identity}")
        seen.add(identity)
        snapshot_text = str(item["snapshot_path"])
        source_path = source_data_root / snapshot_text
        expected_hash = str(item["content_hash"])
        _require(source_path.is_file(), f"missing raw source: {snapshot_text}")
        _require(
            hash_content(source_path.read_bytes()) == expected_hash,
            f"raw hash mismatch: {snapshot_text}",
        )
        destination_relative = Path(snapshot_text)
        destination = staged_bundle / destination_relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_path, destination)
        portable_path = Path("demo") / BUNDLE_ID / destination_relative
        provenance.append(SnapshotProvenance(source, destination, expected_hash, run_id))
        manifest_entries.append(
            {
                "path": destination_relative.as_posix(),
                "source": source.value,
                "source_url": item["source_url"],
                "company_ticker": ticker,
                "company_cik": item.get("company_cik"),
                "retrieved_at": item["retrieved_at"],
                "sha256": expected_hash,
                "portable_lineage_path": portable_path.as_posix(),
            }
        )
    sources = [entry["source"] for entry in manifest_entries]
    _require(sources.count(SecSource.COMPANY_TICKERS_EXCHANGE.value) == 1, "expected one universe")
    _require(sources.count(SecSource.SUBMISSIONS.value) == 5, "expected five submissions")
    _require(sources.count(SecSource.COMPANY_FACTS.value) == 5, "expected five companyfacts")
    return provenance, sorted(manifest_entries, key=lambda item: str(item["path"]))


def _portable_batch(batch: NormalizedBatch, staged_bundle: Path) -> NormalizedBatch:
    prefix = Path("demo") / BUNDLE_ID

    def portable(record: Any) -> Any:
        relative = record.source_snapshot.relative_to(staged_bundle)
        return replace(record, source_snapshot=prefix / relative)

    return NormalizedBatch(
        tuple(portable(record) for record in batch.filings),
        tuple(portable(record) for record in batch.facts),
        tuple(portable(record) for record in batch.rejections),
    )


def _compare_parquet(original_root: Path, portable_root: Path) -> None:
    connection = duckdb.connect()
    try:
        for dataset in DATASETS:
            original = (original_root / dataset / "**" / "*.parquet").as_posix()
            portable = (portable_root / dataset / "**" / "*.parquet").as_posix()
            columns = [
                str(row[0])
                for row in connection.execute(
                    "describe select * from read_parquet(?)", [original]
                ).fetchall()
                if str(row[0]) != "source_snapshot"
            ]
            projection = ", ".join(f'"{column}"' for column in columns)
            difference = connection.execute(
                f"select * from ((select {projection} from read_parquet(?)) "
                f"except all (select {projection} from read_parquet(?))) "
                f"union all select * from ((select {projection} from read_parquet(?)) "
                f"except all (select {projection} from read_parquet(?))) limit 1",
                [original, portable, portable, original],
            ).fetchone()
            _require(difference is None, f"portable Parquet differs from source: {dataset}")
    finally:
        connection.close()


def _relation_difference(
    original: duckdb.DuckDBPyConnection,
    relation: str,
) -> tuple[object, ...] | None:
    columns = [
        str(row[0])
        for row in original.execute(f"describe select * from {relation}").fetchall()
        if not (
            relation in {"core.fct_filing", "marts.mart_metric_lineage"}
            and str(row[0]) == "source_snapshot"
        )
    ]
    projection = ", ".join(f'"{column}"' for column in columns)
    return original.execute(
        f"select * from ((select {projection} from {relation}) except all "
        f"(select {projection} from portable.{relation})) union all "
        f"select * from ((select {projection} from portable.{relation}) except all "
        f"(select {projection} from {relation})) limit 1"
    ).fetchone()


def _compare_warehouses(original_path: Path, portable_path: Path) -> None:
    original = duckdb.connect(original_path.as_posix(), read_only=True)
    try:
        quoted_path = portable_path.as_posix().replace("'", "''")
        original.execute(f"attach '{quoted_path}' as portable (read_only)")
        for relation in (
            "core.dim_company",
            "core.dim_metric",
            "core.fct_filing",
            *(f"marts.{mart}" for mart in BUSINESS_MARTS),
        ):
            difference = _relation_difference(original, relation)
            _require(
                difference is None,
                f"warehouse business difference in {relation}: {difference}",
            )
        original.execute("detach portable")
    finally:
        original.close()


def _publication(path: Path) -> dict[str, object]:
    connection = duckdb.connect(path.as_posix(), read_only=True)
    try:
        row = connection.execute(
            "select run_id, build_hash, business_checksum, published_at "
            "from governance.snapshot_publication"
        ).fetchone()
    finally:
        connection.close()
    _require(row is not None, f"missing publication row: {path}")
    row = cast(tuple[object, ...], row)
    return {
        "run_id": str(row[0]),
        "build_hash": str(row[1]),
        "business_checksum": str(row[2]),
        "published_at": cast(datetime, row[3]).isoformat(),
        "file_sha256": file_sha256(path),
    }


def _make_self_contained(path: Path) -> None:
    """Copy physical evidence into a fresh database with no build-time catalog residue."""

    clean_path = path.with_name("active.clean.duckdb")
    clean_path.unlink(missing_ok=True)
    connection = duckdb.connect(clean_path.as_posix())
    try:
        quoted_source = path.as_posix().replace("'", "''")
        connection.execute(f"attach '{quoted_source}' as source (read_only)")
        tables = connection.execute(
            "select schema_name, table_name from duckdb_tables() "
            "where database_name = 'source' order by schema_name, table_name"
        ).fetchall()
        for schema, table in tables:
            quoted_schema = str(schema).replace('"', '""')
            quoted_table = str(table).replace('"', '""')
            connection.execute(f'create schema if not exists "{quoted_schema}"')
            connection.execute(
                f'create table "{quoted_schema}"."{quoted_table}" as '
                f'select * from source."{quoted_schema}"."{quoted_table}"'
            )
        connection.execute("detach source")
        connection.execute("checkpoint")
    finally:
        connection.close()
    clean_path.replace(path)


def _warehouse_summary(path: Path) -> dict[str, object]:
    connection = duckdb.connect(path.as_posix(), read_only=True)
    try:
        mart_counts = {
            relation: _count(connection, f"select count(*) from marts.{relation}")
            for relation in GRAIN_KEYS
        }
        duplicates = {
            relation: _count(
                connection,
                f"select count(*) from (select {grain} from marts.{relation} "
                f"group by 1 having count(*) > 1)",
            )
            for relation, grain in GRAIN_KEYS.items()
        }
        companies = [
            str(row[0])
            for row in connection.execute(
                "select distinct company_ticker from marts.mart_data_quality order by 1"
            ).fetchall()
        ]
        metrics = [
            str(row[0])
            for row in connection.execute(
                "select distinct metric_key from marts.mart_data_quality order by 1"
            ).fetchall()
        ]
        coverage: dict[str, dict[str, object]] = {}
        for ticker in companies:
            annual = connection.execute(
                "select min(fiscal_year), max(fiscal_year), count(*) "
                "from marts.mart_company_annual where company_ticker = ?",
                [ticker],
            ).fetchone()
            quarterly = connection.execute(
                "select min(fiscal_year), max(fiscal_year), count(*) "
                "from marts.mart_company_quarterly where company_ticker = ?",
                [ticker],
            ).fetchone()
            _require(annual is not None, f"missing annual coverage row for {ticker}")
            _require(quarterly is not None, f"missing quarterly coverage row for {ticker}")
            annual = cast(tuple[object, ...], annual)
            quarterly = cast(tuple[object, ...], quarterly)
            coverage[ticker] = {
                "annual": {"min_year": annual[0], "max_year": annual[1], "row_count": annual[2]},
                "quarterly": {
                    "min_year": quarterly[0],
                    "max_year": quarterly[1],
                    "row_count": quarterly[2],
                },
            }
        row = connection.execute(
            "select metric_value, fiscal_year, fiscal_period, accession_number, value_source, "
            "derivation_method from marts.mart_metric_lineage where company_ticker = 'MSFT' "
            "and metric_key = 'revenue' and fiscal_year = 2025 and fiscal_period = 'FY'"
        ).fetchone()
    finally:
        connection.close()
    _require(companies == EXPECTED_COMPANIES, f"company boundary mismatch: {companies}")
    _require(metrics == EXPECTED_METRICS, f"metric boundary mismatch: {metrics}")
    _require(row is not None, "missing representative MSFT FY2025 revenue")
    row = cast(tuple[Any, ...], row)
    accession = str(row[3])
    representative = {
        "ticker": "MSFT",
        "metric": "revenue",
        "value": format(row[0], "f"),
        "fiscal_year": int(row[1]),
        "fiscal_period": str(row[2]),
        "accession_number": accession,
        "sec_filing_url": (
            "https://www.sec.gov/Archives/edgar/data/789019/"
            f"{accession.replace('-', '')}/msft-20250630.htm"
        ),
        "value_source": str(row[4]),
        "derivation_method": str(row[5]),
    }
    return {
        "companies": companies,
        "metrics": metrics,
        "mart_row_counts": mart_counts,
        "duplicate_grain_counts": duplicates,
        "coverage": coverage,
        "representative": representative,
    }


def _parquet_manifest(bundle_root: Path) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = []
    for dataset in DATASETS:
        fingerprint = logical_parquet_fingerprint(bundle_root, dataset)
        files = [
            {
                "path": path.relative_to(bundle_root).as_posix(),
                "sha256": file_sha256(path),
            }
            for path in sorted((bundle_root / "parquet" / dataset).rglob("*.parquet"))
        ]
        entries.append({"dataset": dataset, **fingerprint, "files": files})
    return entries


def _write_bundle_readme(path: Path) -> None:
    path.write_text(
        """# Curated Live SEC Demo — 2026-08-07

This immutable bundle is portable evidence from one successful live SEC ingestion and
publication. It is dated analytical evidence, not current market data or investment advice.

It contains the eleven source payloads used by the run, normalized Parquet, one validated
DuckDB API snapshot, and an integrity manifest. Machine-specific lineage locations were
replaced with paths rooted in this bundle; raw SEC bytes and content hashes are unchanged.

From the repository root:

```bash
make verify-demo
make demo
```

Fixtures under `tests/fixtures/` remain the canonical deterministic reproduction and CI path.
See the root README and `docs/operations/refresh-and-recovery.md` for limitations and refresh
instructions.
""",
        encoding="utf-8",
    )


def build_bundle(
    *,
    source_data_root: Path,
    destination: Path,
    expected_ingestion_run_id: str,
    expected_publication_run_id: str,
    overwrite: bool = False,
) -> Path:
    """Build and atomically install one portable demo after equivalence checks."""

    source_data_root = source_data_root.resolve()
    original_warehouse = source_data_root / "warehouse" / "active.duckdb"
    original_parquet = source_data_root / "parquet"
    original_publication = _publication(original_warehouse)
    _require(
        original_publication["run_id"] == expected_publication_run_id,
        "unexpected original publication run ID",
    )
    _require(
        business_checksum(original_warehouse) == original_publication["business_checksum"],
        "original publication business checksum does not match its warehouse",
    )
    run_ids = _parquet_run_ids(original_parquet)
    _require(run_ids == {expected_ingestion_run_id}, f"mixed/unexpected Parquet run IDs: {run_ids}")
    observations = _read_observations(source_data_root / "metadata", expected_ingestion_run_id)
    if destination.exists() and not overwrite:
        raise DemoBuildError(f"destination exists; pass --overwrite after review: {destination}")

    with tempfile.TemporaryDirectory(prefix="sec-live-demo-") as temporary_text:
        temporary = Path(temporary_text)
        staged = temporary / BUNDLE_ID
        staged.mkdir()
        provenance, raw_manifest = _copy_sources(
            source_data_root=source_data_root,
            observations=observations,
            staged_bundle=staged,
            run_id=expected_ingestion_run_id,
        )
        batch = normalize_snapshots(provenance)
        portable = _portable_batch(batch, staged)
        write_normalized_parquet(portable, staged / "parquet")
        _compare_parquet(original_parquet, staged / "parquet")

        warehouse_work = temporary / "warehouse"
        with _environment({"DBT_DATA_MODE": "live", "SEC_DATA_MODE": "live"}):
            candidate = build_candidate_database(
                project_root=PROJECT_ROOT / "warehouse",
                parquet_root=staged / "parquet",
                warehouse_root=warehouse_work,
                run_id=PORTABLE_RUN_ID,
                dbt_executable=PROJECT_ROOT / ".venv" / "bin" / "dbt",
            )
        validated = validate_candidate(candidate, run_id=PORTABLE_RUN_ID)
        original_published_at = datetime.fromisoformat(
            str(original_publication["published_at"])
        ).replace(tzinfo=UTC)
        publish_candidate(
            validated,
            active_path=staged / "active.duckdb",
            metadata_root=temporary / "metadata",
            published_at=original_published_at,
        )
        _compare_warehouses(original_warehouse, staged / "active.duckdb")
        _make_self_contained(staged / "active.duckdb")
        summary = _warehouse_summary(staged / "active.duckdb")
        portable_publication = _publication(staged / "active.duckdb")
        _write_bundle_readme(staged / "README.md")
        retrieved_values = [
            datetime.fromisoformat(str(item["retrieved_at"]).replace("Z", "+00:00"))
            for item in raw_manifest
        ]
        manifest = {
            "schema_version": 1,
            "bundle_id": BUNDLE_ID,
            "classification": "live_sec_evidence",
            "disclaimer": (
                "Dated SEC evidence for reproducibility; not current data or investment advice."
            ),
            "source": {
                "ingestion_run_id": expected_ingestion_run_id,
                "retrieval_started_at": min(retrieved_values).isoformat().replace("+00:00", "Z"),
                "retrieval_finished_at": max(retrieved_values).isoformat().replace("+00:00", "Z"),
            },
            "publication": {
                "original_live": original_publication,
                "portable_demo": portable_publication,
            },
            "artifacts": {"raw": raw_manifest, "parquet": _parquet_manifest(staged)},
            "warehouse": {
                key: summary[key]
                for key in (
                    "companies",
                    "metrics",
                    "mart_row_counts",
                    "duplicate_grain_counts",
                    "coverage",
                )
            },
            "representative_observation": summary["representative"],
        }
        (staged / "manifest.json").write_text(
            json.dumps(manifest, sort_keys=True, indent=2, default=str) + "\n",
            encoding="utf-8",
        )
        verify_bundle(staged)
        destination.parent.mkdir(parents=True, exist_ok=True)
        replacement = destination.with_name(f".{destination.name}.new")
        if replacement.exists():
            shutil.rmtree(replacement)
        shutil.copytree(staged, replacement)
        if destination.exists():
            shutil.rmtree(destination)
        replacement.replace(destination)
    return destination


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-data-root", type=Path, default=DEFAULT_DATA_ROOT)
    parser.add_argument("--destination", type=Path, default=DEFAULT_DESTINATION)
    parser.add_argument("--expected-ingestion-run-id", default=EXPECTED_INGESTION_RUN_ID)
    parser.add_argument(
        "--expected-publication-run-id", default=EXPECTED_ORIGINAL_PUBLICATION_RUN_ID
    )
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    try:
        destination = build_bundle(
            source_data_root=args.source_data_root,
            destination=args.destination,
            expected_ingestion_run_id=args.expected_ingestion_run_id,
            expected_publication_run_id=args.expected_publication_run_id,
            overwrite=args.overwrite,
        )
    except (DemoBuildError, OSError, ValueError, duckdb.Error) as error:
        print(f"Live demo build failed: {error}")
        return 1
    print(f"Built verified live demo at {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
