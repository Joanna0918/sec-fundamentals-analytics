"""Contracts for the portable, committed live-data demonstration bundle."""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import pytest

from scripts.verify_live_demo import (
    DemoVerificationError,
    logical_parquet_fingerprint,
    verify_bundle,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEMO_ROOT = PROJECT_ROOT / "demo" / "live-2026-08-07"


def test_committed_live_demo_passes_full_verification() -> None:
    result = verify_bundle(DEMO_ROOT)

    assert result["bundle_id"] == "live-2026-08-07"
    assert result["raw_file_count"] == 11
    assert result["parquet_file_count"] == 15
    assert result["companies"] == ["AAPL", "AMZN", "GOOGL", "META", "MSFT"]


def test_live_demo_manifest_separates_original_and_portable_identity() -> None:
    manifest = json.loads((DEMO_ROOT / "manifest.json").read_text(encoding="utf-8"))

    assert manifest["schema_version"] == 1
    assert manifest["classification"] == "live_sec_evidence"
    assert set(manifest["publication"]) == {"original_live", "portable_demo"}
    assert len(manifest["artifacts"]["raw"]) == 11
    assert {item["dataset"] for item in manifest["artifacts"]["parquet"]} == {
        "facts",
        "filings",
        "rejections",
    }
    assert manifest["warehouse"]["duplicate_grain_counts"] == {
        "mart_company_annual": 0,
        "mart_company_quarterly": 0,
        "mart_data_quality": 0,
        "mart_metric_lineage": 0,
    }


def test_parquet_fingerprint_is_independent_of_process_timezone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fingerprints = []
    for timezone in ("America/New_York", "UTC"):
        monkeypatch.setenv("TZ", timezone)
        if hasattr(time, "tzset"):
            time.tzset()
        fingerprints.append(logical_parquet_fingerprint(DEMO_ROOT, "filings"))

    assert fingerprints[0] == fingerprints[1]
    monkeypatch.delenv("TZ", raising=False)
    if hasattr(time, "tzset"):
        time.tzset()


def test_live_demo_verifier_rejects_tampered_artifact(tmp_path: Path) -> None:
    copied = tmp_path / "demo"
    shutil.copytree(DEMO_ROOT, copied)
    raw_path = next((copied / "raw").rglob("*.json"))
    raw_path.write_bytes(raw_path.read_bytes() + b"\n")

    with pytest.raises(DemoVerificationError, match="sha256"):
        verify_bundle(copied)
