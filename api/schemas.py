"""Typed public contracts for the read-only fundamentals API."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field


class APIModel(BaseModel):
    """Base model with strict, predictable response serialization."""

    model_config = ConfigDict(extra="forbid")


class PeriodType(StrEnum):
    ANNUAL = "annual"
    QUARTERLY = "quarterly"


class ResponseMeta(APIModel):
    count: int = Field(ge=0)
    filters: dict[str, str | int | None] | None = None


DataT = TypeVar("DataT")


class Envelope(APIModel, Generic[DataT]):
    data: DataT
    meta: ResponseMeta


class ErrorDetail(APIModel):
    field: str | None = None
    reason: str


class ErrorBody(APIModel):
    code: str
    message: str
    details: list[ErrorDetail] | None = None


class ErrorEnvelope(APIModel):
    error: ErrorBody


class Company(APIModel):
    ticker: str
    name: str
    cik: str
    exchange: str
    fiscal_year_end: str


class MetricMetadata(APIModel):
    metric_id: str
    metric: str
    display_name: str
    definition: str
    expected_unit: str
    display_unit: str
    aggregation_behavior: str


class MetricObservation(APIModel):
    ticker: str
    metric: str
    display_name: str
    definition: str
    value: Decimal | None
    unit: str
    display_unit: str
    fiscal_year: int
    fiscal_period: str
    fiscal_quarter: int | None
    period_start_date: date | None
    period_end_date: date
    filing_date: date | None
    accession_number: str | None
    sec_filing_url: str | None = None
    value_source: str | None
    derivation_method: str | None
    freshness_at: datetime | None
    coverage_status: str | None = None
    validation_status: str | None = None


class SummaryRatios(APIModel):
    revenue_yoy_growth: float | None
    gross_margin: float | None
    operating_margin: float | None
    research_and_development_ratio: float | None
    free_cash_flow_margin: float | None


class CompanySummary(APIModel):
    company: Company
    fiscal_year: int
    period_start_date: date | None
    period_end_date: date
    metrics: list[MetricObservation]
    ratios: SummaryRatios
    freshness_at: datetime | None


class CompanyComparison(APIModel):
    ticker: str
    fiscal_year: int
    fiscal_period: str
    period_end_date: date
    revenue: Decimal | None
    revenue_yoy_growth: float | None
    operating_margin: float | None
    research_and_development_ratio: float | None
    free_cash_flow_margin: float | None
    freshness_at: datetime | None


class Filing(APIModel):
    ticker: str
    cik: str
    accession_number: str
    form: str
    filed_date: date
    accepted_at: datetime | None
    report_date: date
    primary_document: str
    is_amendment: bool
    sec_filing_url: str


class Publication(APIModel):
    run_id: str
    build_hash: str
    business_checksum: str
    published_at: datetime


class DataQuality(APIModel):
    ticker: str
    metric: str
    fiscal_year: int
    coverage_status: str
    latest_annual_value: Decimal | None
    value_source: str | None
    accession_number: str | None
    latest_filing_date: date | None
    freshness_at: datetime | None
    freshness_status: str
    rejected_candidate_count: int
    normalization_rejection_count: int
    conflicting_fact_count: int
    derived_quarter_count: int
    validation_status: str
    dbt_validation_status: str


class DataHealth(APIModel):
    publication: Publication
    quality: list[DataQuality]


class Health(APIModel):
    status: str
    publication: Publication
