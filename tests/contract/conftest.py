"""Deterministic, network-free API snapshot fixtures."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import duckdb
import pytest
from fastapi.testclient import TestClient

from api.app import create_app

COMPANIES = (
    ("company-aapl", "0000320193", "AAPL", "Apple Inc.", "Nasdaq", "09-30"),
    ("company-amzn", "0001018724", "AMZN", "Amazon.com, Inc.", "Nasdaq", "12-31"),
    ("company-googl", "0001652044", "GOOGL", "Alphabet Inc.", "Nasdaq", "12-31"),
    ("company-meta", "0001326801", "META", "Meta Platforms, Inc.", "Nasdaq", "12-31"),
    ("company-msft", "0000789019", "MSFT", "Microsoft Corporation", "Nasdaq", "06-30"),
)

METRICS = (
    ("metric-capex", "capital_expenditures", "Capital expenditures"),
    ("metric-fcf", "free_cash_flow", "Free cash flow"),
    ("metric-gross", "gross_profit", "Gross profit"),
    ("metric-net", "net_income", "Net income"),
    ("metric-ocf", "operating_cash_flow", "Operating cash flow"),
    ("metric-op", "operating_income", "Operating income"),
    ("metric-rd", "research_and_development_expense", "R&D expense"),
    ("metric-revenue", "revenue", "Revenue"),
)


def _create_tables(connection: duckdb.DuckDBPyConnection) -> None:
    connection.execute("create schema core")
    connection.execute("create schema governance")
    connection.execute("create schema marts")
    connection.execute(
        """
        create table core.dim_company (
            company_key varchar, company_cik varchar, company_ticker varchar,
            company_name varchar, exchange varchar, fiscal_year_end varchar
        )
        """
    )
    connection.execute(
        """
        create table core.dim_metric (
            metric_id varchar, metric_key varchar, display_name varchar,
            definition varchar, expected_unit varchar, display_unit varchar,
            aggregation_behavior varchar
        )
        """
    )
    connection.execute(
        """
        create table core.fct_filing (
            filing_key varchar, company_key varchar, company_cik varchar,
            company_ticker varchar, accession_number varchar, form varchar,
            filed_date date, accepted_at timestamptz, report_date date,
            primary_document varchar, is_amendment boolean
        )
        """
    )
    connection.execute(
        """
        create table governance.snapshot_publication (
            run_id varchar, build_hash varchar, business_checksum varchar,
            published_at timestamp
        )
        """
    )
    mart_period_columns = """
        company_key varchar, company_ticker varchar, fiscal_year integer,
        fiscal_period varchar, fiscal_quarter integer, period_start_date timestamp,
        period_end_date date, revenue decimal(38,9), revenue_yoy_growth double,
        gross_margin double, operating_margin double, research_and_development_ratio double,
        free_cash_flow_margin double, data_freshness_at timestamptz
    """
    connection.execute(f"create table marts.mart_company_annual ({mart_period_columns})")
    connection.execute(f"create table marts.mart_company_quarterly ({mart_period_columns})")
    connection.execute(
        """
        create table marts.mart_metric_lineage (
            filing_key varchar, company_key varchar, company_ticker varchar,
            metric_id varchar, metric_key varchar, display_name varchar,
            metric_definition varchar, metric_value decimal(38,9), unit varchar,
            display_unit varchar, fiscal_year integer, fiscal_period varchar,
            fiscal_quarter integer, period_start_date timestamp, period_end_date date,
            filed_date date, accession_number varchar, value_source varchar,
            derivation_method varchar, accepted_at timestamptz
        )
        """
    )
    connection.execute(
        """
        create table marts.mart_data_quality (
            company_key varchar, company_ticker varchar, metric_id varchar,
            metric_key varchar, fiscal_year integer, coverage_status varchar,
            latest_annual_value decimal(38,9), value_source varchar,
            accession_number varchar, latest_filing_date date,
            data_freshness_at timestamptz, freshness_status varchar,
            rejected_candidate_count bigint, normalization_rejection_count bigint,
            conflicting_fact_count bigint, derived_quarter_count bigint,
            validation_status varchar, dbt_validation_status varchar
        )
        """
    )


def _populate_tables(connection: duckdb.DuckDBPyConnection) -> None:
    connection.executemany("insert into core.dim_company values (?, ?, ?, ?, ?, ?)", COMPANIES)
    metric_rows = [
        (
            metric_id,
            metric_key,
            display_name,
            f"Fixture definition for {display_name}",
            "USD",
            "USD millions",
            "derived" if metric_key == "free_cash_flow" else "flow",
        )
        for metric_id, metric_key, display_name in METRICS
    ]
    connection.executemany("insert into core.dim_metric values (?, ?, ?, ?, ?, ?, ?)", metric_rows)
    accepted_at = datetime(2025, 8, 1, 12, tzinfo=UTC)
    connection.execute(
        "insert into governance.snapshot_publication values (?, ?, ?, ?)",
        ["fixture-run", "build-hash", "business-checksum", accepted_at],
    )
    filings = [
        (
            "filing-msft-2025",
            "company-msft",
            "0000789019",
            "MSFT",
            "0000789019-25-000010",
            "10-K",
            date(2025, 7, 31),
            accepted_at,
            date(2025, 6, 30),
            "msft-20250630.htm",
            False,
        ),
        (
            "filing-aapl-2025",
            "company-aapl",
            "0000320193",
            "AAPL",
            "0000320193-25-000079",
            "10-K",
            date(2025, 10, 31),
            accepted_at,
            date(2025, 9, 27),
            "aapl-20250927.htm",
            False,
        ),
    ]
    connection.executemany(
        "insert into core.fct_filing values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", filings
    )

    annual_rows = []
    quarterly_rows = []
    for index, (company_key, _cik, ticker, _name, _exchange, _fye) in enumerate(COMPANIES, 1):
        revenue = Decimal(index * 100_000_000_000)
        annual_rows.append(
            (
                company_key,
                ticker,
                2025,
                "FY",
                None,
                datetime(2024, 7, 1),
                date(2025, 6, 30),
                revenue,
                0.1,
                0.6,
                0.25,
                0.12,
                0.2,
                accepted_at,
            )
        )
        quarterly_rows.append(
            (
                company_key,
                ticker,
                2025,
                "Q1",
                1,
                datetime(2024, 7, 1),
                date(2024, 9, 30),
                revenue / 4,
                0.08,
                0.6,
                0.24,
                0.11,
                0.19,
                accepted_at,
            )
        )
    placeholders = ", ".join("?" for _ in range(14))
    connection.executemany(
        f"insert into marts.mart_company_annual values ({placeholders})", annual_rows
    )
    connection.executemany(
        f"insert into marts.mart_company_quarterly values ({placeholders})",
        quarterly_rows,
    )

    lineage_rows = [
        (
            "filing-msft-2025",
            "company-msft",
            "MSFT",
            "metric-revenue",
            "revenue",
            "Revenue",
            "Fixture definition for Revenue",
            Decimal("500000000000"),
            "USD",
            "USD millions",
            2025,
            "FY",
            None,
            datetime(2024, 7, 1),
            date(2025, 6, 30),
            date(2025, 7, 31),
            "0000789019-25-000010",
            "direct",
            None,
            accepted_at,
        ),
        (
            "filing-msft-2025",
            "company-msft",
            "MSFT",
            "metric-fcf",
            "free_cash_flow",
            "Free cash flow",
            "Fixture definition for Free cash flow",
            Decimal("100000000000"),
            "USD",
            "USD millions",
            2025,
            "FY",
            None,
            datetime(2024, 7, 1),
            date(2025, 6, 30),
            date(2025, 7, 31),
            "0000789019-25-000010",
            "derived",
            "operating_cash_flow_plus_capital_expenditures",
            accepted_at,
        ),
        (
            "filing-msft-2025",
            "company-msft",
            "MSFT",
            "metric-revenue",
            "revenue",
            "Revenue",
            "Fixture definition for Revenue",
            Decimal("125000000000"),
            "USD",
            "USD millions",
            2025,
            "Q1",
            1,
            datetime(2024, 7, 1),
            date(2024, 9, 30),
            date(2025, 7, 31),
            "0000789019-25-000010",
            "direct",
            None,
            accepted_at,
        ),
    ]
    lineage_placeholders = ", ".join("?" for _ in range(20))
    connection.executemany(
        f"insert into marts.mart_metric_lineage values ({lineage_placeholders})",
        lineage_rows,
    )

    quality_rows = []
    for company_key, _cik, ticker, _name, _exchange, _fye in COMPANIES:
        for metric_id, metric_key, _display_name in METRICS:
            available = ticker == "MSFT" and metric_key in {"revenue", "free_cash_flow"}
            quality_rows.append(
                (
                    company_key,
                    ticker,
                    metric_id,
                    metric_key,
                    2025,
                    "available" if available else "missing",
                    Decimal("500000000000") if available else None,
                    "direct" if metric_key == "revenue" and available else None,
                    "0000789019-25-000010" if available else None,
                    date(2025, 7, 31) if available else None,
                    accepted_at if available else None,
                    "available" if available else "unavailable",
                    0,
                    0,
                    0,
                    1 if metric_key == "free_cash_flow" and available else 0,
                    "pass" if available else "warning",
                    "validated_by_dbt_build",
                )
            )
    quality_placeholders = ", ".join("?" for _ in range(18))
    connection.executemany(
        f"insert into marts.mart_data_quality values ({quality_placeholders})",
        quality_rows,
    )


@pytest.fixture
def snapshot_path(tmp_path: Path) -> Path:
    path = tmp_path / "fixture.duckdb"
    connection = duckdb.connect(path.as_posix())
    try:
        _create_tables(connection)
        _populate_tables(connection)
    finally:
        connection.close()
    return path


@pytest.fixture
def client(snapshot_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(snapshot_path)) as test_client:
        yield test_client
