"""Normalize validated SEC snapshots into deterministic typed Parquet datasets."""

from __future__ import annotations

import json
import os
import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from pathlib import Path
from typing import Any
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import ValidationError

from ingestion.config import load_governed_config
from ingestion.schemas import GovernedConfig, SecSource, validate_sec_payload
from ingestion.sec_client import format_cik
from ingestion.snapshots import hash_content

FACT_VALUE_TYPE = pa.decimal128(38, 9)

FILING_SCHEMA = pa.schema(
    [
        pa.field("company_cik", pa.string(), nullable=False),
        pa.field("company_ticker", pa.string(), nullable=False),
        pa.field("accession_number", pa.string(), nullable=False),
        pa.field("form", pa.string(), nullable=False),
        pa.field("filed_date", pa.date32(), nullable=False),
        pa.field("accepted_at", pa.timestamp("us", tz="UTC")),
        pa.field("report_date", pa.date32(), nullable=False),
        pa.field("primary_document", pa.string(), nullable=False),
        pa.field("is_amendment", pa.bool_(), nullable=False),
        pa.field("source_snapshot", pa.string(), nullable=False),
        pa.field("source_content_hash", pa.string(), nullable=False),
        pa.field("ingestion_run_id", pa.string(), nullable=False),
    ]
)

FACT_SCHEMA = pa.schema(
    [
        pa.field("company_cik", pa.string(), nullable=False),
        pa.field("company_ticker", pa.string(), nullable=False),
        pa.field("taxonomy", pa.string(), nullable=False),
        pa.field("concept", pa.string(), nullable=False),
        pa.field("unit", pa.string(), nullable=False),
        pa.field("value", FACT_VALUE_TYPE, nullable=False),
        pa.field("value_text", pa.string(), nullable=False),
        pa.field("start_date", pa.date32()),
        pa.field("end_date", pa.date32(), nullable=False),
        pa.field("fiscal_year", pa.int32()),
        pa.field("fiscal_period", pa.string()),
        pa.field("form", pa.string(), nullable=False),
        pa.field("filed_date", pa.date32(), nullable=False),
        pa.field("accession_number", pa.string(), nullable=False),
        pa.field("frame", pa.string()),
        pa.field("source_snapshot", pa.string(), nullable=False),
        pa.field("source_content_hash", pa.string(), nullable=False),
        pa.field("ingestion_run_id", pa.string(), nullable=False),
    ]
)

REJECTION_SCHEMA = pa.schema(
    [
        pa.field("company_cik", pa.string()),
        pa.field("company_ticker", pa.string()),
        pa.field("source", pa.string(), nullable=False),
        pa.field("record_type", pa.string(), nullable=False),
        pa.field("reason_code", pa.string(), nullable=False),
        pa.field("reason_detail", pa.string(), nullable=False),
        pa.field("taxonomy", pa.string()),
        pa.field("concept", pa.string()),
        pa.field("unit", pa.string()),
        pa.field("accession_number", pa.string()),
        pa.field("raw_record_json", pa.string(), nullable=False),
        pa.field("source_snapshot", pa.string(), nullable=False),
        pa.field("source_content_hash", pa.string(), nullable=False),
        pa.field("ingestion_run_id", pa.string(), nullable=False),
    ]
)


class NormalizationError(RuntimeError):
    """A snapshot cannot be safely normalized with its declared lineage."""


class ParquetWriteOutcome(StrEnum):
    """Result of publishing one logical Parquet partition."""

    WRITTEN = "written"
    REPLACED = "replaced"
    REUSED = "reused"


@dataclass(frozen=True)
class SnapshotProvenance:
    """Immutable source identity required by every normalized record."""

    source: SecSource
    snapshot_path: Path
    content_hash: str
    run_id: str


@dataclass(frozen=True)
class FilingRecord:
    company_cik: str
    company_ticker: str
    accession_number: str
    form: str
    filed_date: date
    accepted_at: datetime | None
    report_date: date
    primary_document: str
    is_amendment: bool
    source_snapshot: Path
    source_content_hash: str
    ingestion_run_id: str


@dataclass(frozen=True)
class FactRecord:
    company_cik: str
    company_ticker: str
    taxonomy: str
    concept: str
    unit: str
    value: Decimal
    value_text: str
    start_date: date | None
    end_date: date
    fiscal_year: int | None
    fiscal_period: str | None
    form: str
    filed_date: date
    accession_number: str
    frame: str | None
    source_snapshot: Path
    source_content_hash: str
    ingestion_run_id: str


@dataclass(frozen=True)
class RejectionRecord:
    company_cik: str | None
    company_ticker: str | None
    source: str
    record_type: str
    reason_code: str
    reason_detail: str
    taxonomy: str | None
    concept: str | None
    unit: str | None
    accession_number: str | None
    raw_record_json: str
    source_snapshot: Path
    source_content_hash: str
    ingestion_run_id: str


@dataclass(frozen=True)
class NormalizedBatch:
    filings: tuple[FilingRecord, ...]
    facts: tuple[FactRecord, ...]
    rejections: tuple[RejectionRecord, ...]


NormalizedRecord = FilingRecord | FactRecord | RejectionRecord


@dataclass(frozen=True)
class ParquetArtifact:
    dataset: str
    company_ticker: str
    path: Path
    content_hash: str
    row_count: int
    outcome: ParquetWriteOutcome


@dataclass(frozen=True)
class ParquetWriteResult:
    artifacts: tuple[ParquetArtifact, ...]


def normalize_snapshots(
    snapshots: Iterable[SnapshotProvenance],
    *,
    config: GovernedConfig | None = None,
) -> NormalizedBatch:
    """Normalize source snapshots while preserving reported records and lineage."""

    governed_config = config or load_governed_config()
    companies_by_cik = {company.cik: company for company in governed_config.companies}
    expected_units = _expected_units(governed_config)
    filings: list[FilingRecord] = []
    facts: list[FactRecord] = []
    rejections: list[RejectionRecord] = []

    for provenance in snapshots:
        run_id = provenance.run_id.strip()
        if not run_id:
            raise NormalizationError("ingestion run ID must not be empty")
        content = provenance.snapshot_path.read_bytes()
        actual_hash = hash_content(content)
        if actual_hash != provenance.content_hash:
            raise NormalizationError(
                f"snapshot content hash does not match lineage: {provenance.snapshot_path}"
            )
        payload = _parse_snapshot(provenance, content)
        if provenance.source is SecSource.COMPANY_TICKERS_EXCHANGE:
            continue

        company_cik = format_cik(payload["cik"])
        try:
            company_ticker = companies_by_cik[company_cik].ticker
        except KeyError as error:
            raise NormalizationError(
                f"snapshot CIK is outside the approved universe: {company_cik}"
            ) from error

        if provenance.source is SecSource.SUBMISSIONS:
            new_filings, new_rejections = _normalize_submissions(
                payload,
                provenance,
                company_cik,
                company_ticker,
            )
            filings.extend(new_filings)
            rejections.extend(new_rejections)
        elif provenance.source is SecSource.COMPANY_FACTS:
            new_facts, new_rejections = _normalize_company_facts(
                payload,
                provenance,
                company_cik,
                company_ticker,
                expected_units,
            )
            facts.extend(new_facts)
            rejections.extend(new_rejections)
        else:
            raise NormalizationError(f"unsupported SEC source: {provenance.source}")

    filings.sort(key=_filing_sort_key)
    facts.sort(key=_fact_sort_key)
    rejections.sort(key=_rejection_sort_key)
    return NormalizedBatch(tuple(filings), tuple(facts), tuple(rejections))


def _parse_snapshot(provenance: SnapshotProvenance, content: bytes) -> dict[str, Any]:
    try:
        payload = json.loads(content, parse_float=Decimal)
        validate_sec_payload(provenance.source, payload)
    except (UnicodeDecodeError, json.JSONDecodeError, ValidationError) as error:
        raise NormalizationError(
            f"snapshot failed source validation: {provenance.snapshot_path}"
        ) from error
    if not isinstance(payload, dict):
        raise NormalizationError(f"snapshot must contain a JSON object: {provenance.snapshot_path}")
    return payload


def _expected_units(config: GovernedConfig) -> dict[tuple[str, str, str], set[str]]:
    result: dict[tuple[str, str, str], set[str]] = defaultdict(set)
    for mapping in config.mappings:
        result[(mapping.company_ticker, mapping.taxonomy, mapping.concept)].add(mapping.unit)
    return dict(result)


def _normalize_submissions(
    payload: dict[str, Any],
    provenance: SnapshotProvenance,
    company_cik: str,
    company_ticker: str,
) -> tuple[list[FilingRecord], list[RejectionRecord]]:
    recent = payload["filings"]["recent"]
    required_fields = (
        "accessionNumber",
        "form",
        "filingDate",
        "acceptanceDateTime",
        "reportDate",
        "primaryDocument",
    )
    row_count = max((len(recent.get(field, [])) for field in required_fields), default=0)
    filings: list[FilingRecord] = []
    rejections: list[RejectionRecord] = []

    for index in range(row_count):
        record = {
            field: values[index] if isinstance(values, list) and index < len(values) else None
            for field, values in recent.items()
        }
        missing = [field for field in required_fields if record.get(field) in (None, "")]
        if missing:
            rejections.append(
                _rejection(
                    provenance,
                    company_cik,
                    company_ticker,
                    "filing",
                    "missing_required_field",
                    f"missing required filing fields: {', '.join(sorted(missing))}",
                    record,
                    accession_number=_optional_text(record.get("accessionNumber")),
                )
            )
            continue
        try:
            accession_number = str(record["accessionNumber"])
            if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession_number):
                raise ValueError("invalid accession number")
            filed_date = _parse_date(record["filingDate"])
            accepted_at = _parse_timestamp(record["acceptanceDateTime"])
            report_date = _parse_date(record["reportDate"])
        except ValueError as error:
            rejections.append(
                _rejection(
                    provenance,
                    company_cik,
                    company_ticker,
                    "filing",
                    "invalid_filing_field",
                    str(error),
                    record,
                    accession_number=_optional_text(record.get("accessionNumber")),
                )
            )
            continue

        form = str(record["form"])
        filings.append(
            FilingRecord(
                company_cik=company_cik,
                company_ticker=company_ticker,
                accession_number=accession_number,
                form=form,
                filed_date=filed_date,
                accepted_at=accepted_at,
                report_date=report_date,
                primary_document=str(record["primaryDocument"]),
                is_amendment=form.endswith("/A"),
                source_snapshot=provenance.snapshot_path,
                source_content_hash=provenance.content_hash,
                ingestion_run_id=provenance.run_id,
            )
        )
    return filings, rejections


def _normalize_company_facts(
    payload: dict[str, Any],
    provenance: SnapshotProvenance,
    company_cik: str,
    company_ticker: str,
    expected_units: dict[tuple[str, str, str], set[str]],
) -> tuple[list[FactRecord], list[RejectionRecord]]:
    facts: list[FactRecord] = []
    rejections: list[RejectionRecord] = []
    for taxonomy, concepts in payload["facts"].items():
        if not isinstance(concepts, dict):
            continue
        for concept, concept_payload in concepts.items():
            if not isinstance(concept_payload, dict):
                continue
            units = concept_payload.get("units", {})
            if not isinstance(units, dict):
                rejections.append(
                    _rejection(
                        provenance,
                        company_cik,
                        company_ticker,
                        "fact",
                        "invalid_units_shape",
                        "concept units must be a JSON object",
                        {"concept_payload": concept_payload},
                        taxonomy=taxonomy,
                        concept=concept,
                    )
                )
                continue
            for unit, unit_facts in units.items():
                if not isinstance(unit_facts, list):
                    rejections.append(
                        _rejection(
                            provenance,
                            company_cik,
                            company_ticker,
                            "fact",
                            "invalid_unit_facts_shape",
                            "unit facts must be a JSON array",
                            {"unit_facts": unit_facts},
                            taxonomy=taxonomy,
                            concept=concept,
                            unit=unit,
                        )
                    )
                    continue
                for record in unit_facts:
                    if not isinstance(record, dict):
                        rejections.append(
                            _rejection(
                                provenance,
                                company_cik,
                                company_ticker,
                                "fact",
                                "invalid_record_shape",
                                "fact record must be a JSON object",
                                {"record": record},
                                taxonomy=taxonomy,
                                concept=concept,
                                unit=unit,
                            )
                        )
                        continue
                    normalized, rejection = _normalize_fact_record(
                        record,
                        provenance,
                        company_cik,
                        company_ticker,
                        taxonomy,
                        concept,
                        unit,
                    )
                    if rejection is not None:
                        rejections.append(rejection)
                        continue
                    assert normalized is not None
                    facts.append(normalized)

                    allowed_units = expected_units.get((company_ticker, taxonomy, concept))
                    if allowed_units and unit not in allowed_units:
                        rejections.append(
                            _rejection(
                                provenance,
                                company_cik,
                                company_ticker,
                                "fact",
                                "incompatible_mapped_unit",
                                f"expected {', '.join(sorted(allowed_units))}; received {unit}",
                                record,
                                taxonomy=taxonomy,
                                concept=concept,
                                unit=unit,
                                accession_number=normalized.accession_number,
                            )
                        )
    return facts, rejections


def _normalize_fact_record(
    record: dict[str, Any],
    provenance: SnapshotProvenance,
    company_cik: str,
    company_ticker: str,
    taxonomy: str,
    concept: str,
    unit: str,
) -> tuple[FactRecord | None, RejectionRecord | None]:
    required_fields = ("end", "val", "accn", "form", "filed")
    missing = [field for field in required_fields if record.get(field) in (None, "")]
    if missing:
        return None, _rejection(
            provenance,
            company_cik,
            company_ticker,
            "fact",
            "missing_required_field",
            f"missing required fact fields: {', '.join(sorted(missing))}",
            record,
            taxonomy=taxonomy,
            concept=concept,
            unit=unit,
            accession_number=_optional_text(record.get("accn")),
        )

    try:
        accession_number = str(record["accn"])
        if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession_number):
            raise ValueError("invalid accession number")
        start_date = _parse_date(record["start"]) if record.get("start") else None
        end_date = _parse_date(record["end"])
        filed_date = _parse_date(record["filed"])
        fiscal_year = _optional_int(record.get("fy"))
        value, value_text = _lossless_decimal(record["val"])
    except ValueError as error:
        reason_code = (
            "unsupported_numeric_precision"
            if "numeric precision" in str(error)
            else "invalid_fact_field"
        )
        return None, _rejection(
            provenance,
            company_cik,
            company_ticker,
            "fact",
            reason_code,
            str(error),
            record,
            taxonomy=taxonomy,
            concept=concept,
            unit=unit,
            accession_number=_optional_text(record.get("accn")),
        )

    return (
        FactRecord(
            company_cik=company_cik,
            company_ticker=company_ticker,
            taxonomy=taxonomy,
            concept=concept,
            unit=unit,
            value=value,
            value_text=value_text,
            start_date=start_date,
            end_date=end_date,
            fiscal_year=fiscal_year,
            fiscal_period=_optional_text(record.get("fp")),
            form=str(record["form"]),
            filed_date=filed_date,
            accession_number=accession_number,
            frame=_optional_text(record.get("frame")),
            source_snapshot=provenance.snapshot_path,
            source_content_hash=provenance.content_hash,
            ingestion_run_id=provenance.run_id,
        ),
        None,
    )


def _lossless_decimal(value: object) -> tuple[Decimal, str]:
    if isinstance(value, bool) or not isinstance(value, (int, Decimal)):
        raise ValueError("fact value must be numeric")
    value_text = str(value)
    try:
        decimal_value = Decimal(value_text)
    except InvalidOperation as error:
        raise ValueError("fact value must be numeric") from error
    if not decimal_value.is_finite():
        raise ValueError("fact value must be finite")

    normalized = decimal_value.normalize() if decimal_value else Decimal(0)
    exponent = normalized.as_tuple().exponent
    if not isinstance(exponent, int):
        raise ValueError("fact value must be finite")
    fractional_digits = max(-exponent, 0)
    integer_digits = max(normalized.adjusted() + 1, 0) if normalized else 1
    if fractional_digits > 9 or integer_digits > 29:
        raise ValueError("numeric precision exceeds decimal(38,9) without loss")
    return decimal_value, value_text


def _parse_date(value: object) -> date:
    try:
        return date.fromisoformat(str(value))
    except ValueError as error:
        raise ValueError(f"invalid ISO date: {value}") from error


def _parse_timestamp(value: object) -> datetime:
    raw_value = str(value).replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(raw_value)
    except ValueError as error:
        raise ValueError(f"invalid ISO timestamp: {value}") from error
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"timestamp must include timezone: {value}")
    return parsed.astimezone(UTC)


def _optional_int(value: object) -> int | None:
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        raise ValueError("fiscal year must be an integer")
    try:
        return int(str(value))
    except ValueError as error:
        raise ValueError(f"fiscal year must be an integer: {value}") from error


def _optional_text(value: object) -> str | None:
    return None if value in (None, "") else str(value)


def _rejection(
    provenance: SnapshotProvenance,
    company_cik: str | None,
    company_ticker: str | None,
    record_type: str,
    reason_code: str,
    reason_detail: str,
    raw_record: dict[str, Any],
    *,
    taxonomy: str | None = None,
    concept: str | None = None,
    unit: str | None = None,
    accession_number: str | None = None,
) -> RejectionRecord:
    return RejectionRecord(
        company_cik=company_cik,
        company_ticker=company_ticker,
        source=provenance.source.value,
        record_type=record_type,
        reason_code=reason_code,
        reason_detail=reason_detail,
        taxonomy=taxonomy,
        concept=concept,
        unit=unit,
        accession_number=accession_number,
        raw_record_json=json.dumps(
            raw_record,
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        ),
        source_snapshot=provenance.snapshot_path,
        source_content_hash=provenance.content_hash,
        ingestion_run_id=provenance.run_id,
    )


def _filing_sort_key(record: FilingRecord) -> tuple[object, ...]:
    return (record.company_ticker, record.accession_number, record.filed_date)


def _fact_sort_key(record: FactRecord) -> tuple[object, ...]:
    return (
        record.company_ticker,
        record.taxonomy,
        record.concept,
        record.unit,
        record.start_date or date.min,
        record.end_date,
        record.accession_number,
        record.value,
    )


def _rejection_sort_key(record: RejectionRecord) -> tuple[object, ...]:
    return (
        record.company_ticker or "",
        record.record_type,
        record.reason_code,
        record.taxonomy or "",
        record.concept or "",
        record.accession_number or "",
        record.raw_record_json,
    )


def write_normalized_parquet(batch: NormalizedBatch, output_root: Path) -> ParquetWriteResult:
    """Write stable company partitions, replacing or reusing each logical file."""

    datasets: tuple[tuple[str, Iterable[NormalizedRecord], pa.Schema], ...] = (
        ("filings", batch.filings, FILING_SCHEMA),
        ("facts", batch.facts, FACT_SCHEMA),
        ("rejections", batch.rejections, REJECTION_SCHEMA),
    )
    artifacts: list[ParquetArtifact] = []
    for dataset, records, schema in datasets:
        by_company: dict[str, list[NormalizedRecord]] = defaultdict(list)
        for record in records:
            ticker = getattr(record, "company_ticker", None) or "UNKNOWN"
            by_company[ticker].append(record)
        for ticker, partition_records in sorted(by_company.items()):
            rows = [_record_to_arrow_row(record) for record in partition_records]
            table = pa.Table.from_pylist(rows, schema=schema)
            path = output_root / dataset / f"company_ticker={ticker}" / "part-00000.parquet"
            artifacts.append(_write_parquet_partition(dataset, ticker, path, table))
    return ParquetWriteResult(tuple(artifacts))


def _record_to_arrow_row(record: NormalizedRecord) -> dict[str, Any]:
    row = asdict(record)
    source_snapshot = row.get("source_snapshot")
    if isinstance(source_snapshot, Path):
        row["source_snapshot"] = source_snapshot.as_posix()
    return row


def _write_parquet_partition(
    dataset: str,
    company_ticker: str,
    path: Path,
    table: pa.Table,
) -> ParquetArtifact:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        pq.write_table(
            table,
            temporary_path,
            compression="zstd",
            compression_level=3,
            use_dictionary=False,
            write_statistics=True,
            version="2.6",
            data_page_version="1.0",
        )
        content = temporary_path.read_bytes()
        content_hash = hash_content(content)
        if path.exists() and hash_content(path.read_bytes()) == content_hash:
            outcome = ParquetWriteOutcome.REUSED
        else:
            outcome = ParquetWriteOutcome.REPLACED if path.exists() else ParquetWriteOutcome.WRITTEN
            os.replace(temporary_path, path)
        return ParquetArtifact(
            dataset=dataset,
            company_ticker=company_ticker,
            path=path,
            content_hash=content_hash,
            row_count=table.num_rows,
            outcome=outcome,
        )
    finally:
        temporary_path.unlink(missing_ok=True)
