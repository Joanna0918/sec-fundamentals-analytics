"""Read-only DuckDB lifecycle and snapshot compatibility checks."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import duckdb

from api.errors import SnapshotIncompatible, SnapshotUnavailable

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SNAPSHOT_PATH = PROJECT_ROOT / "data" / "warehouse" / "active.duckdb"

REQUIRED_TABLES = frozenset(
    {
        ("core", "dim_company"),
        ("core", "dim_metric"),
        ("core", "fct_filing"),
        ("governance", "snapshot_publication"),
        ("marts", "mart_company_annual"),
        ("marts", "mart_company_quarterly"),
        ("marts", "mart_data_quality"),
        ("marts", "mart_metric_lineage"),
    }
)
REQUIRED_PHYSICAL_MARTS = frozenset(table for schema, table in REQUIRED_TABLES if schema == "marts")
REQUIRED_COLUMNS = {
    ("core", "dim_company"): {
        "company_cik",
        "company_ticker",
        "company_name",
        "exchange",
        "fiscal_year_end",
    },
    ("core", "dim_metric"): {
        "metric_id",
        "metric_key",
        "display_name",
        "definition",
        "expected_unit",
        "display_unit",
        "aggregation_behavior",
    },
    ("core", "fct_filing"): {
        "filing_key",
        "company_cik",
        "company_ticker",
        "accession_number",
        "form",
        "filed_date",
        "accepted_at",
        "report_date",
        "primary_document",
        "is_amendment",
    },
    ("governance", "snapshot_publication"): {
        "run_id",
        "build_hash",
        "business_checksum",
        "published_at",
    },
    ("marts", "mart_company_annual"): {
        "company_key",
        "company_ticker",
        "fiscal_year",
        "period_start_date",
        "period_end_date",
        "revenue",
        "revenue_yoy_growth",
        "gross_margin",
        "operating_margin",
        "research_and_development_ratio",
        "free_cash_flow_margin",
        "data_freshness_at",
    },
    ("marts", "mart_company_quarterly"): {
        "company_ticker",
        "fiscal_year",
        "fiscal_period",
        "fiscal_quarter",
        "period_end_date",
        "revenue",
        "revenue_yoy_growth",
        "operating_margin",
        "research_and_development_ratio",
        "free_cash_flow_margin",
        "data_freshness_at",
    },
    ("marts", "mart_data_quality"): {
        "company_key",
        "company_ticker",
        "metric_id",
        "metric_key",
        "fiscal_year",
        "coverage_status",
        "latest_annual_value",
        "value_source",
        "accession_number",
        "latest_filing_date",
        "data_freshness_at",
        "freshness_status",
        "rejected_candidate_count",
        "normalization_rejection_count",
        "conflicting_fact_count",
        "derived_quarter_count",
        "validation_status",
        "dbt_validation_status",
    },
    ("marts", "mart_metric_lineage"): {
        "filing_key",
        "company_key",
        "company_ticker",
        "metric_id",
        "metric_key",
        "display_name",
        "metric_definition",
        "metric_value",
        "unit",
        "display_unit",
        "fiscal_year",
        "fiscal_period",
        "fiscal_quarter",
        "period_start_date",
        "period_end_date",
        "filed_date",
        "accession_number",
        "value_source",
        "derivation_method",
        "accepted_at",
    },
}


class SnapshotDatabase:
    """Open and validate one published DuckDB snapshot without writing it."""

    def __init__(self, path: Path) -> None:
        self.path = path.resolve()

    @classmethod
    def from_environment(cls) -> SnapshotDatabase:
        configured = os.environ.get("API_DUCKDB_PATH")
        return cls(Path(configured) if configured else DEFAULT_SNAPSHOT_PATH)

    def _open(self) -> duckdb.DuckDBPyConnection:
        if not self.path.is_file():
            raise SnapshotUnavailable()
        try:
            return duckdb.connect(self.path.as_posix(), read_only=True)
        except duckdb.Error as error:
            raise SnapshotUnavailable() from error

    @staticmethod
    def _validate(connection: duckdb.DuckDBPyConnection) -> None:
        rows = connection.execute(
            """
            select table_schema, table_name, table_type
            from information_schema.tables
            where table_schema in ('core', 'governance', 'marts')
            """
        ).fetchall()
        available = {(str(schema), str(table)) for schema, table, _table_type in rows}
        missing = REQUIRED_TABLES - available
        physical_marts = {
            str(table)
            for schema, table, table_type in rows
            if schema == "marts" and table_type == "BASE TABLE"
        }
        column_rows = connection.execute(
            """
            select table_schema, table_name, column_name
            from information_schema.columns
            where table_schema in ('core', 'governance', 'marts')
            """
        ).fetchall()
        available_columns: dict[tuple[str, str], set[str]] = {}
        for schema, table, column in column_rows:
            available_columns.setdefault((str(schema), str(table)), set()).add(str(column))
        missing_columns = any(
            not required <= available_columns.get(relation, set())
            for relation, required in REQUIRED_COLUMNS.items()
        )
        if missing or missing_columns or not physical_marts >= REQUIRED_PHYSICAL_MARTS:
            raise SnapshotIncompatible()

    @contextmanager
    def connection(self) -> Iterator[duckdb.DuckDBPyConnection]:
        connection = self._open()
        try:
            self._validate(connection)
            yield connection
        finally:
            connection.close()

    def check_readiness(self) -> None:
        with self.connection() as connection:
            connection.execute("select 1").fetchone()
