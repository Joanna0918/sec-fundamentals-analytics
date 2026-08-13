"""End-to-end fixture reproducibility and active-snapshot safety coverage."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb
import pytest
from fastapi.testclient import TestClient

import orchestration.assets as asset_module
from api.app import create_app
from ingestion.sec_client import SecPayloadError
from orchestration.publication import (
    CandidateBuildError,
    CandidateDatabase,
    file_sha256,
    publish_candidate,
    unique_candidate_path,
)
from tests.helpers.fixture_pipeline import (
    EXPECTED_ASSETS,
    PipelineFingerprint,
    PipelineHarness,
    PipelineRun,
    expected_manifest,
    load_expected_manifest,
    manifest_differences,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Baseline:
    harness: PipelineHarness
    first_run: PipelineRun
    first_fingerprint: PipelineFingerprint
    second_run: PipelineRun
    second_fingerprint: PipelineFingerprint


@pytest.fixture(scope="module")
def baseline(tmp_path_factory: pytest.TempPathFactory) -> Baseline:
    harness = PipelineHarness(tmp_path_factory.mktemp("fixture-pipeline"))
    first_run = harness.materialize("fixture-first")
    assert first_run.success
    first_fingerprint = harness.fingerprint()

    second_run = harness.materialize("fixture-second")
    assert second_run.success
    second_fingerprint = harness.fingerprint()
    return Baseline(
        harness,
        first_run,
        first_fingerprint,
        second_run,
        second_fingerprint,
    )


def test_full_fixture_graph_matches_committed_manifest_and_is_idempotent(
    baseline: Baseline,
) -> None:
    expected = load_expected_manifest(PROJECT_ROOT)
    actual = expected_manifest(baseline.first_fingerprint)
    assert not manifest_differences(expected, actual), "\n".join(
        manifest_differences(expected, actual)
    )

    assert baseline.first_run.materialized_assets == EXPECTED_ASSETS
    assert baseline.second_run.materialized_assets == EXPECTED_ASSETS
    assert baseline.first_run.metadata["api_ready_snapshot"]["publication_outcome"] == "published"
    assert baseline.second_run.metadata["api_ready_snapshot"]["publication_outcome"] == "unchanged"
    for asset_name in ("company_universe", "sec_submissions_raw", "sec_companyfacts_raw"):
        assert baseline.second_run.metadata[asset_name]["stored_count"] == 0

    first = baseline.first_fingerprint
    second = baseline.second_fingerprint
    assert second.raw_snapshot_count == first.raw_snapshot_count == 11
    assert first.observation_metadata_count == 11
    assert second.observation_metadata_count == 22
    assert second.business == first.business
    assert second.business_checksum == first.business_checksum
    assert second.publication_row == first.publication_row
    assert second.api_golden == first.api_golden
    assert second.active_file_hash == first.active_file_hash


def test_quarantined_unit_and_conflicts_remain_visible_without_breaking_grains(
    baseline: Baseline,
) -> None:
    business = baseline.second_fingerprint.business
    golden = business["golden"]
    assert isinstance(golden, dict)

    assert golden["normalization_rejection"] == {
        "company_ticker": "META",
        "reason_code": "incompatible_mapped_unit",
        "concept": "RevenueFromContractWithCustomerExcludingAssessedTax",
        "unit": "shares",
        "accession_number": "0001326801-25-000001",
    }
    quality = golden["quality_exceptions"]
    assert isinstance(quality, list)
    assert quality[0]["company_ticker"] == "AMZN"
    assert quality[0]["conflicting_fact_count"] == 3
    assert quality[0]["rejected_candidate_count"] == 3
    assert quality[1]["company_ticker"] == "META"
    assert quality[1]["normalization_rejection_count"] == 1
    assert quality[1]["rejected_candidate_count"] == 1

    marts = business["marts"]
    assert isinstance(marts, dict)
    assert set(marts["duplicate_grain_counts"].values()) == {0}
    assert baseline.second_fingerprint.api_golden["msft_annual_revenue"] == {
        "ticker": "MSFT",
        "metric": "revenue",
        "value": "520.000000000",
        "fiscal_year": 2025,
        "fiscal_period": "FY",
        "accession_number": "0000789019-25-000004",
        "sec_filing_url": (
            "https://www.sec.gov/Archives/edgar/data/789019/000078901925000004/msft-20250630.htm"
        ),
        "value_source": "direct",
        "derivation_method": "reported",
    }


def test_fy2025_comparison_has_positioning_inputs_for_all_five_peers(
    baseline: Baseline,
) -> None:
    with TestClient(create_app(baseline.harness.active_snapshot)) as client:
        response = client.get(
            "/api/comparison",
            params={"period": "annual", "fiscal_year": 2025},
        )

    assert response.status_code == 200
    rows = response.json()["data"]
    assert {row["ticker"] for row in rows} == {
        "AAPL",
        "AMZN",
        "GOOGL",
        "META",
        "MSFT",
    }
    assert all(row["revenue_yoy_growth"] is not None for row in rows)
    assert all(row["operating_margin"] is not None for row in rows)


class MalformedGateway:
    def get_company_tickers(self) -> Any:
        raise SecPayloadError("fixture company association response is schema-invalid")

    def get_submissions(self, cik: int | str) -> Any:
        del cik
        raise AssertionError("downstream source call should be skipped")

    def get_company_facts(self, cik: int | str) -> Any:
        del cik
        raise AssertionError("downstream source call should be skipped")


def _assert_active_unchanged(harness: PipelineHarness, before: object) -> None:
    assert harness.published_state() == before


def test_malformed_source_failure_preserves_active_snapshot(
    baseline: Baseline,
    tmp_path: Path,
) -> None:
    harness = baseline.harness.clone_to(tmp_path / "malformed")
    before = harness.published_state()

    run = harness.materialize("malformed-source", gateway=MalformedGateway())

    assert not run.success
    assert run.failure_record is not None
    assert run.failure_record["failure_class"] == "malformed_source_payload"
    assert run.failure_record["failed_asset_context"] == "company_universe"
    assert not run.materialized_assets
    _assert_active_unchanged(harness, before)


def test_dbt_failure_preserves_active_snapshot(
    baseline: Baseline,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    harness = baseline.harness.clone_to(tmp_path / "dbt")
    before = harness.published_state()

    def fail_candidate_build(**kwargs: object) -> CandidateDatabase:
        del kwargs
        raise CandidateBuildError("injected dbt build failure")

    monkeypatch.setattr(asset_module, "build_candidate_database", fail_candidate_build)
    run = harness.materialize("dbt-failure")

    assert not run.success
    assert run.failure_record is not None
    assert run.failure_record["failure_class"] == "dbt_model_or_test_failure"
    assert run.failure_record["failed_asset_context"] == "dbt_models"
    assert "dbt_models" not in run.materialized_assets
    _assert_active_unchanged(harness, before)


def test_publication_failure_preserves_active_snapshot(
    baseline: Baseline,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    harness = baseline.harness.clone_to(tmp_path / "publication")
    before = harness.published_state()

    def candidate_from_active(
        *,
        project_root: Path,
        parquet_root: Path,
        warehouse_root: Path,
        run_id: str,
        dbt_executable: Path,
    ) -> CandidateDatabase:
        del project_root, parquet_root, dbt_executable
        candidate_path = unique_candidate_path(warehouse_root, run_id)
        candidate_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(harness.active_snapshot, candidate_path)
        connection = duckdb.connect(candidate_path.as_posix())
        try:
            connection.execute(
                """
                update marts.mart_company_annual
                set revenue = revenue + 1
                where company_ticker = 'MSFT' and fiscal_year = 2025
                """
            )
            connection.execute("checkpoint")
        finally:
            connection.close()
        return CandidateDatabase(candidate_path, run_id, file_sha256(candidate_path))

    def fail_replace(source: object, destination: object) -> None:
        del source, destination
        raise OSError("injected atomic replacement failure")

    def failing_publication(candidate: object, **kwargs: object) -> object:
        return publish_candidate(candidate, **kwargs, replace=fail_replace)  # type: ignore[arg-type]

    monkeypatch.setattr(asset_module, "build_candidate_database", candidate_from_active)
    monkeypatch.setattr(asset_module, "publish_candidate", failing_publication)
    run = harness.materialize("publication-failure")

    assert not run.success
    assert run.failure_record is not None
    assert run.failure_record["failure_class"] == "api_snapshot_publication_failure"
    assert run.failure_record["failed_asset_context"] == "api_ready_snapshot"
    assert "api_ready_snapshot" not in run.materialized_assets
    _assert_active_unchanged(harness, before)


def test_manifest_diff_reports_changed_field_path() -> None:
    differences = manifest_differences(
        {"business": {"marts": {"row_count": 5}}},
        {"business": {"marts": {"row_count": 6}}},
    )
    assert differences == ["$.business.marts.row_count: expected 5, found 6"]
