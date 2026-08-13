"""Contract tests for the approved read-only API surface."""

from __future__ import annotations

import hashlib
from pathlib import Path

import duckdb
import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from api.errors import InvalidFilter
from api.queries import ALL_QUERY_SQL, ALLOWED_RELATIONS, referenced_relations, sec_filing_url

APPROVED_PATHS = {
    "/api/companies",
    "/api/companies/{ticker}/summary",
    "/api/companies/{ticker}/metrics",
    "/api/comparison",
    "/api/filings/{ticker}",
    "/api/data-health",
    "/api/metadata/metrics",
    "/health",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def test_openapi_contains_exactly_the_approved_product_routes(snapshot_path: Path) -> None:
    assert set(create_app(snapshot_path).openapi()["paths"]) == APPROVED_PATHS


def test_companies_and_metadata_use_small_envelopes(client: TestClient) -> None:
    companies = client.get("/api/companies")
    assert companies.status_code == 200
    assert companies.json()["meta"] == {"count": 5, "filters": None}
    assert [row["ticker"] for row in companies.json()["data"]] == [
        "AAPL",
        "AMZN",
        "GOOGL",
        "META",
        "MSFT",
    ]

    metadata = client.get("/api/metadata/metrics")
    assert metadata.status_code == 200
    assert metadata.json()["meta"]["count"] == 8
    assert {row["metric"] for row in metadata.json()["data"]} == {
        "revenue",
        "gross_profit",
        "operating_income",
        "net_income",
        "research_and_development_expense",
        "operating_cash_flow",
        "capital_expenditures",
        "free_cash_flow",
    }


def test_summary_preserves_missing_values_and_lineage(client: TestClient) -> None:
    response = client.get("/api/companies/msft/summary")
    assert response.status_code == 200
    summary = response.json()["data"]
    assert summary["company"]["ticker"] == "MSFT"
    assert summary["fiscal_year"] == 2025
    assert len(summary["metrics"]) == 8

    metrics = {row["metric"]: row for row in summary["metrics"]}
    assert metrics["gross_profit"]["value"] is None
    assert metrics["revenue"]["value"] == "500000000000.000000000"
    assert metrics["revenue"]["accession_number"] == "0000789019-25-000010"
    assert metrics["revenue"]["filing_date"] == "2025-07-31"
    assert metrics["revenue"]["value_source"] == "direct"
    assert metrics["free_cash_flow"]["value_source"] == "derived"


def test_metric_filters_and_empty_valid_range(client: TestClient) -> None:
    annual = client.get(
        "/api/companies/MSFT/metrics",
        params={"metric": "revenue", "period": "annual", "start_year": 2025},
    )
    assert annual.status_code == 200
    assert annual.json()["meta"]["count"] == 1
    assert annual.json()["data"][0]["fiscal_period"] == "FY"

    quarterly = client.get(
        "/api/companies/MSFT/metrics",
        params={"metric": "revenue", "period": "quarterly"},
    )
    assert quarterly.status_code == 200
    assert quarterly.json()["data"][0]["fiscal_period"] == "Q1"

    empty = client.get(
        "/api/companies/MSFT/metrics",
        params={"metric": "revenue", "start_year": 2030, "end_year": 2031},
    )
    assert empty.status_code == 200
    assert empty.json()["data"] == []
    assert empty.json()["meta"]["count"] == 0


def test_comparison_uses_explicit_aligned_period(client: TestClient) -> None:
    annual = client.get("/api/comparison")
    assert annual.status_code == 200
    assert annual.json()["meta"] == {
        "count": 5,
        "filters": {"period": "annual", "fiscal_year": 2025},
    }
    assert {row["fiscal_year"] for row in annual.json()["data"]} == {2025}

    quarterly = client.get("/api/comparison", params={"period": "quarterly"})
    assert quarterly.status_code == 200
    assert quarterly.json()["meta"]["filters"] == {
        "period": "quarterly",
        "fiscal_year": 2025,
        "fiscal_period": "Q1",
    }


def test_filings_are_governed_and_links_are_safe(client: TestClient) -> None:
    response = client.get("/api/filings/MSFT", params={"start_year": 2025, "limit": 10})
    assert response.status_code == 200
    filing = response.json()["data"][0]
    assert filing["form"] == "10-K"
    assert filing["sec_filing_url"] == (
        "https://www.sec.gov/Archives/edgar/data/789019/000078901925000010/msft-20250630.htm"
    )

    with pytest.raises(InvalidFilter):
        sec_filing_url("0000789019", "0000789019-25-000010", "../unsafe.htm")


def test_data_health_and_health_expose_publication_status(client: TestClient) -> None:
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["data"]["status"] == "ok"
    assert health.json()["data"]["publication"]["run_id"] == "fixture-run"

    data_health = client.get("/api/data-health", params={"ticker": "MSFT", "metric": "revenue"})
    assert data_health.status_code == 200
    assert data_health.json()["meta"]["count"] == 1
    quality = data_health.json()["data"]["quality"][0]
    assert quality["coverage_status"] == "available"
    assert quality["dbt_validation_status"] == "validated_by_dbt_build"


@pytest.mark.parametrize(
    ("url", "status", "code"),
    [
        ("/api/companies/NOPE/summary", 404, "not_found"),
        ("/api/companies/MSFT/metrics?metric=ebitda", 404, "not_found"),
        (
            "/api/companies/MSFT/metrics?start_year=2025&end_year=2024",
            422,
            "invalid_filter",
        ),
        (
            "/api/companies/MSFT/metrics?start_year=2000&end_year=2025",
            422,
            "invalid_filter",
        ),
        ("/api/comparison?period=monthly", 422, "validation_error"),
        ("/api/comparison?period=annual&fiscal_quarter=1", 422, "invalid_filter"),
        ("/api/filings/MSFT?limit=0", 422, "validation_error"),
    ],
)
def test_public_errors_are_consistent(client: TestClient, url: str, status: int, code: str) -> None:
    response = client.get(url)
    assert response.status_code == status
    assert set(response.json()) == {"error"}
    assert response.json()["error"]["code"] == code


def test_unavailable_and_incompatible_snapshots_return_503(tmp_path: Path) -> None:
    missing = tmp_path / "missing.duckdb"
    with TestClient(create_app(missing)) as client:
        response = client.get("/health")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "snapshot_unavailable"
    assert missing.as_posix() not in response.text
    assert not missing.exists()

    incompatible = tmp_path / "incompatible.duckdb"
    duckdb.connect(incompatible.as_posix()).close()
    with TestClient(create_app(incompatible)) as client:
        response = client.get("/health")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "snapshot_incompatible"


def test_api_connection_is_read_only_and_preserves_snapshot(snapshot_path: Path) -> None:
    before = _sha256(snapshot_path)
    application = create_app(snapshot_path)
    with TestClient(application) as client:
        assert client.get("/api/companies").status_code == 200
        assert client.get("/api/companies/MSFT/summary").status_code == 200
    database = application.state.snapshot_database
    with database.connection() as connection, pytest.raises(duckdb.Error):
        connection.execute("create table forbidden_write (id integer)")
    assert _sha256(snapshot_path) == before


def test_fixed_queries_reference_only_allowlisted_relations() -> None:
    referenced = set().union(*(referenced_relations(sql) for sql in ALL_QUERY_SQL))
    assert referenced <= ALLOWED_RELATIONS
    assert referenced
    assert not any(
        relation.startswith(("raw.", "staging.", "intermediate.")) for relation in referenced
    )
