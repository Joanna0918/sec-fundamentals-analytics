"""Dagster assets for the approved SEC source-to-Parquet ingestion graph."""

import sys
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dagster import (
    AssetExecutionContext,
    Backoff,
    Failure,
    MetadataValue,
    Output,
    ResourceParam,
    RetryPolicy,
    asset,
)

from ingestion.config import load_governed_config
from ingestion.normalize import (
    NormalizationError,
    NormalizedBatch,
    ParquetWriteResult,
    SnapshotProvenance,
    normalize_snapshots,
    write_normalized_parquet,
)
from ingestion.schemas import CompanyConfig, GovernedConfig, SecSource
from ingestion.sec_client import SecPayloadError, SecResponse, SecRetryExhaustedError, format_cik
from ingestion.snapshots import SnapshotError, SnapshotOutcome, SnapshotResult, SnapshotStore
from orchestration.publication import (
    CandidateBuildError,
    CandidateDatabase,
    PublicationError,
    PublicationResult,
    ValidatedCandidate,
    ValidationError,
    build_candidate_database,
    publish_candidate,
    record_failure,
    validate_candidate,
)
from orchestration.resources import IngestionPaths, RuntimeContext, SecGateway

NETWORK_RETRY_POLICY = RetryPolicy(max_retries=2, delay=1, backoff=Backoff.EXPONENTIAL)


class CompanyUniverseError(RuntimeError):
    """The SEC association file disagrees with the governed company universe."""


@dataclass(frozen=True)
class SourceObservation:
    company_ticker: str | None
    company_cik: str | None
    source_url: str
    snapshot_path: Path
    metadata_path: Path
    content_hash: str
    outcome: SnapshotOutcome


@dataclass(frozen=True)
class CompanyUniverseBatch:
    config: GovernedConfig
    observation: SourceObservation


@dataclass(frozen=True)
class RawSnapshotBatch:
    source: SecSource
    snapshots: tuple[SnapshotProvenance, ...]
    observations: tuple[SourceObservation, ...]


@dataclass(frozen=True)
class NormalizedParquetBatch:
    records: NormalizedBatch
    write_result: ParquetWriteResult


def _observation(
    response: SecResponse,
    result: SnapshotResult,
    *,
    company: CompanyConfig | None,
) -> SourceObservation:
    return SourceObservation(
        company_ticker=company.ticker if company else None,
        company_cik=company.cik if company else None,
        source_url=response.url,
        snapshot_path=result.snapshot_path,
        metadata_path=result.metadata_path,
        content_hash=result.content_hash,
        outcome=result.outcome,
    )


def _validate_company_universe(response: SecResponse, config: GovernedConfig) -> None:
    fields = response.payload["fields"]
    rows = response.payload["data"]
    positions = {str(field): index for index, field in enumerate(fields)}
    source_companies = {
        str(row[positions["ticker"]]).upper(): (
            format_cik(row[positions["cik"]]),
            str(row[positions["exchange"]]),
        )
        for row in rows
    }
    mismatches = [
        company.ticker
        for company in config.companies
        if source_companies.get(company.ticker) != (company.cik, company.exchange)
    ]
    if mismatches:
        raise CompanyUniverseError(
            "SEC company universe disagrees with governed configuration: "
            + ", ".join(sorted(mismatches))
        )


def _immediate_failure(error: Exception, classification: str) -> Failure:
    return Failure(
        description=str(error),
        metadata={"error_classification": classification},
        allow_retries=False,
    )


def _recorded_failure(
    error: Exception,
    classification: str,
    *,
    context: AssetExecutionContext,
    paths: IngestionPaths,
    runtime: RuntimeContext,
    allow_retries: bool = False,
) -> Failure:
    asset_context = context.asset_key.to_user_string()
    record_failure(
        metadata_root=paths.metadata_root,
        run_id=runtime.resolve_run_id(context),
        failure_class=classification,
        failed_asset_context=asset_context,
        error=error,
        recorded_at=runtime.now(),
    )
    return Failure(
        description=str(error),
        metadata={
            "error_classification": classification,
            "failed_asset_context": asset_context,
        },
        allow_retries=allow_retries,
    )


def _source_metadata(
    observations: tuple[SourceObservation, ...],
    *,
    elapsed_seconds: float,
) -> dict[str, Any]:
    outcomes = Counter(observation.outcome for observation in observations)
    return {
        "companies": MetadataValue.json(
            sorted(
                observation.company_ticker
                for observation in observations
                if observation.company_ticker is not None
            )
        ),
        "urls": MetadataValue.json([observation.source_url for observation in observations]),
        "snapshot_hashes": MetadataValue.json(
            [observation.content_hash for observation in observations]
        ),
        "snapshot_paths": MetadataValue.json(
            [observation.snapshot_path.as_posix() for observation in observations]
        ),
        "records_accepted": len(observations),
        "records_rejected": 0,
        "stored_count": outcomes[SnapshotOutcome.STORED],
        "unchanged_count": outcomes[SnapshotOutcome.UNCHANGED],
        "elapsed_seconds": elapsed_seconds,
    }


@asset(group_name="ingestion", retry_policy=NETWORK_RETRY_POLICY)
def company_universe(
    context: AssetExecutionContext,
    sec_gateway: ResourceParam[SecGateway],
    paths: ResourceParam[IngestionPaths],
    runtime: ResourceParam[RuntimeContext],
) -> Output[CompanyUniverseBatch]:
    """Validate and preserve the SEC association evidence for the fixed universe."""

    started_at = runtime.monotonic()
    run_id = runtime.resolve_run_id(context)
    try:
        config = load_governed_config()
        response = sec_gateway.get_company_tickers()
        _validate_company_universe(response, config)
        result = SnapshotStore(data_root=paths.data_root).persist(response, run_id=run_id)
    except SecRetryExhaustedError as error:
        raise _recorded_failure(
            error,
            "sec_or_network_availability_failure",
            context=context,
            paths=paths,
            runtime=runtime,
            allow_retries=True,
        ) from error
    except SecPayloadError as error:
        raise _recorded_failure(
            error,
            "malformed_source_payload",
            context=context,
            paths=paths,
            runtime=runtime,
        ) from error
    except (CompanyUniverseError, SnapshotError, ValueError) as error:
        raise _recorded_failure(
            error,
            "malformed_source_payload",
            context=context,
            paths=paths,
            runtime=runtime,
        ) from error

    observation = _observation(response, result, company=None)
    metadata = _source_metadata((observation,), elapsed_seconds=runtime.monotonic() - started_at)
    metadata["companies"] = MetadataValue.json(
        sorted(company.ticker for company in config.companies)
    )
    return Output(CompanyUniverseBatch(config, observation), metadata=metadata)


def _materialize_company_source(
    *,
    context: AssetExecutionContext,
    universe: CompanyUniverseBatch,
    paths: IngestionPaths,
    runtime: RuntimeContext,
    source: SecSource,
    fetch: Callable[[int | str], SecResponse],
) -> Output[RawSnapshotBatch]:
    started_at = runtime.monotonic()
    run_id = runtime.resolve_run_id(context)
    store = SnapshotStore(data_root=paths.data_root)
    observations: list[SourceObservation] = []
    snapshots: list[SnapshotProvenance] = []
    try:
        for company in sorted(universe.config.companies, key=lambda item: item.ticker):
            response = fetch(company.cik)
            result = store.persist(response, run_id=run_id, company_ticker=company.ticker)
            observations.append(_observation(response, result, company=company))
            snapshots.append(
                SnapshotProvenance(
                    source=source,
                    snapshot_path=result.snapshot_path,
                    content_hash=result.content_hash,
                    run_id=run_id,
                )
            )
    except SecRetryExhaustedError as error:
        raise _recorded_failure(
            error,
            "sec_or_network_availability_failure",
            context=context,
            paths=paths,
            runtime=runtime,
            allow_retries=True,
        ) from error
    except SecPayloadError as error:
        raise _recorded_failure(
            error,
            "malformed_source_payload",
            context=context,
            paths=paths,
            runtime=runtime,
        ) from error
    except (SnapshotError, ValueError) as error:
        raise _recorded_failure(
            error,
            "malformed_source_payload",
            context=context,
            paths=paths,
            runtime=runtime,
        ) from error

    observation_tuple = tuple(observations)
    return Output(
        RawSnapshotBatch(source, tuple(snapshots), observation_tuple),
        metadata=_source_metadata(
            observation_tuple,
            elapsed_seconds=runtime.monotonic() - started_at,
        ),
    )


@asset(group_name="ingestion", retry_policy=NETWORK_RETRY_POLICY)
def sec_submissions_raw(
    context: AssetExecutionContext,
    company_universe: CompanyUniverseBatch,
    sec_gateway: ResourceParam[SecGateway],
    paths: ResourceParam[IngestionPaths],
    runtime: ResourceParam[RuntimeContext],
) -> Output[RawSnapshotBatch]:
    """Fetch and preserve submissions snapshots for every governed company."""

    return _materialize_company_source(
        context=context,
        universe=company_universe,
        paths=paths,
        runtime=runtime,
        source=SecSource.SUBMISSIONS,
        fetch=sec_gateway.get_submissions,
    )


@asset(group_name="ingestion", retry_policy=NETWORK_RETRY_POLICY)
def sec_companyfacts_raw(
    context: AssetExecutionContext,
    company_universe: CompanyUniverseBatch,
    sec_gateway: ResourceParam[SecGateway],
    paths: ResourceParam[IngestionPaths],
    runtime: ResourceParam[RuntimeContext],
) -> Output[RawSnapshotBatch]:
    """Fetch and preserve company-facts snapshots for every governed company."""

    return _materialize_company_source(
        context=context,
        universe=company_universe,
        paths=paths,
        runtime=runtime,
        source=SecSource.COMPANY_FACTS,
        fetch=sec_gateway.get_company_facts,
    )


@asset(group_name="ingestion")
def normalized_parquet(
    context: AssetExecutionContext,
    sec_submissions_raw: RawSnapshotBatch,
    sec_companyfacts_raw: RawSnapshotBatch,
    paths: ResourceParam[IngestionPaths],
    runtime: ResourceParam[RuntimeContext],
) -> Output[NormalizedParquetBatch]:
    """Normalize persisted source evidence into deterministic typed Parquet."""

    started_at = runtime.monotonic()
    try:
        records = normalize_snapshots(
            (*sec_submissions_raw.snapshots, *sec_companyfacts_raw.snapshots)
        )
        write_result = write_normalized_parquet(records, paths.parquet_root)
    except (NormalizationError, OSError, ValueError) as error:
        raise _recorded_failure(
            error,
            "malformed_source_payload",
            context=context,
            paths=paths,
            runtime=runtime,
        ) from error
    return Output(
        NormalizedParquetBatch(records, write_result),
        metadata={
            "records_accepted": len(records.filings) + len(records.facts),
            "records_rejected": len(records.rejections),
            "unchanged_count": sum(
                artifact.outcome.value == "reused" for artifact in write_result.artifacts
            ),
            "elapsed_seconds": runtime.monotonic() - started_at,
            "output_paths": MetadataValue.json(
                [artifact.path.as_posix() for artifact in write_result.artifacts]
            ),
        },
    )


INGESTION_ASSETS = [
    company_universe,
    sec_submissions_raw,
    sec_companyfacts_raw,
    normalized_parquet,
]


@asset(group_name="warehouse")
def dbt_models(
    context: AssetExecutionContext,
    normalized_parquet: NormalizedParquetBatch,
    paths: ResourceParam[IngestionPaths],
    runtime: ResourceParam[RuntimeContext],
) -> Output[CandidateDatabase]:
    """Build every dbt model and test against an isolated candidate database."""

    del normalized_parquet
    started_at = runtime.monotonic()
    run_id = runtime.resolve_run_id(context)
    project_root = Path(__file__).resolve().parents[1] / "warehouse"
    dbt_executable = Path(sys.executable).parent / "dbt"
    try:
        candidate = build_candidate_database(
            project_root=project_root,
            parquet_root=paths.parquet_root,
            warehouse_root=paths.warehouse_root,
            run_id=run_id,
            dbt_executable=dbt_executable,
        )
    except CandidateBuildError as error:
        record_failure(
            metadata_root=paths.metadata_root,
            run_id=run_id,
            failure_class="dbt_model_or_test_failure",
            failed_asset_context="dbt_models",
            error=error,
            recorded_at=runtime.now(),
        )
        raise _immediate_failure(error, "dbt_model_or_test_failure") from error
    return Output(
        candidate,
        metadata={
            "candidate_path": candidate.candidate_path.as_posix(),
            "build_hash": candidate.build_hash,
            "elapsed_seconds": runtime.monotonic() - started_at,
        },
    )


@asset(group_name="warehouse")
def warehouse_validation(
    context: AssetExecutionContext,
    dbt_models: CandidateDatabase,
    paths: ResourceParam[IngestionPaths],
) -> Output[ValidatedCandidate]:
    """Enforce API relation, column, universe, metric, and critical-row boundaries."""

    try:
        validated = validate_candidate(
            dbt_models,
            metadata_root=paths.metadata_root,
            failed_asset_context=context.asset_key.to_user_string(),
        )
    except ValidationError as error:
        raise _immediate_failure(error, "dbt_model_or_test_failure") from error
    return Output(
        validated,
        metadata={
            "candidate_path": validated.candidate_path.as_posix(),
            "build_hash": validated.build_hash,
            "business_checksum": validated.business_checksum,
        },
    )


@asset(group_name="warehouse")
def api_ready_snapshot(
    context: AssetExecutionContext,
    warehouse_validation: ValidatedCandidate,
    paths: ResourceParam[IngestionPaths],
    runtime: ResourceParam[RuntimeContext],
) -> Output[PublicationResult]:
    """Atomically make one validated database visible to read-only consumers."""

    try:
        publication = publish_candidate(
            warehouse_validation,
            active_path=paths.active_snapshot,
            metadata_root=paths.metadata_root,
            published_at=runtime.now(),
        )
    except PublicationError as error:
        raise _immediate_failure(error, "api_snapshot_publication_failure") from error
    return Output(
        publication,
        metadata={
            "active_path": publication.active_path.as_posix(),
            "run_id": publication.run_id,
            "build_hash": publication.build_hash,
            "business_checksum": publication.business_checksum,
            "published_at": publication.published_at.isoformat(),
            "publication_outcome": publication.outcome,
        },
    )


WAREHOUSE_ASSETS = [dbt_models, warehouse_validation, api_ready_snapshot]
ALL_ASSETS = [*INGESTION_ASSETS, *WAREHOUSE_ASSETS]
