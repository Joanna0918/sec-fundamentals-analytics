# Metric Catalog

## Governed universe

The platform models eight canonical metrics for AAPL, AMZN, GOOGL, META, and MSFT. Financial values remain `decimal(38,9)` through Parquet, DuckDB, and API serialization. Source units are never converted. All metrics expect `USD`; the UI labels monetary values as USD millions only as presentation formatting.

| Metric key | Display name | Definition | Behavior |
|---|---|---|---|
| `revenue` | Revenue | Income from ordinary activities before expenses | Reported duration |
| `gross_profit` | Gross profit | Revenue less direct cost of producing goods and services | Reported duration |
| `operating_income` | Operating income | Profit from operations before non-operating items and income taxes | Reported duration |
| `net_income` | Net income | Profit attributable after expenses and taxes | Reported duration |
| `research_and_development_expense` | Research and development expense | Expense associated with research and development | Reported duration |
| `operating_cash_flow` | Operating cash flow | Net cash provided by or used in operating activities | Reported duration |
| `capital_expenditures` | Capital expenditures | Cash paid to acquire property, plant, and equipment | Reported duration |
| `free_cash_flow` | Free cash flow | Operating cash flow minus capital expenditures | Derived difference |

## Direct XBRL concepts

Mappings are company-specific even when several companies currently share a concept. Priority is explicit in `warehouse/seeds/metric_mapping_seed.csv`; lower numeric `mapping priority` wins within a filing.

| Metric | AAPL | AMZN | GOOGL | META | MSFT |
|---|---|---|---|---|---|
| Revenue | `RevenueFromContractWithCustomerExcludingAssessedTax` | same | `Revenues` | `RevenueFromContractWithCustomerExcludingAssessedTax` | same |
| Gross profit | `GrossProfit` | `GrossProfit` | `GrossProfit` | `GrossProfit` | `GrossProfit` |
| Operating income | `OperatingIncomeLoss` | same | same | same | same |
| Net income | `NetIncomeLoss` | same | same | same | same |
| R&D expense | `ResearchAndDevelopmentExpense` | no governed mapping | same | same | same |
| Operating cash flow | `NetCashProvidedByUsedInOperatingActivities` | same | same | same | same |
| Capital expenditures | `PaymentsToAcquirePropertyPlantAndEquipment` | same | same | same | same |
| Free cash flow | Derived; no direct concept | Derived | Derived | Derived | Derived |

The presence of a mapping does not guarantee source coverage. The current live-source coverage report records gaps for AMZN gross profit, R&D, capital expenditures, and free cash flow, plus gross-profit gaps for GOOGL and META. See [Five-Company Live Data Coverage](../operations/2026-08-07-live-data-coverage.md).

## Candidate eligibility and selection

Every reported fact is audited before it can become canonical:

1. The fact must join to a governed company-specific taxonomy/concept mapping.
2. Its source unit must equal the mapping unit. A mismatch receives `unit_mismatch`; normalization also records `incompatible_mapped_unit` when the concept is governed but the source unit is incompatible.
3. Its form must be one of `10-K`, `10-Q`, `10-K/A`, or `10-Q/A`.
4. A duration metric must contain a period start.
5. Exact duplicates are deterministically ranked and later copies receive `exact_duplicate_suppressed`.
6. Different values at the same company/concept/unit/period/accession receive `conflicting_fact` and cannot win.
7. Eligible direct candidates are ranked by mapping priority and stable SEC fact key within a filing.

For a company, metric, fiscal year, and fiscal period, candidate methods are ordered direct first, then quarter derivation, then free-cash-flow derivation. Selection first produces one candidate per filing. The governed latest value then orders filing candidates by `accepted_at` descending, `filed_date` descending, amendment status descending, and stable filing key descending. This treats an eligible later amendment as newer evidence while preserving both filing versions and the `is_amendment` flag in lineage.

## Fiscal-period classification

Reported fiscal labels do not alone determine period meaning. Duration facts are classified using inclusive start/end days:

- `annual`: SEC fiscal period `FY` and at least 300 days;
- `discrete_quarter`: `Q1`–`Q4` and 70–110 days;
- `cumulative_ytd`: `Q1`–`Q3` longer than 110 days; or
- `unsupported_period`: anything outside those boundaries.

`dim_fiscal_period` chooses the shortest valid reported boundary for each company/year/period. When a reported annual period and Q3 exist, it can create a Q4 date boundary from the day after Q3 through annual period end. Period dates describe the financial interval; filing dates and acceptance timestamps describe when the value became available.

## Quarter derivation

Direct discrete quarters are preferred. When a company reports cumulative year-to-date facts:

- Q2 = Q2 YTD − Q1;
- Q3 = Q3 YTD − Q2 YTD; and
- Q4 = annual − Q1 − Q2 − Q3.

The audit labels cumulative candidates `cumulative_ytd`. Q2/Q3 derivation refuses a value when the prior contributor is missing or its unit differs. Q4 uses `annual_minus_q1_q2_q3` and refuses a value when any quarter contributor is missing or units differ. Valid derived rows carry the anchor filing, contributor fact keys, source snapshot/hash, and `value_source = derived`. Refusals remain queryable in `int_quarter_derivation_audit` rather than becoming zero or null without explanation.

## Free cash flow

Free cash flow is not selected from an SEC concept. It is calculated for matching company and fiscal period as:

```text
free_cash_flow = operating_cash_flow - capital_expenditures
```

Both contributors must exist and share a unit. The selected observation uses `value_source = derived` and `derivation_method = operating_cash_flow_minus_capital_expenditures`. Contributor fact keys, filing/accession evidence, and the anchor source snapshot remain in the lineage mart.

## Calculated ratios and growth

Annual and quarterly marts calculate revenue year-over-year growth, gross margin, operating margin, R&D ratio, and free-cash-flow margin. Safe division returns null when the denominator is zero or a required metric is missing. These ratios are presentation-ready analytical fields but are not additional canonical metrics.

## Missing, rejected, and conflicting data

Missing is not zero. The annual and quarterly marts retain null fields when a governed value is unavailable. `mart_data_quality` constructs the full 5 × 8 latest-annual grid and distinguishes:

- `coverage_status`: `available` or `missing`;
- `rejected_candidate_count` from mapping/form/unit/duration/conflict rules;
- `normalization_rejection_count` from typed normalization and governed-unit validation;
- `conflicting_fact_count`;
- `derived_quarter_count`; and
- `validation_status`: `pass` or `warning`.

Warnings remain publishable when the candidate passes critical dbt and readiness validation. This makes partial source coverage visible instead of blocking all supported data.

## Freshness and lineage

Freshness means filing availability, not financial period recency. The canonical observation exposes `filed_date` and `accepted_at`; the marts use the latest accepted timestamp as `data_freshness_at`. A missing value has unavailable freshness.

`mart_metric_lineage` retains:

- company and metric identity;
- exact decimal value and unit;
- fiscal year, period, quarter, start, and end dates;
- `value_source` and `derivation_method`;
- source and contributor fact keys;
- mapping key and priority;
- filing key, accession, filed date, `accepted_at`, and amendment flag;
- `source_snapshot` and `source_content_hash`; and
- `ingestion_run_id`.

These fields support a direct route from a dashboard value to a filing accession and immutable source response without using the period end as a proxy for availability.
