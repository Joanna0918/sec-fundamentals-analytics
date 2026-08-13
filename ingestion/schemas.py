"""Typed contracts shared by ingestion configuration and source processing."""

from __future__ import annotations

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    """Base model for immutable, typo-intolerant project contracts."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class SourcePayloadModel(BaseModel):
    """Base model that validates required SEC fields while preserving additions."""

    model_config = ConfigDict(extra="allow", frozen=True)


class AggregationBehavior(StrEnum):
    """How a canonical metric is produced at a financial-period grain."""

    REPORTED_DURATION = "reported_duration"
    DERIVED_DIFFERENCE = "derived_difference"


class DurationBehavior(StrEnum):
    """Expected XBRL period behavior for a source concept."""

    DURATION = "duration"
    INSTANT = "instant"


class FilingForm(StrEnum):
    """SEC forms accepted by the version-one fundamentals model."""

    FORM_10_K = "10-K"
    FORM_10_Q = "10-Q"
    FORM_10_K_AMENDMENT = "10-K/A"
    FORM_10_Q_AMENDMENT = "10-Q/A"


class CompanyConfig(StrictModel):
    """A governed member of the fixed version-one company universe."""

    ticker: str = Field(pattern=r"^[A-Z][A-Z0-9.-]*$")
    cik: str = Field(pattern=r"^\d{10}$")
    name: str = Field(min_length=1)
    exchange: str = Field(min_length=1)
    fiscal_year_end: str = Field(pattern=r"^\d{2}-\d{2}$")

    @field_validator("fiscal_year_end")
    @classmethod
    def validate_fiscal_year_end(cls, value: str) -> str:
        """Reject impossible month/day combinations while allowing leap day."""

        month, day = (int(part) for part in value.split("-"))
        try:
            date(2000, month, day)
        except ValueError as error:
            raise ValueError("fiscal_year_end must be a valid MM-DD date") from error
        return value


class CompanyConfigDocument(StrictModel):
    """Top-level shape of the version-controlled company YAML file."""

    companies: tuple[CompanyConfig, ...]


class MetricDefinition(StrictModel):
    """Governed definition and unit contract for one canonical metric."""

    metric_key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    display_name: str = Field(min_length=1)
    definition: str = Field(min_length=1)
    expected_unit: str = Field(min_length=1)
    display_unit: str = Field(min_length=1)
    aggregation_behavior: AggregationBehavior


class MetricMapping(StrictModel):
    """Priority-ordered mapping from an SEC concept to a canonical metric."""

    company_ticker: str = Field(pattern=r"^[A-Z][A-Z0-9.-]*$")
    metric_key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    priority: int = Field(gt=0)
    taxonomy: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]*$")
    concept: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_]*$")
    unit: str = Field(min_length=1)
    forms: tuple[FilingForm, ...] = Field(min_length=1)
    duration_behavior: DurationBehavior

    @field_validator("forms", mode="before")
    @classmethod
    def parse_and_validate_forms(cls, value: object) -> tuple[FilingForm, ...]:
        """Parse pipe-delimited seed values and report unsupported forms clearly."""

        if isinstance(value, str):
            raw_forms = tuple(part.strip() for part in value.split("|") if part.strip())
        elif isinstance(value, (tuple, list)):
            raw_forms = tuple(str(part) for part in value)
        else:
            raise ValueError("forms must be a pipe-delimited string or sequence")

        allowed_forms = {form.value for form in FilingForm}
        unsupported_forms = sorted(set(raw_forms) - allowed_forms)
        if unsupported_forms:
            raise ValueError(f"unsupported form: {', '.join(unsupported_forms)}")
        if not raw_forms:
            raise ValueError("at least one supported form is required")
        if len(raw_forms) != len(set(raw_forms)):
            raise ValueError("forms must not contain duplicates")
        return tuple(FilingForm(form) for form in raw_forms)


class GovernedConfig(StrictModel):
    """Validated company, metric, and source-mapping configuration."""

    companies: tuple[CompanyConfig, ...]
    metrics: tuple[MetricDefinition, ...]
    mappings: tuple[MetricMapping, ...]

    @property
    def company_by_ticker(self) -> dict[str, CompanyConfig]:
        """Return companies keyed by their approved ticker."""

        return {company.ticker: company for company in self.companies}

    @property
    def metric_by_key(self) -> dict[str, MetricDefinition]:
        """Return metrics keyed by their stable canonical key."""

        return {metric.metric_key: metric for metric in self.metrics}


class SecSource(StrEnum):
    """SEC JSON resources used by the approved ingestion layer."""

    COMPANY_TICKERS_EXCHANGE = "company_tickers_exchange"
    SUBMISSIONS = "submissions"
    COMPANY_FACTS = "companyfacts"


class CompanyTickersExchangePayload(SourcePayloadModel):
    """Required top-level shape of the SEC ticker/exchange resource."""

    fields: tuple[str, ...]
    data: tuple[tuple[object, ...], ...]

    @field_validator("fields")
    @classmethod
    def validate_required_fields(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        required = {"cik", "name", "ticker", "exchange"}
        missing = required - set(value)
        if missing:
            raise ValueError(f"missing required ticker fields: {', '.join(sorted(missing))}")
        return value


class SubmissionsFilingsPayload(SourcePayloadModel):
    """Required filing collections within an SEC submissions response."""

    recent: dict[str, list[object]]
    files: list[dict[str, object]]


class SubmissionsPayload(SourcePayloadModel):
    """Required top-level shape of an SEC submissions response."""

    cik: str | int
    name: str
    tickers: list[str]
    exchanges: list[str]
    fiscal_year_end: str = Field(alias="fiscalYearEnd")
    filings: SubmissionsFilingsPayload


class CompanyFactsPayload(SourcePayloadModel):
    """Required top-level shape of an SEC company facts response."""

    cik: str | int
    entity_name: str = Field(alias="entityName")
    facts: dict[str, dict[str, object]]


SEC_PAYLOAD_MODELS: dict[SecSource, type[SourcePayloadModel]] = {
    SecSource.COMPANY_TICKERS_EXCHANGE: CompanyTickersExchangePayload,
    SecSource.SUBMISSIONS: SubmissionsPayload,
    SecSource.COMPANY_FACTS: CompanyFactsPayload,
}


def validate_sec_payload(source: SecSource, payload: object) -> SourcePayloadModel:
    """Validate required source fields without discarding unknown SEC fields."""

    return SEC_PAYLOAD_MODELS[source].model_validate(payload)
