"""Tests for the governed company, metric, and concept configuration."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from ingestion.config import load_governed_config

PROJECT_ROOT = Path(__file__).resolve().parents[2]
COMPANIES_PATH = PROJECT_ROOT / "config" / "companies.yml"
METRICS_PATH = PROJECT_ROOT / "warehouse" / "seeds" / "dim_metric_seed.csv"
MAPPINGS_PATH = PROJECT_ROOT / "warehouse" / "seeds" / "metric_mapping_seed.csv"


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as source:
        return list(csv.DictReader(source))


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    assert rows
    with path.open("w", newline="", encoding="utf-8") as destination:
        writer = csv.DictWriter(destination, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def _copy_config(tmp_path: Path) -> tuple[Path, Path, Path]:
    companies_path = tmp_path / "companies.yml"
    metrics_path = tmp_path / "metrics.csv"
    mappings_path = tmp_path / "mappings.csv"
    companies_path.write_text(COMPANIES_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    metrics_path.write_text(METRICS_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    mappings_path.write_text(MAPPINGS_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    return companies_path, metrics_path, mappings_path


def test_loads_exact_approved_universe() -> None:
    config = load_governed_config()

    assert {company.ticker for company in config.companies} == {
        "AAPL",
        "AMZN",
        "GOOGL",
        "META",
        "MSFT",
    }
    assert {company.cik for company in config.companies} == {
        "0000320193",
        "0000789019",
        "0001018724",
        "0001326801",
        "0001652044",
    }
    assert len(config.companies) == 5
    assert len(config.metrics) == 8
    assert config.metric_by_key["free_cash_flow"].aggregation_behavior == "derived_difference"
    assert not any(mapping.metric_key == "free_cash_flow" for mapping in config.mappings)


@pytest.mark.parametrize("duplicate_field", ["ticker", "cik"])
def test_rejects_duplicate_company_identifiers(tmp_path: Path, duplicate_field: str) -> None:
    companies_path, metrics_path, mappings_path = _copy_config(tmp_path)
    document = yaml.safe_load(companies_path.read_text(encoding="utf-8"))
    document["companies"][1][duplicate_field] = document["companies"][0][duplicate_field]
    companies_path.write_text(yaml.safe_dump(document), encoding="utf-8")

    with pytest.raises(ValueError, match=f"duplicate company {duplicate_field}"):
        load_governed_config(
            companies_path=companies_path,
            metrics_path=metrics_path,
            mappings_path=mappings_path,
        )


def test_rejects_invalid_cik_format(tmp_path: Path) -> None:
    companies_path, metrics_path, mappings_path = _copy_config(tmp_path)
    document = yaml.safe_load(companies_path.read_text(encoding="utf-8"))
    document["companies"][0]["cik"] = "789019"
    companies_path.write_text(yaml.safe_dump(document), encoding="utf-8")

    with pytest.raises(ValidationError, match="cik"):
        load_governed_config(
            companies_path=companies_path,
            metrics_path=metrics_path,
            mappings_path=mappings_path,
        )


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("company_ticker", "NVDA", "unknown company"),
        ("metric_key", "ebitda", "unknown metric"),
        ("unit", "shares", "incompatible unit"),
        ("forms", "8-K", "unsupported form"),
    ],
)
def test_rejects_invalid_mapping_references(
    tmp_path: Path, field: str, value: str, message: str
) -> None:
    companies_path, metrics_path, mappings_path = _copy_config(tmp_path)
    rows = _read_csv(mappings_path)
    rows[0][field] = value
    _write_csv(mappings_path, rows)

    with pytest.raises(ValueError, match=message):
        load_governed_config(
            companies_path=companies_path,
            metrics_path=metrics_path,
            mappings_path=mappings_path,
        )


def test_rejects_non_positive_mapping_priority(tmp_path: Path) -> None:
    companies_path, metrics_path, mappings_path = _copy_config(tmp_path)
    rows = _read_csv(mappings_path)
    rows[0]["priority"] = "0"
    _write_csv(mappings_path, rows)

    with pytest.raises(ValidationError, match="priority"):
        load_governed_config(
            companies_path=companies_path,
            metrics_path=metrics_path,
            mappings_path=mappings_path,
        )


def test_rejects_duplicate_mapping_priority(tmp_path: Path) -> None:
    companies_path, metrics_path, mappings_path = _copy_config(tmp_path)
    rows = _read_csv(mappings_path)
    duplicate = dict(rows[0])
    duplicate["concept"] = "Revenues"
    rows.insert(1, duplicate)
    _write_csv(mappings_path, rows)

    with pytest.raises(ValueError, match="duplicate mapping priority"):
        load_governed_config(
            companies_path=companies_path,
            metrics_path=metrics_path,
            mappings_path=mappings_path,
        )


def test_rejects_source_mapping_for_derived_metric(tmp_path: Path) -> None:
    companies_path, metrics_path, mappings_path = _copy_config(tmp_path)
    rows = _read_csv(mappings_path)
    rows[0]["metric_key"] = "free_cash_flow"
    _write_csv(mappings_path, rows)

    with pytest.raises(ValueError, match="derived metric must not have a source mapping"):
        load_governed_config(
            companies_path=companies_path,
            metrics_path=metrics_path,
            mappings_path=mappings_path,
        )


def test_rejects_unapproved_company_universe(tmp_path: Path) -> None:
    companies_path, metrics_path, mappings_path = _copy_config(tmp_path)
    document = yaml.safe_load(companies_path.read_text(encoding="utf-8"))
    document["companies"][0]["ticker"] = "NVDA"
    companies_path.write_text(yaml.safe_dump(document), encoding="utf-8")

    with pytest.raises(ValueError, match="company universe must contain exactly"):
        load_governed_config(
            companies_path=companies_path,
            metrics_path=metrics_path,
            mappings_path=mappings_path,
        )


def test_rejects_unapproved_metric_universe(tmp_path: Path) -> None:
    companies_path, metrics_path, mappings_path = _copy_config(tmp_path)
    rows = _read_csv(metrics_path)
    rows[0]["metric_key"] = "ebitda"
    _write_csv(metrics_path, rows)

    with pytest.raises(ValueError, match="metric universe must contain exactly"):
        load_governed_config(
            companies_path=companies_path,
            metrics_path=metrics_path,
            mappings_path=mappings_path,
        )
