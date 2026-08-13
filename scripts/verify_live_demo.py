"""Verify the committed live-data demo without mutating it or using the network."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path, PurePosixPath
from typing import Any, cast

import duckdb
from fastapi.testclient import TestClient

from api.app import create_app
from api.db import SnapshotDatabase
from ingestion.schemas import SecSource, validate_sec_payload
from orchestration.publication import business_checksum, file_sha256

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DEMO_ROOT = PROJECT_ROOT / "demo" / "live-2026-08-07"
BUNDLE_ID = "live-2026-08-07"
DATASETS = ("facts", "filings", "rejections")
EXPECTED_COMPANIES = ["AAPL", "AMZN", "GOOGL", "META", "MSFT"]
EXPECTED_METRICS = [
    "capital_expenditures",
    "free_cash_flow",
    "gross_profit",
    "net_income",
    "operating_cash_flow",
    "operating_income",
    "research_and_development_expense",
    "revenue",
]
GRAIN_KEYS = {
    "mart_company_annual": "company_year_key",
    "mart_company_quarterly": "company_quarter_key",
    "mart_data_quality": "data_quality_key",
    "mart_metric_lineage": "company_metric_key",
}


class DemoVerificationError(RuntimeError):
    """The committed live demo differs from its declared integrity contract."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise DemoVerificationError(message)


def _count(connection: duckdb.DuckDBPyConnection, query: str) -> int:
    row = connection.execute(query).fetchone()
    _require(row is not None, f"count query returned no row: {query}")
    return int(cast(int, cast(tuple[object, ...], row)[0]))


def _sha256(path: Path) -> str:
    return file_sha256(path)


def _scalar(value: object) -> object:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.hex()
    return value


def logical_parquet_fingerprint(bundle_root: Path, dataset: str) -> dict[str, object]:
    """Return a path-independent fingerprint for one normalized dataset."""

    files = sorted((bundle_root / "parquet" / dataset).rglob("*.parquet"))
    _require(bool(files), f"parquet.{dataset}: no files")
    pattern = (bundle_root / "parquet" / dataset / "**" / "*.parquet").as_posix()
    connection = duckdb.connect()
    try:
        connection.execute("set TimeZone = 'UTC'")
        cursor = connection.execute("select * from read_parquet(?) limit 0", [pattern])
        columns = [str(column[0]) for column in cursor.description]
        projection = ", ".join(f'"{column}"' for column in columns)
        cursor = connection.execute(
            f"select {projection} from read_parquet(?) order by all", [pattern]
        )
        rows = [[_scalar(value) for value in row] for row in cursor.fetchall()]
    finally:
        connection.close()
    encoded = json.dumps(
        {"columns": columns, "rows": rows}, sort_keys=True, separators=(",", ":")
    ).encode()
    return {
        "file_count": len(files),
        "row_count": len(rows),
        "logical_hash": hashlib.sha256(encoded).hexdigest(),
    }


def _safe_bundle_path(bundle_root: Path, path_text: str, field: str) -> Path:
    pure = PurePosixPath(path_text)
    _require(not pure.is_absolute(), f"{field}: absolute path is not portable: {path_text}")
    _require(".." not in pure.parts, f"{field}: path escapes bundle: {path_text}")
    expected_prefix = PurePosixPath("demo") / BUNDLE_ID
    _require(
        pure.parts[:2] == expected_prefix.parts,
        f"{field}: expected {expected_prefix.as_posix()} prefix, found {path_text}",
    )
    relative = Path(*pure.parts[2:])
    resolved = (bundle_root / relative).resolve()
    _require(
        bundle_root.resolve() in resolved.parents,
        f"{field}: path escapes bundle: {path_text}",
    )
    return resolved


def _load_manifest(bundle_root: Path) -> dict[str, Any]:
    path = bundle_root / "manifest.json"
    _require(path.is_file(), "manifest.json: missing")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise DemoVerificationError(f"manifest.json: invalid JSON: {error}") from error
    _require(isinstance(manifest, dict), "manifest.json: expected object")
    _require(manifest.get("schema_version") == 1, "manifest.schema_version: expected 1")
    _require(manifest.get("bundle_id") == BUNDLE_ID, "manifest.bundle_id: mismatch")
    _require(
        manifest.get("classification") == "live_sec_evidence",
        "manifest.classification: expected live_sec_evidence",
    )
    return manifest


def _verify_inventory(bundle_root: Path, manifest: Mapping[str, Any]) -> tuple[int, int]:
    artifacts = manifest["artifacts"]
    raw_entries = artifacts["raw"]
    parquet_entries = artifacts["parquet"]
    declared = {"README.md", "manifest.json", "active.duckdb"}
    raw_hashes: dict[str, str] = {}

    _require(len(raw_entries) == 11, f"artifacts.raw: expected 11, found {len(raw_entries)}")
    for index, entry in enumerate(raw_entries):
        path_text = str(entry["path"])
        declared.add(path_text)
        path = bundle_root / path_text
        _require(path.is_file(), f"artifacts.raw[{index}].path: missing {path_text}")
        actual_hash = _sha256(path)
        _require(
            actual_hash == entry["sha256"],
            f"artifacts.raw[{index}].sha256: expected {entry['sha256']}, found {actual_hash}",
        )
        payload = json.loads(path.read_text(encoding="utf-8"))
        validate_sec_payload(SecSource(str(entry["source"])), payload)
        raw_hashes[path_text] = actual_hash

    parquet_count = 0
    _require(len(parquet_entries) == 3, "artifacts.parquet: expected three datasets")
    for entry in parquet_entries:
        dataset = str(entry["dataset"])
        _require(dataset in DATASETS, f"artifacts.parquet: unsupported dataset {dataset}")
        files = entry["files"]
        _require(len(files) == 5, f"parquet.{dataset}.files: expected 5")
        parquet_count += len(files)
        for item in files:
            path_text = str(item["path"])
            declared.add(path_text)
            path = bundle_root / path_text
            _require(path.is_file(), f"parquet.{dataset}: missing {path_text}")
            actual_hash = _sha256(path)
            _require(
                actual_hash == item["sha256"],
                f"parquet.{dataset}.{path_text}.sha256: expected {item['sha256']}, "
                f"found {actual_hash}",
            )
        actual = logical_parquet_fingerprint(bundle_root, dataset)
        for field in ("file_count", "row_count", "logical_hash"):
            _require(
                actual[field] == entry[field],
                f"parquet.{dataset}.{field}: expected {entry[field]!r}, found {actual[field]!r}",
            )

    actual_files = {
        path.relative_to(bundle_root).as_posix()
        for path in bundle_root.rglob("*")
        if path.is_file()
    }
    _require(actual_files == declared, "artifacts: undeclared or missing files in bundle")
    _verify_parquet_lineage(bundle_root, raw_hashes)
    return len(raw_entries), parquet_count


def _verify_parquet_lineage(bundle_root: Path, raw_hashes: Mapping[str, str]) -> None:
    for dataset in DATASETS:
        pattern = (bundle_root / "parquet" / dataset / "**" / "*.parquet").as_posix()
        connection = duckdb.connect()
        try:
            rows = connection.execute(
                "select distinct source_snapshot, source_content_hash from read_parquet(?)",
                [pattern],
            ).fetchall()
        finally:
            connection.close()
        for path_value, content_hash in rows:
            path_text = str(path_value)
            resolved = _safe_bundle_path(
                bundle_root, path_text, f"parquet.{dataset}.source_snapshot"
            )
            relative = resolved.relative_to(bundle_root).as_posix()
            _require(resolved.is_file(), f"parquet.{dataset}.source_snapshot: missing {relative}")
            _require(relative in raw_hashes, f"parquet.{dataset}: undeclared raw source {relative}")
            _require(
                raw_hashes[relative] == str(content_hash),
                f"parquet.{dataset}.source_content_hash: mismatch for {relative}",
            )


def _verify_warehouse(bundle_root: Path, manifest: Mapping[str, Any]) -> None:
    path = bundle_root / "active.duckdb"
    declared = manifest["publication"]["portable_demo"]
    actual_hash = _sha256(path)
    _require(actual_hash == declared["file_sha256"], "portable_demo.file_sha256: mismatch")
    SnapshotDatabase(path).check_readiness()
    _require(
        business_checksum(path) == declared["business_checksum"],
        "portable_demo.business_checksum: mismatch",
    )
    connection = duckdb.connect(path.as_posix(), read_only=True)
    try:
        publication = connection.execute(
            "select run_id, build_hash, business_checksum, published_at "
            "from governance.snapshot_publication"
        ).fetchone()
        _require(publication is not None, "portable_demo.publication: missing")
        publication = cast(tuple[object, ...], publication)
        actual_publication = {
            "run_id": str(publication[0]),
            "build_hash": str(publication[1]),
            "business_checksum": str(publication[2]),
            "published_at": _scalar(publication[3]),
        }
        for field in ("run_id", "build_hash", "business_checksum", "published_at"):
            _require(
                actual_publication[field] == declared[field],
                f"portable_demo.{field}: expected {declared[field]!r}, "
                f"found {actual_publication[field]!r}",
            )
        warehouse = manifest["warehouse"]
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
        _require(companies == warehouse["companies"] == EXPECTED_COMPANIES, "companies: mismatch")
        _require(metrics == warehouse["metrics"] == EXPECTED_METRICS, "metrics: mismatch")
        for relation, grain in GRAIN_KEYS.items():
            count = _count(connection, f"select count(*) from marts.{relation}")
            duplicates = _count(
                connection,
                f"select count(*) from (select {grain} from marts.{relation} "
                f"group by 1 having count(*) > 1)",
            )
            _require(count == warehouse["mart_row_counts"][relation], f"{relation}.row_count")
            _require(
                duplicates == warehouse["duplicate_grain_counts"][relation],
                f"{relation}.duplicate_grain_count",
            )
        lineage = connection.execute(
            "select distinct source_snapshot from marts.mart_metric_lineage"
        ).fetchall()
        for row in lineage:
            _safe_bundle_path(bundle_root, str(row[0]), "mart_metric_lineage.source_snapshot")
        views = connection.execute(
            "select schema_name || '.' || view_name from duckdb_views() "
            "where not internal order by 1"
        ).fetchall()
        _require(not views, f"portable_demo: build-time views remain: {views}")
    finally:
        connection.close()


def _verify_api(bundle_root: Path, manifest: Mapping[str, Any]) -> None:
    with TestClient(create_app(bundle_root / "active.duckdb")) as client:
        health = client.get("/health")
        companies = client.get("/api/companies")
        comparison = client.get("/api/comparison", params={"period": "annual", "fiscal_year": 2025})
        metric = client.get(
            "/api/companies/MSFT/metrics",
            params={"metric": "revenue", "period": "annual"},
        )
        quality = client.get("/api/data-health")
    for name, response in (
        ("health", health),
        ("companies", companies),
        ("comparison", comparison),
        ("metric", metric),
        ("data_health", quality),
    ):
        _require(response.status_code == 200, f"api.{name}: status {response.status_code}")
    _require(companies.json()["meta"]["count"] == 5, "api.companies: expected five")
    representative = manifest["representative_observation"]
    row = next(
        (
            item
            for item in metric.json()["data"]
            if item["fiscal_year"] == representative["fiscal_year"]
            and item["fiscal_period"] == representative["fiscal_period"]
        ),
        None,
    )
    _require(row is not None, "api.representative_observation: missing")
    row = cast(dict[str, Any], row)
    for field in (
        "ticker",
        "metric",
        "value",
        "fiscal_year",
        "fiscal_period",
        "accession_number",
        "sec_filing_url",
        "value_source",
        "derivation_method",
    ):
        _require(
            row[field] == representative[field],
            f"api.representative_observation.{field}: mismatch",
        )


def verify_bundle(bundle_root: Path = DEFAULT_DEMO_ROOT) -> dict[str, object]:
    """Verify all committed evidence and return a compact success summary."""

    root = bundle_root.resolve()
    manifest = _load_manifest(root)
    raw_count, parquet_count = _verify_inventory(root, manifest)
    _verify_warehouse(root, manifest)
    _verify_api(root, manifest)
    return {
        "bundle_id": manifest["bundle_id"],
        "raw_file_count": raw_count,
        "parquet_file_count": parquet_count,
        "companies": manifest["warehouse"]["companies"],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", nargs="?", type=Path, default=DEFAULT_DEMO_ROOT)
    args = parser.parse_args(argv)
    try:
        result = verify_bundle(args.bundle)
    except (DemoVerificationError, KeyError, TypeError, ValueError, duckdb.Error) as error:
        print(f"Live demo verification failed: {error}")
        return 1
    companies = result["companies"]
    if not isinstance(companies, list):
        print("Live demo verification failed: companies summary is not a list")
        return 1
    print(
        f"Verified {result['bundle_id']}: {result['raw_file_count']} raw files, "
        f"{result['parquet_file_count']} Parquet files, "
        f"{len(companies)} companies."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
