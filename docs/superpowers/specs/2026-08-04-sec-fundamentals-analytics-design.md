# SEC Fundamentals Analytics Platform Design

## Objective

Build a local, reproducible analytics engineering platform that ingests public SEC EDGAR data, models comparable financial fundamentals for five large technology companies, and serves tested metrics through a FastAPI API and React dashboard.

The project is a portfolio demonstration for senior Analytics Engineer and Data Engineer roles. Its primary hiring signals are source-aware ingestion, dimensional modeling, temporal correctness, metric governance, automated testing, lineage, reliability, and clear communication of engineering trade-offs.

The dashboard's primary user is a corporate strategy or FP&A analyst comparing peer operating performance. The application is an educational analytics product, not investment advice.

## Scope

The initial company universe is fixed:

- Microsoft (`MSFT`)
- Apple (`AAPL`)
- Alphabet (`GOOGL`)
- Amazon (`AMZN`)
- Meta (`META`)

The ingestion layer will be configuration-driven, but version one will not promise support for arbitrary companies.

The project must remain finishable in three to four weeks. Analytics engineering is the core; FastAPI and React are deliberately thin consumption layers.

## Data Sources

The platform uses official SEC EDGAR resources:

- `company_tickers_exchange.json` for ticker, CIK, company name, and exchange associations;
- `submissions/CIK##########.json` for company filing histories; and
- `api/xbrl/companyfacts/CIK##########.json` for reported XBRL financial facts.

The APIs return JSON, require no API key, and update throughout the day. Automated requests will use an identifying `User-Agent` and remain comfortably below the SEC's published access limit. The platform will target no more than two requests per second.

References:

- <https://www.sec.gov/search-filings/edgar-application-programming-interfaces>
- <https://www.sec.gov/about/developer-resources>
- <https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data>

## Architecture

```text
SEC EDGAR APIs
      |
      v
Python ingestion assets
  - rate limiting and retries
  - immutable JSON snapshots
  - ingestion metadata and hashes
      |
      v
Normalized raw Parquet files
      |
      v
DuckDB raw views
      |
      v
dbt staging -> core -> marts
      |
      +-----------------> data quality and lineage views
      |
      v
FastAPI read-only analytics service
      |
      v
React comparison dashboard
```

### Technology choices

- Python and HTTPX for API ingestion
- Dagster for local asset orchestration, retries, and lineage
- Parquet for normalized raw storage
- DuckDB for the local analytical warehouse
- dbt-core and dbt-duckdb for transformations, tests, documentation, and lineage
- FastAPI and Pydantic for the read-only analytics service
- React, TypeScript, Vite, and Recharts for the dashboard
- Pytest, dbt tests, and GitHub Actions for validation
- Optional Docker Compose for one-command application startup

The generated warehouse, source snapshots, and full Parquet datasets will not be committed. Small deterministic fixtures will be committed for tests and recruiter reproduction.

## Storage Responsibilities

The storage layers have distinct responsibilities:

1. Raw JSON preserves the exact SEC response and source evidence.
2. Parquet contains typed, normalized source records and supports efficient scans.
3. DuckDB raw views expose the Parquet data to dbt without duplicating raw storage.
4. DuckDB tables contain materialized, tested core models and business marts.
5. FastAPI queries only approved marts through a read-only DuckDB connection.

Dagster and dbt own all warehouse writes. FastAPI performs no writes. A refresh builds and validates a candidate database before publishing it as the active API snapshot. For this local portfolio application, the API may restart after a successful refresh. A production migration would replace DuckDB with a managed warehouse while preserving transformation and API boundaries.

## Data Model

### Core models

| Model | Grain | Responsibility |
|---|---|---|
| `dim_company` | One row per SEC CIK | Company, ticker, exchange, and fiscal year-end |
| `dim_metric` | One row per canonical metric | Definition, expected unit, and aggregation behavior |
| `dim_fiscal_period` | One row per company and fiscal period | Fiscal year, quarter, and period boundaries |
| `fct_filing` | One row per accession number | Form, filed/accepted dates, and amendment status |
| `fct_sec_fact` | One XBRL fact per accession, concept, unit, and period | Complete reported-fact lineage |
| `fct_company_metric` | One canonical metric per company, period, and filing | Comparable normalized measures |
| `mart_company_quarterly` | One row per company and fiscal quarter | Dashboard-ready quarterly KPIs |
| `mart_company_annual` | One row per company and fiscal year | Dashboard-ready annual KPIs |
| `mart_data_quality` | One row per company, metric, and validation | Coverage, freshness, and reliability |

Every normalized value retains its original taxonomy, concept, unit, value, accession number, filing date, period dates, mapping rule, source snapshot, ingestion run, and direct-versus-derived status.

### Canonical metrics

Version one supports eight metrics:

- Revenue
- Gross profit
- Operating income
- Net income
- Research and development expense
- Operating cash flow
- Capital expenditures
- Free cash flow, calculated as operating cash flow minus capital expenditures

The marts calculate:

- Year-over-year revenue growth
- Gross margin
- Operating margin
- R&D as a percentage of revenue
- Free-cash-flow margin

### Metric normalization

A configuration table maps company-specific XBRL concepts to canonical metrics in priority order. Mapping rules include the expected taxonomy, concept, unit, form, duration behavior, and supported companies. Incompatible units are rejected rather than silently coerced.

Reported SEC facts remain immutable. Normalization creates new governed records and never overwrites source data.

### Fiscal periods and derived quarters

The model distinguishes the financial period from the date on which a filing became available.

Quarterly selection follows these rules:

1. Prefer an explicitly reported discrete-quarter fact.
2. Detect year-to-date duration facts rather than treating every `10-Q` value as a quarter.
3. Derive Q2 or Q3 only by subtracting the comparable prior cumulative period within the same fiscal year.
4. Derive Q4 from the annual value minus Q1 through Q3 only when every required fact is valid.
5. Record the derivation method and contributing source facts.
6. Preserve amended and superseded filings while selecting the latest valid filing in default marts.

## Orchestration and Incremental Processing

Dagster exposes the following asset flow:

```text
company_universe
      |
      +--> sec_submissions_raw ----+
      +--> sec_companyfacts_raw ---+
                                    v
                            normalized_parquet
                                    |
                                    v
                               dbt_models
                                    |
                                    v
                           warehouse_validation
                                    |
                                    v
                            api_ready_snapshot
```

The ingestion client will:

- send the SEC-required identifying `User-Agent`;
- use bounded exponential backoff for timeouts, `429`, and temporary server errors;
- persist the response before transformation;
- calculate a content hash and skip unchanged payloads;
- record URL, status, retrieval time, content hash, company CIK, and run ID; and
- validate required top-level fields before accepting a snapshot.

Incremental processing is based on accession numbers and content hashes. Re-running the pipeline against unchanged source data must produce no duplicate facts and identical business results.

## Failure Handling

The last valid warehouse remains available if a refresh fails. Failures are classified as:

- SEC or network availability failure;
- malformed source payload;
- unsupported XBRL concept or unit;
- duplicate or conflicting fact;
- dbt model or test failure; or
- API snapshot publication failure.

Dagster displays the failed asset and error context. Production paging and external alert infrastructure are excluded; the design documents the interface where such alerts would be emitted.

## Testing

### Python tests

- API response parsing
- CIK formatting
- content hashing
- retry classification
- JSON-to-Parquet normalization
- quarterly derivation rules
- idempotent processing

### dbt tests

- Primary-key uniqueness and referential integrity
- Accepted forms restricted to `10-K`, `10-Q`, and amendments
- Expected units for canonical metrics
- Period start before period end
- No duplicate canonical metric for a selected filing
- Safe margin and growth calculations
- Required metric coverage by company and period
- Filing and ingestion freshness

### Contract and integration tests

- FastAPI response-schema validation
- API access limited to approved marts
- End-to-end fixture ingestion and transformation
- A second identical run produces the same warehouse results
- Candidate warehouse is not published after failed validation

GitHub Actions uses committed SEC fixtures and never depends on the live API. CI installs dependencies, runs Python tests, builds dbt models, executes dbt tests, and validates API contracts. A manually triggered workflow may run a live-source smoke test.

## FastAPI Service

The API exposes stable, read-only endpoints:

```text
GET /api/companies
GET /api/companies/{ticker}/summary
GET /api/companies/{ticker}/metrics
GET /api/comparison
GET /api/filings/{ticker}
GET /api/data-health
GET /api/metadata/metrics
GET /health
```

Responses include the metric value, display unit, fiscal period, filing date, accession number, direct/derived status, metric definition, and data freshness timestamp.

The API uses typed Pydantic models, parameterized queries, company and metric allowlists, bounded date ranges, consistent error objects, and a read-only DuckDB connection. It does not expose arbitrary SQL or raw SEC facts.

## React Dashboard

### Peer overview

- Company selector
- Latest fiscal-year KPI cards
- Revenue growth versus operating margin scatterplot
- R&D intensity comparison
- Free-cash-flow margin comparison
- Explicit fiscal-period labels

### Company detail

- Quarterly revenue and profitability trends
- Annual operating-performance table
- Direct/derived status
- Filing and accession links
- Metric definition tooltips

### Data health and lineage

- Latest successful refresh
- Coverage by company and metric
- Missing and rejected facts
- Derived-quarter counts
- dbt test status
- Source-to-mart lineage summary

The interface will not include stock prices, investment recommendations, a composite company score, or comparisons across mismatched periods without a warning. Partial and missing data are displayed honestly.

## Repository Structure

```text
sec-fundamentals-analytics/
|-- ingestion/          # SEC client, normalization, and schemas
|-- orchestration/      # Dagster definitions and assets
|-- warehouse/          # dbt project and DuckDB configuration
|-- api/                # FastAPI application and contracts
|-- frontend/           # React and TypeScript dashboard
|-- tests/              # Unit, integration, and SEC fixtures
|-- data/               # Generated locally and ignored by Git
|-- docs/               # Architecture, metrics, and decisions
|-- docker-compose.yml
|-- Makefile
`-- README.md
```

## Delivery Plan

### Week 1: ingestion foundation

- Repository and local tooling
- SEC client and immutable raw snapshots
- Five-company configuration
- JSON normalization to Parquet
- Dagster assets and ingestion tests

### Week 2: analytics warehouse

- dbt staging and core models
- Filing-aware metric mappings
- Quarterly derivation logic
- Annual and quarterly marts
- dbt tests, documentation, and lineage

### Week 3: product layer

- FastAPI contracts and queries
- Peer-overview and company-detail pages
- Data-health page
- End-to-end fixture tests

### Week 4: portfolio polish

- CI and optional Docker workflow
- Architecture diagram and screenshots
- Performance and failure-mode documentation
- README narrative
- Final demonstration and code cleanup

Week 4 is reserved for polish and does not expand project scope.

## Explicit Exclusions

Version one excludes:

- arbitrary ticker onboarding;
- stock prices, valuation models, and investment recommendations;
- authentication and user accounts;
- cloud deployment;
- streaming infrastructure;
- Kafka, Spark, and Kubernetes;
- a generic XBRL parser;
- mobile-first design; and
- more than five companies or eight canonical metrics.

## Definition of Done

The project is complete when a reviewer can:

1. Clone the repository and run the fixture-based platform locally.
2. Understand the business problem and architecture within two minutes.
3. Trace a dashboard value to its SEC filing and accession number.
4. Verify that repeated ingestion is idempotent.
5. Inspect passing Python, dbt, and API tests in CI.
6. Understand the treatment of quarters, amendments, units, and missing facts.
7. Compare the five supported companies through a polished dashboard.
8. Read documented trade-offs and a credible migration path from DuckDB to a production warehouse.
