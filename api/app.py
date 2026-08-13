"""FastAPI application exposing the published fundamentals snapshot."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from pathlib import Path

import duckdb
from fastapi import Depends, FastAPI, Query

from api import queries
from api.db import SnapshotDatabase
from api.errors import install_error_handlers
from api.schemas import (
    Company,
    CompanyComparison,
    CompanySummary,
    DataHealth,
    Envelope,
    Filing,
    Health,
    MetricMetadata,
    MetricObservation,
    PeriodType,
    Publication,
    ResponseMeta,
)


def _envelope(
    data: object,
    *,
    count: int,
    filters: Mapping[str, str | int | None] | None = None,
) -> dict[str, object]:
    normalized_filters = dict(filters) if filters is not None else None
    return {"data": data, "meta": ResponseMeta(count=count, filters=normalized_filters)}


def create_app(snapshot_path: Path | None = None) -> FastAPI:
    """Create an API bound to one atomically published snapshot path."""

    database = (
        SnapshotDatabase(snapshot_path)
        if snapshot_path is not None
        else SnapshotDatabase.from_environment()
    )
    application = FastAPI(
        title="SEC Fundamentals Analytics API",
        version="0.1.0",
        description="Read-only access to governed SEC fundamentals analytics.",
    )
    application.state.snapshot_database = database
    install_error_handlers(application)

    def connection() -> Iterator[duckdb.DuckDBPyConnection]:
        with database.connection() as read_only_connection:
            yield read_only_connection

    Connection = Depends(connection)

    @application.get("/api/companies", response_model=Envelope[list[Company]])
    def companies(
        db: duckdb.DuckDBPyConnection = Connection,
    ) -> dict[str, object]:
        data = queries.list_companies(db)
        return _envelope(data, count=len(data))

    @application.get("/api/companies/{ticker}/summary", response_model=Envelope[CompanySummary])
    def company_summary(
        ticker: str,
        db: duckdb.DuckDBPyConnection = Connection,
    ) -> dict[str, object]:
        data = queries.get_company_summary(db, ticker)
        return _envelope(data, count=1, filters={"ticker": ticker.upper()})

    @application.get(
        "/api/companies/{ticker}/metrics", response_model=Envelope[list[MetricObservation]]
    )
    def company_metrics(
        ticker: str,
        metric: str | None = None,
        period: PeriodType = PeriodType.ANNUAL,
        start_year: int | None = None,
        end_year: int | None = None,
        db: duckdb.DuckDBPyConnection = Connection,
    ) -> dict[str, object]:
        data = queries.list_metric_series(db, ticker, metric, period.value, start_year, end_year)
        filters: dict[str, str | int | None] = {
            "ticker": ticker.upper(),
            "metric": metric,
            "period": period.value,
            "start_year": start_year,
            "end_year": end_year,
        }
        return _envelope(data, count=len(data), filters=filters)

    @application.get("/api/comparison", response_model=Envelope[list[CompanyComparison]])
    def comparison(
        period: PeriodType = PeriodType.ANNUAL,
        fiscal_year: int | None = None,
        fiscal_quarter: int | None = None,
        db: duckdb.DuckDBPyConnection = Connection,
    ) -> dict[str, object]:
        data, filters = queries.comparison(db, period.value, fiscal_year, fiscal_quarter)
        return _envelope(data, count=len(data), filters=filters)

    @application.get("/api/filings/{ticker}", response_model=Envelope[list[Filing]])
    def filings(
        ticker: str,
        start_year: int | None = None,
        end_year: int | None = None,
        limit: int = Query(default=50, ge=1, le=queries.MAX_FILINGS),
        db: duckdb.DuckDBPyConnection = Connection,
    ) -> dict[str, object]:
        data = queries.list_filings(db, ticker, start_year, end_year, limit)
        filters: dict[str, str | int | None] = {
            "ticker": ticker.upper(),
            "start_year": start_year,
            "end_year": end_year,
            "limit": limit,
        }
        return _envelope(data, count=len(data), filters=filters)

    @application.get("/api/data-health", response_model=Envelope[DataHealth])
    def data_health(
        ticker: str | None = None,
        metric: str | None = None,
        db: duckdb.DuckDBPyConnection = Connection,
    ) -> dict[str, object]:
        data = queries.get_data_health(db, ticker, metric)
        return _envelope(
            data,
            count=len(data["quality"]),
            filters={"ticker": ticker.upper() if ticker else None, "metric": metric},
        )

    @application.get("/api/metadata/metrics", response_model=Envelope[list[MetricMetadata]])
    def metric_metadata(
        db: duckdb.DuckDBPyConnection = Connection,
    ) -> dict[str, object]:
        data = queries.list_metric_metadata(db)
        return _envelope(data, count=len(data))

    @application.get("/health", response_model=Envelope[Health])
    def health(
        db: duckdb.DuckDBPyConnection = Connection,
    ) -> dict[str, object]:
        publication = Publication.model_validate(queries.get_publication(db))
        return _envelope(
            Health(status="ok", publication=publication),
            count=1,
        )

    return application


app = create_app()
