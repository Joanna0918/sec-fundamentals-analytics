"""Immutable SEC snapshot persistence and append-only ingestion observations."""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, TypedDict
from uuid import uuid4

from pydantic import ValidationError

from ingestion.schemas import SecSource, validate_sec_payload
from ingestion.sec_client import SecResponse, format_cik


class SnapshotError(RuntimeError):
    """Base error for snapshot validation or persistence failures."""


class SnapshotValidationError(SnapshotError):
    """Response bytes do not contain the accepted SEC payload contract."""


class SnapshotCollisionError(SnapshotError):
    """A content-addressed path contains bytes that do not match its hash."""


class MetadataCollisionError(SnapshotError):
    """An append-only metadata event identifier has already been used."""


class SnapshotOutcome(StrEnum):
    """Result of an ingestion persistence attempt."""

    STORED = "stored"
    UNCHANGED = "unchanged"
    REJECTED = "rejected"


class SchemaValidationStatus(StrEnum):
    """Whether response bytes passed their required SEC source contract."""

    ACCEPTED = "accepted"
    REJECTED = "rejected"


class ObservationRecord(TypedDict):
    """Portable JSON representation of one append-only ingestion event."""

    schema_version: int
    observation_id: str
    run_id: str
    source: str
    source_url: str
    http_status: int
    retrieved_at: str
    content_hash: str
    company_cik: str | None
    company_ticker: str | None
    snapshot_path: str | None
    schema_validation_status: str
    error_classification: str | None
    outcome: str


@dataclass(frozen=True)
class SnapshotResult:
    """Paths and identity for one accepted snapshot observation."""

    content_hash: str
    snapshot_path: Path
    metadata_path: Path
    outcome: SnapshotOutcome


def hash_content(content: bytes) -> str:
    """Return the SHA-256 of the exact response bytes."""

    return hashlib.sha256(content).hexdigest()


def _utc_isoformat(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("retrieved_at must include timezone information")
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _normalized_ticker(company_ticker: str | None) -> str | None:
    if company_ticker is None:
        return None
    ticker = company_ticker.strip().upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9.-]*", ticker):
        raise ValueError("company_ticker must be a valid uppercase ticker")
    return ticker


class SnapshotStore:
    """Persist source bytes once and append an immutable event for every attempt."""

    def __init__(
        self,
        *,
        data_root: Path,
        event_id_factory: Callable[[], str] | None = None,
        temporary_id_factory: Callable[[], str] | None = None,
    ) -> None:
        self._data_root = data_root
        self._raw_root = data_root / "raw"
        self._metadata_root = data_root / "metadata" / "ingestion_observations"
        self._event_id_factory = event_id_factory or (lambda: uuid4().hex)
        self._temporary_id_factory = temporary_id_factory or (lambda: uuid4().hex)
        self._lock = threading.Lock()

    def persist(
        self,
        response: SecResponse,
        *,
        run_id: str,
        company_ticker: str | None = None,
    ) -> SnapshotResult:
        """Validate and persist a response without overwriting prior evidence."""

        normalized_run_id = run_id.strip()
        if not normalized_run_id:
            raise ValueError("run_id must not be empty")
        ticker = _normalized_ticker(company_ticker)
        retrieved_at = _utc_isoformat(response.retrieved_at)
        retrieval_date = response.retrieved_at.astimezone(UTC).date().isoformat()
        event_id = self._new_event_id()
        content_hash = hash_content(response.content)

        with self._lock:
            try:
                payload = self._parse_and_validate(response)
            except SnapshotValidationError:
                company_cik = self._best_effort_cik(response.source, response.content)
                self._write_observation(
                    observation_id=event_id,
                    run_id=normalized_run_id,
                    response=response,
                    retrieved_at=retrieved_at,
                    retrieval_date=retrieval_date,
                    content_hash=content_hash,
                    company_cik=company_cik,
                    company_ticker=ticker,
                    snapshot_path=None,
                    schema_status=SchemaValidationStatus.REJECTED,
                    error_classification="malformed_source_payload",
                    outcome=SnapshotOutcome.REJECTED,
                )
                raise

            company_cik = self._company_cik(response.source, payload)
            company_key = company_cik or "universe"
            company_root = self._raw_root / response.source.value / company_key
            try:
                existing_path = self._find_existing_snapshot(
                    company_root=company_root,
                    content_hash=content_hash,
                    content=response.content,
                )
            except SnapshotCollisionError:
                self._write_observation(
                    observation_id=event_id,
                    run_id=normalized_run_id,
                    response=response,
                    retrieved_at=retrieved_at,
                    retrieval_date=retrieval_date,
                    content_hash=content_hash,
                    company_cik=company_cik,
                    company_ticker=ticker,
                    snapshot_path=None,
                    schema_status=SchemaValidationStatus.ACCEPTED,
                    error_classification="content_hash_collision",
                    outcome=SnapshotOutcome.REJECTED,
                )
                raise
            if existing_path is not None:
                metadata_path = self._write_observation(
                    observation_id=event_id,
                    run_id=normalized_run_id,
                    response=response,
                    retrieved_at=retrieved_at,
                    retrieval_date=retrieval_date,
                    content_hash=content_hash,
                    company_cik=company_cik,
                    company_ticker=ticker,
                    snapshot_path=existing_path,
                    schema_status=SchemaValidationStatus.ACCEPTED,
                    error_classification=None,
                    outcome=SnapshotOutcome.UNCHANGED,
                )
                return SnapshotResult(
                    content_hash=content_hash,
                    snapshot_path=existing_path,
                    metadata_path=metadata_path,
                    outcome=SnapshotOutcome.UNCHANGED,
                )

            snapshot_path = company_root / retrieval_date / f"{content_hash}.json"
            try:
                self._atomic_write_new(
                    snapshot_path,
                    response.content,
                    collision_error=SnapshotCollisionError,
                    collision_message=f"content hash collision at {snapshot_path}",
                )
            except SnapshotCollisionError:
                self._write_observation(
                    observation_id=event_id,
                    run_id=normalized_run_id,
                    response=response,
                    retrieved_at=retrieved_at,
                    retrieval_date=retrieval_date,
                    content_hash=content_hash,
                    company_cik=company_cik,
                    company_ticker=ticker,
                    snapshot_path=None,
                    schema_status=SchemaValidationStatus.ACCEPTED,
                    error_classification="content_hash_collision",
                    outcome=SnapshotOutcome.REJECTED,
                )
                raise

            metadata_path = self._write_observation(
                observation_id=event_id,
                run_id=normalized_run_id,
                response=response,
                retrieved_at=retrieved_at,
                retrieval_date=retrieval_date,
                content_hash=content_hash,
                company_cik=company_cik,
                company_ticker=ticker,
                snapshot_path=snapshot_path,
                schema_status=SchemaValidationStatus.ACCEPTED,
                error_classification=None,
                outcome=SnapshotOutcome.STORED,
            )
            return SnapshotResult(
                content_hash=content_hash,
                snapshot_path=snapshot_path,
                metadata_path=metadata_path,
                outcome=SnapshotOutcome.STORED,
            )

    def _new_event_id(self) -> str:
        event_id = self._event_id_factory()
        if not re.fullmatch(r"[A-Za-z0-9_-]+", event_id):
            raise ValueError(
                "event identifier must contain only letters, digits, hyphens, or underscores"
            )
        return event_id

    @staticmethod
    def _parse_and_validate(response: SecResponse) -> dict[str, Any]:
        try:
            payload = json.loads(response.content)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise SnapshotValidationError("response bytes are not valid JSON") from error
        try:
            validate_sec_payload(response.source, payload)
        except ValidationError as error:
            raise SnapshotValidationError(
                f"{response.source.value} response failed schema validation"
            ) from error
        if not isinstance(payload, dict):
            raise SnapshotValidationError("SEC response must be a JSON object")
        if payload != response.payload:
            raise SnapshotValidationError(
                "validated response payload does not match response bytes"
            )
        return payload

    @staticmethod
    def _company_cik(source: SecSource, payload: dict[str, Any]) -> str | None:
        if source is SecSource.COMPANY_TICKERS_EXCHANGE:
            return None
        return format_cik(payload["cik"])

    @staticmethod
    def _best_effort_cik(source: SecSource, content: bytes) -> str | None:
        if source is SecSource.COMPANY_TICKERS_EXCHANGE:
            return None
        try:
            payload = json.loads(content)
            if isinstance(payload, dict) and "cik" in payload:
                return format_cik(payload["cik"])
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError, TypeError):
            return None
        return None

    @staticmethod
    def _find_existing_snapshot(
        *,
        company_root: Path,
        content_hash: str,
        content: bytes,
    ) -> Path | None:
        for existing_path in sorted(company_root.glob(f"*/{content_hash}.json")):
            if existing_path.read_bytes() != content:
                raise SnapshotCollisionError(f"content hash collision at {existing_path}")
            return existing_path
        return None

    def _write_observation(
        self,
        *,
        observation_id: str,
        run_id: str,
        response: SecResponse,
        retrieved_at: str,
        retrieval_date: str,
        content_hash: str,
        company_cik: str | None,
        company_ticker: str | None,
        snapshot_path: Path | None,
        schema_status: SchemaValidationStatus,
        error_classification: str | None,
        outcome: SnapshotOutcome,
    ) -> Path:
        relative_snapshot = (
            snapshot_path.relative_to(self._data_root).as_posix()
            if snapshot_path is not None
            else None
        )
        observation: ObservationRecord = {
            "schema_version": 1,
            "observation_id": observation_id,
            "run_id": run_id,
            "source": response.source.value,
            "source_url": response.url,
            "http_status": response.status_code,
            "retrieved_at": retrieved_at,
            "content_hash": content_hash,
            "company_cik": company_cik,
            "company_ticker": company_ticker,
            "snapshot_path": relative_snapshot,
            "schema_validation_status": schema_status.value,
            "error_classification": error_classification,
            "outcome": outcome.value,
        }
        metadata_path = self._metadata_root / retrieval_date / f"{observation_id}.json"
        serialized = (json.dumps(observation, indent=2) + "\n").encode()
        self._atomic_write_new(
            metadata_path,
            serialized,
            collision_error=MetadataCollisionError,
            collision_message=f"metadata event already exists: {metadata_path}",
        )
        return metadata_path

    def _atomic_write_new(
        self,
        target: Path,
        content: bytes,
        *,
        collision_error: type[SnapshotError],
        collision_message: str,
    ) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            raise collision_error(collision_message)

        temporary_path: Path | None = None
        temporary_file = None
        for _ in range(10):
            candidate = target.with_name(f".{target.name}.{self._temporary_id_factory()}.tmp")
            try:
                temporary_file = candidate.open("xb")
            except FileExistsError:
                continue
            temporary_path = candidate
            break
        if temporary_path is None or temporary_file is None:
            raise SnapshotError(f"unable to allocate temporary file for {target}")

        try:
            with temporary_file:
                temporary_file.write(content)
                temporary_file.flush()
                os.fsync(temporary_file.fileno())
            if target.exists():
                raise collision_error(collision_message)
            os.replace(temporary_path, target)
        finally:
            temporary_path.unlink(missing_ok=True)
