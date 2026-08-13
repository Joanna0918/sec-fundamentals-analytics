"""Fixed, parameterized queries over the approved analytics tables."""

from __future__ import annotations

import re
from typing import Any

import duckdb

from api.errors import InvalidFilter, ResourceNotFound, filter_detail
from ingestion.config import APPROVED_METRICS, APPROVED_TICKERS

MAX_FISCAL_YEAR_SPAN = 20
MIN_FISCAL_YEAR = 1900
MAX_FISCAL_YEAR = 2100
MAX_FILINGS = 100

ALLOWED_RELATIONS = frozenset(
    {
        "core.dim_company",
        "core.dim_metric",
        "core.fct_filing",
        "governance.snapshot_publication",
        "marts.mart_company_annual",
        "marts.mart_company_quarterly",
        "marts.mart_data_quality",
        "marts.mart_metric_lineage",
    }
)

COMPANIES_SQL = """
select
    company_ticker as ticker,
    company_name as name,
    company_cik as cik,
    exchange,
    fiscal_year_end
from core.dim_company
order by company_ticker
"""

COMPANY_SQL = """
select
    company_ticker as ticker,
    company_name as name,
    company_cik as cik,
    exchange,
    fiscal_year_end
from core.dim_company
where company_ticker = ?
"""

METADATA_SQL = """
select
    metric_id,
    metric_key as metric,
    display_name,
    definition,
    expected_unit,
    display_unit,
    aggregation_behavior
from core.dim_metric
order by metric_key
"""

LATEST_ANNUAL_SQL = """
select
    fiscal_year,
    cast(period_start_date as date) as period_start_date,
    period_end_date,
    revenue_yoy_growth,
    gross_margin,
    operating_margin,
    research_and_development_ratio,
    free_cash_flow_margin,
    data_freshness_at as freshness_at
from marts.mart_company_annual
where company_ticker = ?
order by fiscal_year desc
limit 1
"""

SUMMARY_METRICS_SQL = """
with selected_period as (
    select company_key, company_ticker, fiscal_year, period_start_date, period_end_date
    from marts.mart_company_annual
    where company_ticker = ? and fiscal_year = ?
)
select
    period.company_ticker as ticker,
    metric.metric_key as metric,
    metric.display_name,
    metric.definition,
    lineage.metric_value as value,
    metric.expected_unit as unit,
    metric.display_unit,
    period.fiscal_year,
    'FY' as fiscal_period,
    null::integer as fiscal_quarter,
    cast(period.period_start_date as date) as period_start_date,
    period.period_end_date,
    lineage.filed_date as filing_date,
    lineage.accession_number,
    filing.company_cik,
    filing.primary_document,
    lineage.value_source,
    lineage.derivation_method,
    lineage.accepted_at as freshness_at,
    quality.coverage_status,
    quality.validation_status
from selected_period as period
cross join core.dim_metric as metric
left join marts.mart_metric_lineage as lineage
    on period.company_key = lineage.company_key
    and period.fiscal_year = lineage.fiscal_year
    and lineage.fiscal_period = 'FY'
    and metric.metric_id = lineage.metric_id
left join core.fct_filing as filing using (filing_key)
left join marts.mart_data_quality as quality
    on period.company_key = quality.company_key
    and period.fiscal_year = quality.fiscal_year
    and metric.metric_id = quality.metric_id
order by metric.metric_key
"""

METRIC_SERIES_SQL = """
select
    lineage.company_ticker as ticker,
    lineage.metric_key as metric,
    lineage.display_name,
    lineage.metric_definition as definition,
    lineage.metric_value as value,
    lineage.unit,
    lineage.display_unit,
    lineage.fiscal_year,
    lineage.fiscal_period,
    lineage.fiscal_quarter,
    cast(lineage.period_start_date as date) as period_start_date,
    lineage.period_end_date,
    lineage.filed_date as filing_date,
    lineage.accession_number,
    filing.company_cik,
    filing.primary_document,
    lineage.value_source,
    lineage.derivation_method,
    lineage.accepted_at as freshness_at,
    quality.coverage_status,
    quality.validation_status
from marts.mart_metric_lineage as lineage
left join core.fct_filing as filing using (filing_key)
left join marts.mart_data_quality as quality
    on lineage.company_key = quality.company_key
    and lineage.metric_id = quality.metric_id
    and lineage.fiscal_year = quality.fiscal_year
where lineage.company_ticker = ?
  and (? is null or lineage.metric_key = ?)
  and (
      (? = 'annual' and lineage.fiscal_period = 'FY')
      or (? = 'quarterly' and lineage.fiscal_period in ('Q1', 'Q2', 'Q3', 'Q4'))
  )
  and (? is null or lineage.fiscal_year >= ?)
  and (? is null or lineage.fiscal_year <= ?)
order by lineage.fiscal_year, coalesce(lineage.fiscal_quarter, 0), lineage.metric_key
"""

LATEST_COMMON_ANNUAL_YEAR_SQL = """
select fiscal_year
from marts.mart_company_annual
group by fiscal_year
having count(distinct company_ticker) = ?
order by fiscal_year desc
limit 1
"""

ANNUAL_COMPARISON_SQL = """
select
    company_ticker as ticker,
    fiscal_year,
    'FY' as fiscal_period,
    period_end_date,
    revenue,
    revenue_yoy_growth,
    operating_margin,
    research_and_development_ratio,
    free_cash_flow_margin,
    data_freshness_at as freshness_at
from marts.mart_company_annual
where fiscal_year = ?
order by company_ticker
"""

LATEST_COMMON_QUARTER_SQL = """
select fiscal_year, fiscal_period
from marts.mart_company_quarterly
group by fiscal_year, fiscal_period, fiscal_quarter
having count(distinct company_ticker) = ?
order by fiscal_year desc, fiscal_quarter desc
limit 1
"""

QUARTERLY_COMPARISON_SQL = """
select
    company_ticker as ticker,
    fiscal_year,
    fiscal_period,
    period_end_date,
    revenue,
    revenue_yoy_growth,
    operating_margin,
    research_and_development_ratio,
    free_cash_flow_margin,
    data_freshness_at as freshness_at
from marts.mart_company_quarterly
where fiscal_year = ? and fiscal_period = ?
order by company_ticker
"""

FILINGS_SQL = """
select
    company_ticker as ticker,
    company_cik as cik,
    accession_number,
    form,
    filed_date,
    accepted_at,
    report_date,
    primary_document,
    is_amendment
from core.fct_filing
where company_ticker = ?
  and (? is null or extract(year from report_date) >= ?)
  and (? is null or extract(year from report_date) <= ?)
order by filed_date desc, accession_number desc
limit ?
"""

PUBLICATION_SQL = """
select run_id, build_hash, business_checksum, published_at
from governance.snapshot_publication
order by published_at desc
limit 1
"""

DATA_QUALITY_SQL = """
select
    company_ticker as ticker,
    metric_key as metric,
    fiscal_year,
    coverage_status,
    latest_annual_value,
    value_source,
    accession_number,
    latest_filing_date,
    data_freshness_at as freshness_at,
    freshness_status,
    rejected_candidate_count,
    normalization_rejection_count,
    conflicting_fact_count,
    derived_quarter_count,
    validation_status,
    dbt_validation_status
from marts.mart_data_quality
where (? is null or company_ticker = ?)
  and (? is null or metric_key = ?)
order by company_ticker, metric_key
"""

ALL_QUERY_SQL = (
    COMPANIES_SQL,
    COMPANY_SQL,
    METADATA_SQL,
    LATEST_ANNUAL_SQL,
    SUMMARY_METRICS_SQL,
    METRIC_SERIES_SQL,
    LATEST_COMMON_ANNUAL_YEAR_SQL,
    ANNUAL_COMPARISON_SQL,
    LATEST_COMMON_QUARTER_SQL,
    QUARTERLY_COMPARISON_SQL,
    FILINGS_SQL,
    PUBLICATION_SQL,
    DATA_QUALITY_SQL,
)


def _rows(
    connection: duckdb.DuckDBPyConnection, sql: str, parameters: list[Any]
) -> list[dict[str, Any]]:
    cursor = connection.execute(sql, parameters)
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]


def _row(
    connection: duckdb.DuckDBPyConnection, sql: str, parameters: list[Any]
) -> dict[str, Any] | None:
    rows = _rows(connection, sql, parameters)
    return rows[0] if rows else None


def normalize_ticker(ticker: str) -> str:
    normalized = ticker.strip().upper()
    if normalized not in APPROVED_TICKERS:
        raise ResourceNotFound(f"Unknown company ticker: {normalized or ticker}")
    return normalized


def normalize_metric(metric: str | None) -> str | None:
    if metric is None:
        return None
    normalized = metric.strip().lower()
    if normalized not in APPROVED_METRICS:
        raise ResourceNotFound(f"Unknown metric: {normalized or metric}")
    return normalized


def validate_year_range(start_year: int | None, end_year: int | None) -> None:
    for field, value in (("start_year", start_year), ("end_year", end_year)):
        if value is not None and not MIN_FISCAL_YEAR <= value <= MAX_FISCAL_YEAR:
            raise InvalidFilter(
                details=filter_detail(
                    field, f"must be between {MIN_FISCAL_YEAR} and {MAX_FISCAL_YEAR}"
                )
            )
    if start_year is not None and end_year is not None:
        if start_year > end_year:
            raise InvalidFilter(details=filter_detail("start_year", "must not exceed end_year"))
        if end_year - start_year + 1 > MAX_FISCAL_YEAR_SPAN:
            raise InvalidFilter(
                details=filter_detail(
                    "end_year", f"range must span at most {MAX_FISCAL_YEAR_SPAN} fiscal years"
                )
            )


def sec_filing_url(cik: str, accession_number: str, primary_document: str) -> str:
    if not cik.isdigit():
        raise InvalidFilter("Stored filing metadata is invalid.")
    accession = accession_number.replace("-", "")
    if not accession.isdigit() or not re.fullmatch(r"[A-Za-z0-9._-]+", primary_document):
        raise InvalidFilter("Stored filing metadata is invalid.")
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession}/{primary_document}"


def _add_filing_url(row: dict[str, Any]) -> dict[str, Any]:
    cik = row.pop("company_cik", None)
    document = row.pop("primary_document", None)
    accession = row.get("accession_number")
    row["sec_filing_url"] = (
        sec_filing_url(str(cik), str(accession), str(document))
        if cik and accession and document
        else None
    )
    return row


def list_companies(connection: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    return _rows(connection, COMPANIES_SQL, [])


def get_company(connection: duckdb.DuckDBPyConnection, ticker: str) -> dict[str, Any]:
    normalized = normalize_ticker(ticker)
    company = _row(connection, COMPANY_SQL, [normalized])
    if company is None:
        raise ResourceNotFound(f"Unknown company ticker: {normalized}")
    return company


def list_metric_metadata(connection: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    return _rows(connection, METADATA_SQL, [])


def get_company_summary(connection: duckdb.DuckDBPyConnection, ticker: str) -> dict[str, Any]:
    normalized = normalize_ticker(ticker)
    company = get_company(connection, normalized)
    annual = _row(connection, LATEST_ANNUAL_SQL, [normalized])
    if annual is None:
        raise ResourceNotFound(f"No annual data is available for {normalized}")
    fiscal_year = int(annual["fiscal_year"])
    metrics = [
        _add_filing_url(row)
        for row in _rows(connection, SUMMARY_METRICS_SQL, [normalized, fiscal_year])
    ]
    ratios = {
        key: annual.pop(key)
        for key in (
            "revenue_yoy_growth",
            "gross_margin",
            "operating_margin",
            "research_and_development_ratio",
            "free_cash_flow_margin",
        )
    }
    return {"company": company, "metrics": metrics, "ratios": ratios, **annual}


def list_metric_series(
    connection: duckdb.DuckDBPyConnection,
    ticker: str,
    metric: str | None,
    period: str,
    start_year: int | None,
    end_year: int | None,
) -> list[dict[str, Any]]:
    normalized_ticker = normalize_ticker(ticker)
    normalized_metric = normalize_metric(metric)
    validate_year_range(start_year, end_year)
    parameters: list[Any] = [
        normalized_ticker,
        normalized_metric,
        normalized_metric,
        period,
        period,
        start_year,
        start_year,
        end_year,
        end_year,
    ]
    return [_add_filing_url(row) for row in _rows(connection, METRIC_SERIES_SQL, parameters)]


def comparison(
    connection: duckdb.DuckDBPyConnection,
    period: str,
    fiscal_year: int | None,
    fiscal_quarter: int | None,
) -> tuple[list[dict[str, Any]], dict[str, str | int]]:
    company_count = len(APPROVED_TICKERS)
    if fiscal_year is not None:
        validate_year_range(fiscal_year, fiscal_year)
    if period == "annual":
        if fiscal_quarter is not None:
            raise InvalidFilter(
                details=filter_detail("fiscal_quarter", "is only valid for quarterly comparisons")
            )
        selected_year = fiscal_year
        if selected_year is None:
            row = _row(connection, LATEST_COMMON_ANNUAL_YEAR_SQL, [company_count])
            if row is None:
                return [], {"period": "annual"}
            selected_year = int(row["fiscal_year"])
        rows = _rows(connection, ANNUAL_COMPARISON_SQL, [selected_year])
        return rows, {"period": "annual", "fiscal_year": selected_year}

    if fiscal_quarter is not None and fiscal_quarter not in {1, 2, 3, 4}:
        raise InvalidFilter(details=filter_detail("fiscal_quarter", "must be between 1 and 4"))
    if (fiscal_year is None) != (fiscal_quarter is None):
        raise InvalidFilter(
            details=filter_detail(
                "fiscal_year", "fiscal_year and fiscal_quarter must be supplied together"
            )
        )
    selected_year = fiscal_year
    selected_period = f"Q{fiscal_quarter}" if fiscal_quarter else None
    if selected_year is None:
        row = _row(connection, LATEST_COMMON_QUARTER_SQL, [company_count])
        if row is None:
            return [], {"period": "quarterly"}
        selected_year = int(row["fiscal_year"])
        selected_period = str(row["fiscal_period"])
    rows = _rows(connection, QUARTERLY_COMPARISON_SQL, [selected_year, selected_period])
    return rows, {
        "period": "quarterly",
        "fiscal_year": selected_year,
        "fiscal_period": str(selected_period),
    }


def list_filings(
    connection: duckdb.DuckDBPyConnection,
    ticker: str,
    start_year: int | None,
    end_year: int | None,
    limit: int,
) -> list[dict[str, Any]]:
    normalized = normalize_ticker(ticker)
    validate_year_range(start_year, end_year)
    if not 1 <= limit <= MAX_FILINGS:
        raise InvalidFilter(details=filter_detail("limit", f"must be between 1 and {MAX_FILINGS}"))
    rows = _rows(
        connection,
        FILINGS_SQL,
        [normalized, start_year, start_year, end_year, end_year, limit],
    )
    for row in rows:
        row["sec_filing_url"] = sec_filing_url(
            str(row["cik"]), str(row["accession_number"]), str(row["primary_document"])
        )
    return rows


def get_publication(connection: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    publication = _row(connection, PUBLICATION_SQL, [])
    if publication is None:
        raise ResourceNotFound("No published snapshot metadata is available.")
    return publication


def get_data_health(
    connection: duckdb.DuckDBPyConnection,
    ticker: str | None,
    metric: str | None,
) -> dict[str, Any]:
    normalized_ticker = normalize_ticker(ticker) if ticker is not None else None
    normalized_metric = normalize_metric(metric)
    quality = _rows(
        connection,
        DATA_QUALITY_SQL,
        [normalized_ticker, normalized_ticker, normalized_metric, normalized_metric],
    )
    return {"publication": get_publication(connection), "quality": quality}


def referenced_relations(sql: str) -> set[str]:
    """Return schema-qualified relations referenced by fixed SQL for contract auditing."""

    return set(re.findall(r"\b(?:from|join)\s+([a-z_]+\.[a-z_]+)", sql, flags=re.IGNORECASE))
