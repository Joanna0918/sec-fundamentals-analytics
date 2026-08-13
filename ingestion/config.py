"""Load and validate version-controlled analytics governance configuration."""

from __future__ import annotations

import csv
from collections.abc import Iterable
from pathlib import Path

import yaml

from ingestion.schemas import (
    AggregationBehavior,
    CompanyConfig,
    CompanyConfigDocument,
    GovernedConfig,
    MetricDefinition,
    MetricMapping,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_COMPANIES_PATH = PROJECT_ROOT / "config" / "companies.yml"
DEFAULT_METRICS_PATH = PROJECT_ROOT / "warehouse" / "seeds" / "dim_metric_seed.csv"
DEFAULT_MAPPINGS_PATH = PROJECT_ROOT / "warehouse" / "seeds" / "metric_mapping_seed.csv"

APPROVED_TICKERS = frozenset({"MSFT", "AAPL", "GOOGL", "AMZN", "META"})
APPROVED_METRICS = frozenset(
    {
        "revenue",
        "gross_profit",
        "operating_income",
        "net_income",
        "research_and_development_expense",
        "operating_cash_flow",
        "capital_expenditures",
        "free_cash_flow",
    }
)


def _read_csv(path: Path) -> list[dict[str, str]]:
    """Read a UTF-8 dbt seed and fail clearly when it has no header."""

    with path.open(newline="", encoding="utf-8") as source:
        reader = csv.DictReader(source)
        if reader.fieldnames is None:
            raise ValueError(f"CSV file has no header: {path}")
        return [dict(row) for row in reader]


def _duplicates(values: Iterable[str]) -> set[str]:
    """Return values appearing more than once."""

    seen: set[str] = set()
    duplicates: set[str] = set()
    for value in values:
        if value in seen:
            duplicates.add(value)
        seen.add(value)
    return duplicates


def _load_companies(path: Path) -> tuple[CompanyConfig, ...]:
    document = CompanyConfigDocument.model_validate(
        yaml.safe_load(path.read_text(encoding="utf-8"))
    )
    companies = document.companies

    duplicate_tickers = _duplicates(company.ticker for company in companies)
    if duplicate_tickers:
        raise ValueError(f"duplicate company ticker: {', '.join(sorted(duplicate_tickers))}")

    duplicate_ciks = _duplicates(company.cik for company in companies)
    if duplicate_ciks:
        raise ValueError(f"duplicate company cik: {', '.join(sorted(duplicate_ciks))}")

    actual_tickers = {company.ticker for company in companies}
    if actual_tickers != APPROVED_TICKERS:
        raise ValueError(
            "company universe must contain exactly: " + ", ".join(sorted(APPROVED_TICKERS))
        )
    return companies


def _load_metrics(path: Path) -> tuple[MetricDefinition, ...]:
    metrics = tuple(MetricDefinition.model_validate(row) for row in _read_csv(path))

    duplicate_keys = _duplicates(metric.metric_key for metric in metrics)
    if duplicate_keys:
        raise ValueError(f"duplicate metric key: {', '.join(sorted(duplicate_keys))}")

    actual_metrics = {metric.metric_key for metric in metrics}
    if actual_metrics != APPROVED_METRICS:
        raise ValueError(
            "metric universe must contain exactly: " + ", ".join(sorted(APPROVED_METRICS))
        )
    return metrics


def _load_mappings(path: Path) -> tuple[MetricMapping, ...]:
    return tuple(MetricMapping.model_validate(row) for row in _read_csv(path))


def _validate_mappings(
    companies: tuple[CompanyConfig, ...],
    metrics: tuple[MetricDefinition, ...],
    mappings: tuple[MetricMapping, ...],
) -> None:
    companies_by_ticker = {company.ticker: company for company in companies}
    metrics_by_key = {metric.metric_key: metric for metric in metrics}
    priority_keys: set[tuple[str, str, int]] = set()

    for mapping in mappings:
        if mapping.company_ticker not in companies_by_ticker:
            raise ValueError(f"unknown company in metric mapping: {mapping.company_ticker}")
        if mapping.metric_key not in metrics_by_key:
            raise ValueError(f"unknown metric in metric mapping: {mapping.metric_key}")

        metric = metrics_by_key[mapping.metric_key]
        if mapping.unit != metric.expected_unit:
            raise ValueError(
                "incompatible unit for "
                f"{mapping.company_ticker}/{mapping.metric_key}: "
                f"expected {metric.expected_unit}, received {mapping.unit}"
            )
        if metric.aggregation_behavior is AggregationBehavior.DERIVED_DIFFERENCE:
            raise ValueError(f"derived metric must not have a source mapping: {mapping.metric_key}")

        priority_key = (mapping.company_ticker, mapping.metric_key, mapping.priority)
        if priority_key in priority_keys:
            raise ValueError(
                "duplicate mapping priority for "
                f"{mapping.company_ticker}/{mapping.metric_key}: {mapping.priority}"
            )
        priority_keys.add(priority_key)


def load_governed_config(
    *,
    companies_path: Path = DEFAULT_COMPANIES_PATH,
    metrics_path: Path = DEFAULT_METRICS_PATH,
    mappings_path: Path = DEFAULT_MAPPINGS_PATH,
) -> GovernedConfig:
    """Load all governed configuration and validate cross-file invariants."""

    companies = _load_companies(companies_path)
    metrics = _load_metrics(metrics_path)
    mappings = _load_mappings(mappings_path)
    _validate_mappings(companies, metrics, mappings)
    return GovernedConfig(companies=companies, metrics=metrics, mappings=mappings)
