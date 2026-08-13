"""Portfolio and operations documentation coverage contracts."""

from __future__ import annotations

import re
import struct
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
README = PROJECT_ROOT / "README.md"
ARCHITECTURE = PROJECT_ROOT / "docs" / "architecture" / "overview.md"
METRICS = PROJECT_ROOT / "docs" / "metrics" / "catalog.md"
OPERATIONS = PROJECT_ROOT / "docs" / "operations" / "refresh-and-recovery.md"
DECISIONS = (
    PROJECT_ROOT / "docs" / "decisions" / "0001-fixture-first-reproducibility.md",
    PROJECT_ROOT / "docs" / "decisions" / "0002-atomic-duckdb-publication.md",
    PROJECT_ROOT / "docs" / "decisions" / "0003-governed-metrics-and-quarter-derivation.md",
)
SCREENSHOTS = (
    PROJECT_ROOT / "docs" / "assets" / "screenshots" / "peer-overview.png",
    PROJECT_ROOT / "docs" / "assets" / "screenshots" / "msft-company-detail.png",
    PROJECT_ROOT / "docs" / "assets" / "screenshots" / "data-health.png",
)

METRICS_KEYS = (
    "revenue",
    "gross_profit",
    "operating_income",
    "net_income",
    "research_and_development_expense",
    "operating_cash_flow",
    "capital_expenditures",
    "free_cash_flow",
)
FAILURE_CLASSES = (
    "sec_or_network_availability_failure",
    "malformed_source_payload",
    "dbt_model_or_test_failure",
    "api_snapshot_publication_failure",
)


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_readme_is_a_complete_portfolio_front_door() -> None:
    readme = _text(README)
    required_headings = (
        "## Business question",
        "## Choose your path",
        "## What this demonstrates",
        "## Architecture",
        "## Quickstart",
        "## Trace one value to SEC evidence",
        "## Product evidence",
        "## Test and CI evidence",
        "## Limitations",
        "## Definition-of-done evidence",
        "## Documentation",
    )
    for heading in required_headings:
        assert heading in readme
    assert "not investment advice" in readme.lower()
    assert "520.000000000" in readme
    assert "0000789019-25-000004" in readme
    assert "make verify-demo" in readme
    assert "make reproduce-fixtures" in readme
    assert "demo/live-2026-08-07/manifest.json" in readme
    assert "read_parquet('data/parquet/facts/**/*.parquet')" in readme
    for path in (ARCHITECTURE, METRICS, OPERATIONS, *DECISIONS, *SCREENSHOTS):
        assert path.relative_to(PROJECT_ROOT).as_posix() in readme
    for evidence_number in range(1, 9):
        assert f"| {evidence_number} |" in readme


def test_metric_catalog_covers_semantics_and_selection_rules() -> None:
    catalog = _text(METRICS)
    for metric in METRICS_KEYS:
        assert f"`{metric}`" in catalog
    for rule in (
        "10-K/A",
        "10-Q/A",
        "mapping priority",
        "unit_mismatch",
        "conflicting_fact",
        "cumulative_ytd",
        "annual_minus_q1_q2_q3",
        "operating_cash_flow_minus_capital_expenditures",
        "accepted_at",
        "source_content_hash",
    ):
        assert rule in catalog


def test_operations_and_architecture_cover_safe_recovery_and_migration() -> None:
    operations = _text(OPERATIONS)
    architecture = _text(ARCHITECTURE)
    for failure_class in FAILURE_CLASSES:
        assert failure_class in operations
    for command in (
        "make refresh-fixtures",
        "make live-sec-smoke",
        "make publish-existing-live",
        "make dev",
        "make test",
    ):
        assert command in operations
    assert "warehouse_runs/<run-id>.json" in operations
    assert "last valid" in operations.lower()
    assert "atomic" in architecture.lower()
    assert "active.duckdb" in architecture
    assert "managed warehouse" in architecture.lower()
    assert "object storage" in architecture.lower()
    assert "read-only" in architecture.lower()


def test_decision_records_are_complete_and_accepted() -> None:
    for decision in DECISIONS:
        content = _text(decision)
        assert "**Status:** Accepted" in content
        for heading in ("## Context", "## Decision", "## Consequences", "## Rejected alternatives"):
            assert heading in content


def test_screenshots_are_valid_desktop_png_files() -> None:
    for screenshot in SCREENSHOTS:
        content = screenshot.read_bytes()
        assert content.startswith(b"\x89PNG\r\n\x1a\n")
        width, height = struct.unpack(">II", content[16:24])
        assert width >= 1200
        assert height >= 700


def test_local_markdown_links_resolve() -> None:
    documents = (README, ARCHITECTURE, METRICS, OPERATIONS, *DECISIONS)
    for document in documents:
        for target in re.findall(r"!?\[[^]]*\]\(([^)]+)\)", _text(document)):
            if target.startswith(("http://", "https://", "#")):
                continue
            path_text = target.split("#", maxsplit=1)[0]
            assert (document.parent / path_text).resolve().exists(), (
                f"broken local link in {document.relative_to(PROJECT_ROOT)}: {target}"
            )
