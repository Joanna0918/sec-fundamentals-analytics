"""Tests for immutable SEC snapshots and append-only ingestion observations."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from ingestion.schemas import SecSource
from ingestion.sec_client import SecResponse
from ingestion.snapshots import (
    MetadataCollisionError,
    SnapshotCollisionError,
    SnapshotOutcome,
    SnapshotStore,
    SnapshotValidationError,
    hash_content,
)

FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "sec"


def _event_ids(*values: str) -> Iterator[str]:
    yield from values


def _company_facts_response(
    *,
    retrieved_at: datetime = datetime(2026, 8, 4, 12, 0, tzinfo=UTC),
    content: bytes | None = None,
) -> SecResponse:
    content = content or (FIXTURE_ROOT / "companyfacts" / "MSFT.json").read_bytes()
    payload = json.loads(content)
    return SecResponse(
        source=SecSource.COMPANY_FACTS,
        url="https://data.sec.gov/api/xbrl/companyfacts/CIK0000789019.json",
        status_code=200,
        retrieved_at=retrieved_at,
        content=content,
        payload=payload,
    )


def _store(tmp_path: Path, *event_ids: str) -> SnapshotStore:
    event_id_iterator = _event_ids(*event_ids)
    return SnapshotStore(
        data_root=tmp_path / "data",
        event_id_factory=event_id_iterator.__next__,
    )


def test_hashes_exact_response_bytes_stably() -> None:
    content = b'{"value":1}\n'

    assert hash_content(content) == hash_content(content)
    assert hash_content(content) != hash_content(b'{"value":1}')
    assert len(hash_content(content)) == 64


def test_persists_exact_bytes_to_content_addressed_path_and_records_metadata(
    tmp_path: Path,
) -> None:
    response = _company_facts_response()
    store = _store(tmp_path, "event-001")

    result = store.persist(response, run_id="run-001", company_ticker="MSFT")

    expected_hash = hash_content(response.content)
    assert result.outcome is SnapshotOutcome.STORED
    assert result.content_hash == expected_hash
    assert result.snapshot_path == (
        tmp_path
        / "data"
        / "raw"
        / "companyfacts"
        / "0000789019"
        / "2026-08-04"
        / f"{expected_hash}.json"
    )
    assert result.snapshot_path.read_bytes() == response.content

    observation = json.loads(result.metadata_path.read_text(encoding="utf-8"))
    assert observation == {
        "schema_version": 1,
        "observation_id": "event-001",
        "run_id": "run-001",
        "source": "companyfacts",
        "source_url": response.url,
        "http_status": 200,
        "retrieved_at": "2026-08-04T12:00:00Z",
        "content_hash": expected_hash,
        "company_cik": "0000789019",
        "company_ticker": "MSFT",
        "snapshot_path": (f"raw/companyfacts/0000789019/2026-08-04/{expected_hash}.json"),
        "schema_validation_status": "accepted",
        "error_classification": None,
        "outcome": "stored",
    }


def test_reuses_unchanged_content_across_retrieval_dates_and_records_both_runs(
    tmp_path: Path,
) -> None:
    store = _store(tmp_path, "event-001", "event-002")
    first = store.persist(_company_facts_response(), run_id="run-001", company_ticker="MSFT")
    second_response = _company_facts_response(retrieved_at=datetime(2026, 8, 5, 12, 0, tzinfo=UTC))

    second = store.persist(second_response, run_id="run-002", company_ticker="MSFT")

    assert first.outcome is SnapshotOutcome.STORED
    assert second.outcome is SnapshotOutcome.UNCHANGED
    assert second.snapshot_path == first.snapshot_path
    assert len(list((tmp_path / "data" / "raw").rglob("*.json"))) == 1
    observations = sorted((tmp_path / "data" / "metadata").rglob("*.json"))
    assert len(observations) == 2
    assert json.loads(observations[1].read_text())["outcome"] == "unchanged"


def test_rejects_hash_path_collision_without_overwriting_existing_bytes(tmp_path: Path) -> None:
    response = _company_facts_response()
    content_hash = hash_content(response.content)
    collision_path = (
        tmp_path
        / "data"
        / "raw"
        / "companyfacts"
        / "0000789019"
        / "2026-08-04"
        / f"{content_hash}.json"
    )
    collision_path.parent.mkdir(parents=True)
    collision_path.write_bytes(b"different bytes at the claimed hash")
    store = _store(tmp_path, "collision-event")

    with pytest.raises(SnapshotCollisionError, match="content hash collision"):
        store.persist(response, run_id="run-collision", company_ticker="MSFT")

    assert collision_path.read_bytes() == b"different bytes at the claimed hash"
    observations = list((tmp_path / "data" / "metadata").rglob("*.json"))
    assert len(observations) == 1
    observation = json.loads(observations[0].read_text())
    assert observation["outcome"] == "rejected"
    assert observation["error_classification"] == "content_hash_collision"


def test_rejects_malformed_payload_and_records_rejection_without_snapshot(
    tmp_path: Path,
) -> None:
    invalid_content = b'{"cik":789019,"facts":{}}'
    response = _company_facts_response(content=invalid_content)
    store = _store(tmp_path, "rejected-event")

    with pytest.raises(SnapshotValidationError, match="schema validation"):
        store.persist(response, run_id="run-rejected", company_ticker="MSFT")

    assert not list((tmp_path / "data" / "raw").rglob("*.json"))
    observations = list((tmp_path / "data" / "metadata").rglob("*.json"))
    assert len(observations) == 1
    observation = json.loads(observations[0].read_text())
    assert observation["schema_validation_status"] == "rejected"
    assert observation["error_classification"] == "malformed_source_payload"
    assert observation["snapshot_path"] is None
    assert observation["content_hash"] == hash_content(invalid_content)


def test_rejects_payload_that_does_not_match_response_bytes(tmp_path: Path) -> None:
    response = _company_facts_response()
    mismatched_response = SecResponse(
        source=response.source,
        url=response.url,
        status_code=response.status_code,
        retrieved_at=response.retrieved_at,
        content=response.content,
        payload={"different": "payload"},
    )
    store = _store(tmp_path, "mismatch-event")

    with pytest.raises(SnapshotValidationError, match="does not match"):
        store.persist(mismatched_response, run_id="run-mismatch", company_ticker="MSFT")


def test_metadata_event_collision_preserves_original_observation(tmp_path: Path) -> None:
    store = _store(tmp_path, "same-event", "same-event")
    response = _company_facts_response()
    first = store.persist(response, run_id="run-001", company_ticker="MSFT")
    original_metadata = first.metadata_path.read_bytes()

    with pytest.raises(MetadataCollisionError, match="metadata event already exists"):
        store.persist(response, run_id="run-002", company_ticker="MSFT")

    assert first.metadata_path.read_bytes() == original_metadata
    assert not list((tmp_path / "data").rglob("*.tmp"))
