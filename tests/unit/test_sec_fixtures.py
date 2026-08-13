"""Integrity and source-contract tests for committed SEC fixtures."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

from ingestion.config import load_governed_config
from ingestion.schemas import SecSource, validate_sec_payload

FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "sec"
REQUIRED_COMPANIES = {"MSFT", "AAPL", "GOOGL", "AMZN", "META"}
REQUIRED_COVERAGE = {
    "10-K",
    "10-Q",
    "amendment",
    "discrete_quarter",
    "year_to_date",
    "annual",
    "missing_metric",
    "rejected_unit",
    "exact_duplicate",
    "conflicting_fact",
}


def test_fixture_manifest_hashes_and_payload_contracts() -> None:
    manifest = json.loads((FIXTURE_ROOT / "manifest.json").read_text(encoding="utf-8"))
    entries = manifest["fixtures"]

    assert manifest["schema_version"] == 1
    assert manifest["fixture_policy"]["kind"] == "minimized_source_shaped"
    assert manifest["fixture_policy"]["network_required"] is False
    assert len(entries) == 11

    coverage: set[str] = set()
    companies_by_source: dict[str, set[str]] = {
        SecSource.SUBMISSIONS.value: set(),
        SecSource.COMPANY_FACTS.value: set(),
    }
    for entry in entries:
        fixture_path = FIXTURE_ROOT / entry["path"]
        content = fixture_path.read_bytes()
        payload = json.loads(content)

        assert hashlib.sha256(content).hexdigest() == entry["sha256"]
        assert entry["original_url"].startswith("https://")
        assert datetime.fromisoformat(entry["retrieved_at"]).tzinfo is not None
        validate_sec_payload(SecSource(entry["source"]), payload)
        coverage.update(entry["coverage"])

        company = entry["company_ticker"]
        if company is not None:
            companies_by_source[entry["source"]].add(company)

    assert companies_by_source == {
        SecSource.SUBMISSIONS.value: REQUIRED_COMPANIES,
        SecSource.COMPANY_FACTS.value: REQUIRED_COMPANIES,
    }
    assert coverage >= REQUIRED_COVERAGE


def test_every_direct_mapping_has_committed_fixture_evidence() -> None:
    config = load_governed_config()
    company_facts = {
        ticker: json.loads((FIXTURE_ROOT / "companyfacts" / f"{ticker}.json").read_text())
        for ticker in REQUIRED_COMPANIES
    }

    for mapping in config.mappings:
        facts = company_facts[mapping.company_ticker]["facts"]
        assert mapping.taxonomy in facts
        assert mapping.concept in facts[mapping.taxonomy]

    assert "ResearchAndDevelopmentExpense" not in company_facts["AMZN"]["facts"]["us-gaap"]
