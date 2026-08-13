"""Tests for lossless SEC record normalization and deterministic Parquet output."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from ingestion.normalize import (
    FACT_SCHEMA,
    FILING_SCHEMA,
    REJECTION_SCHEMA,
    NormalizationError,
    ParquetWriteOutcome,
    SnapshotProvenance,
    normalize_snapshots,
    write_normalized_parquet,
)
from ingestion.schemas import SecSource
from ingestion.snapshots import hash_content

FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "sec"


def _provenance(source: SecSource, ticker: str) -> SnapshotProvenance:
    directory = "submissions" if source is SecSource.SUBMISSIONS else "companyfacts"
    snapshot_path = FIXTURE_ROOT / directory / f"{ticker}.json"
    return SnapshotProvenance(
        source=source,
        snapshot_path=snapshot_path,
        content_hash=hash_content(snapshot_path.read_bytes()),
        run_id="fixture-run",
    )


def _all_company_provenance() -> list[SnapshotProvenance]:
    return [
        _provenance(source, ticker)
        for ticker in ("MSFT", "AAPL", "GOOGL", "AMZN", "META")
        for source in (SecSource.SUBMISSIONS, SecSource.COMPANY_FACTS)
    ]


def test_flattens_submissions_with_amendment_and_lineage() -> None:
    batch = normalize_snapshots([_provenance(SecSource.SUBMISSIONS, "META")])

    assert len(batch.filings) == 5
    amendment = next(filing for filing in batch.filings if filing.form == "10-Q/A")
    assert amendment.company_cik == "0001326801"
    assert amendment.company_ticker == "META"
    assert amendment.accession_number == "0001326801-25-000002"
    assert amendment.is_amendment is True
    assert amendment.filed_date == date(2025, 5, 5)
    assert amendment.accepted_at is not None
    assert amendment.primary_document == "meta-20250331a.htm"
    assert amendment.source_content_hash == hash_content(amendment.source_snapshot.read_bytes())
    assert amendment.ingestion_run_id == "fixture-run"


def test_flattens_company_facts_without_collapsing_periods_or_duplicates() -> None:
    batch = normalize_snapshots(
        [
            _provenance(SecSource.COMPANY_FACTS, "MSFT"),
            _provenance(SecSource.COMPANY_FACTS, "AMZN"),
        ]
    )

    microsoft_revenue = [
        fact
        for fact in batch.facts
        if fact.company_ticker == "MSFT"
        and fact.concept == "RevenueFromContractWithCustomerExcludingAssessedTax"
    ]
    assert len(microsoft_revenue) == 7
    assert {fact.start_date for fact in microsoft_revenue} >= {
        date(2023, 7, 1),
        date(2024, 7, 1),
        date(2024, 10, 1),
        date(2025, 1, 1),
    }
    assert {fact.fiscal_period for fact in microsoft_revenue} == {"Q1", "Q2", "Q3", "FY"}
    assert all(isinstance(fact.value, Decimal) for fact in microsoft_revenue)

    amazon_q1 = [
        fact
        for fact in batch.facts
        if fact.company_ticker == "AMZN"
        and fact.concept == "RevenueFromContractWithCustomerExcludingAssessedTax"
        and fact.fiscal_period == "Q1"
    ]
    assert [fact.value for fact in amazon_q1] == [Decimal("150"), Decimal("150"), Decimal("151")]


def test_preserves_incompatible_unit_fact_and_emits_validation_rejection() -> None:
    batch = normalize_snapshots([_provenance(SecSource.COMPANY_FACTS, "META")])

    incompatible_fact = next(fact for fact in batch.facts if fact.unit == "shares")
    rejection = next(
        rejection
        for rejection in batch.rejections
        if rejection.reason_code == "incompatible_mapped_unit"
    )
    assert incompatible_fact.value == Decimal("999")
    assert rejection.company_ticker == "META"
    assert rejection.concept == incompatible_fact.concept
    assert rejection.unit == "shares"
    assert "expected USD" in rejection.reason_detail


def test_preserves_null_start_date_for_instant_fact(tmp_path: Path) -> None:
    source_path = FIXTURE_ROOT / "companyfacts" / "MSFT.json"
    payload = json.loads(source_path.read_text())
    payload["facts"]["us-gaap"]["Assets"] = {
        "label": "Assets",
        "description": "Assets at period end.",
        "units": {
            "USD": [
                {
                    "end": "2025-06-30",
                    "val": 1000,
                    "accn": "0000789019-25-000004",
                    "fy": 2025,
                    "fp": "FY",
                    "form": "10-K",
                    "filed": "2025-07-30",
                }
            ]
        },
    }
    snapshot_path = tmp_path / "companyfacts.json"
    snapshot_path.write_text(json.dumps(payload))
    provenance = SnapshotProvenance(
        source=SecSource.COMPANY_FACTS,
        snapshot_path=snapshot_path,
        content_hash=hash_content(snapshot_path.read_bytes()),
        run_id="instant-run",
    )

    batch = normalize_snapshots([provenance])

    assets = [fact for fact in batch.facts if fact.concept == "Assets"]
    assert len(assets) == 1
    assert assets[0].start_date is None


def test_rejects_record_with_missing_required_fact_field(tmp_path: Path) -> None:
    source_path = FIXTURE_ROOT / "companyfacts" / "MSFT.json"
    payload = json.loads(source_path.read_text())
    revenue_facts = payload["facts"]["us-gaap"][
        "RevenueFromContractWithCustomerExcludingAssessedTax"
    ]["units"]["USD"]
    q1_revenue = next(fact for fact in revenue_facts if fact["fp"] == "Q1")
    del q1_revenue["accn"]
    snapshot_path = tmp_path / "companyfacts.json"
    snapshot_path.write_text(json.dumps(payload))
    provenance = SnapshotProvenance(
        source=SecSource.COMPANY_FACTS,
        snapshot_path=snapshot_path,
        content_hash=hash_content(snapshot_path.read_bytes()),
        run_id="missing-field-run",
    )

    batch = normalize_snapshots([provenance])

    assert any(rejection.reason_code == "missing_required_field" for rejection in batch.rejections)
    assert not any(
        fact.concept == "RevenueFromContractWithCustomerExcludingAssessedTax"
        and fact.fiscal_period == "Q1"
        for fact in batch.facts
    )


def test_rejects_numeric_precision_that_cannot_be_stored_losslessly(tmp_path: Path) -> None:
    source_path = FIXTURE_ROOT / "companyfacts" / "MSFT.json"
    payload = json.loads(source_path.read_text(), parse_float=Decimal)
    payload["facts"]["us-gaap"]["RevenueFromContractWithCustomerExcludingAssessedTax"]["units"][
        "USD"
    ][0]["val"] = 1.1234567891
    snapshot_path = tmp_path / "companyfacts.json"
    snapshot_path.write_text(json.dumps(payload))
    provenance = SnapshotProvenance(
        source=SecSource.COMPANY_FACTS,
        snapshot_path=snapshot_path,
        content_hash=hash_content(snapshot_path.read_bytes()),
        run_id="precision-run",
    )

    batch = normalize_snapshots([provenance])

    assert any(
        rejection.reason_code == "unsupported_numeric_precision" for rejection in batch.rejections
    )


def test_rejects_snapshot_when_lineage_hash_does_not_match_bytes() -> None:
    provenance = _provenance(SecSource.COMPANY_FACTS, "MSFT")

    with pytest.raises(NormalizationError, match="content hash"):
        normalize_snapshots([replace(provenance, content_hash="0" * 64)])


def test_writes_explicit_deterministic_parquet_partitions(tmp_path: Path) -> None:
    batch = normalize_snapshots(_all_company_provenance())

    first = write_normalized_parquet(batch, tmp_path / "output-a")
    second = write_normalized_parquet(batch, tmp_path / "output-b")
    repeated = write_normalized_parquet(batch, tmp_path / "output-a")

    first_hashes = {
        artifact.path.relative_to(tmp_path / "output-a"): artifact.content_hash
        for artifact in first.artifacts
    }
    second_hashes = {
        artifact.path.relative_to(tmp_path / "output-b"): artifact.content_hash
        for artifact in second.artifacts
    }
    assert first_hashes == second_hashes
    assert all(artifact.outcome is ParquetWriteOutcome.REUSED for artifact in repeated.artifacts)
    assert len(list((tmp_path / "output-a").rglob("*.parquet"))) == len(first.artifacts)

    schema_by_dataset = {
        "filings": FILING_SCHEMA,
        "facts": FACT_SCHEMA,
        "rejections": REJECTION_SCHEMA,
    }
    for artifact in first.artifacts:
        assert pq.ParquetFile(artifact.path).schema_arrow == schema_by_dataset[artifact.dataset]
