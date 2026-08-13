# SEC Fundamentals Analytics

A local, reproducible analytics engineering platform for comparing reported fundamentals from Microsoft, Apple, Alphabet, Amazon, and Meta—with every selected value connected to filing evidence.

This is an educational analytics and portfolio project. It is **not investment advice**.

## Choose your path

Install dependencies once with `make install` and `npm --prefix frontend ci`, then choose:

| Goal | Command | Data boundary |
|---|---|---|
| Inspect the product immediately | `make demo` | Verified, dated live SEC evidence in the [demo bundle](demo/live-2026-08-07/README.md) |
| Reproduce the complete platform | `make reproduce-fixtures` | Deterministic, network-free fixtures used by CI |
| Refresh SEC data intentionally | See [Explicit live SEC data](#explicit-live-sec-data) | Current SEC endpoints; identifying User-Agent required |

`make demo` verifies every declared raw, Parquet, warehouse, lineage, grain, and API
contract before serving the read-only snapshot. You can inspect its machine-readable
[manifest](demo/live-2026-08-07/manifest.json), or run `make verify-demo` without starting
servers. The bundle is real-source evidence retrieved on 2026-08-07, not a claim of current
or complete market data.

## Business question

How can an analyst compare eight core fundamentals across five large technology companies without losing fiscal-period meaning, source quality, or the SEC filing behind each number?

![Five-company peer overview showing fixture-backed revenue, margins, research intensity, and free cash flow](docs/assets/screenshots/peer-overview.png)

*The fixture FY2025 comparison gives all five peers the revenue-growth and operating-margin inputs used by the positioning map, with one company highlighted for research context.*

## What this demonstrates

- Identified, rate-limited SEC ingestion with immutable content-addressed source evidence.
- Lossless decimal normalization to deterministic, partitioned Parquet with explicit rejections.
- Filing-aware dbt modeling for company-specific concepts, fiscal periods, amendments, duplicates, conflicts, derived quarters, and free cash flow.
- Tested DuckDB marts with candidate validation and atomic last-valid-snapshot publication.
- A fixed, read-only FastAPI boundary and React research-desk views.
- Repeatable fixture runs, source-to-API lineage, failure injection, and fixture-only GitHub Actions.

## Architecture

```mermaid
flowchart LR
    SEC[SEC EDGAR] --> JSON[Immutable JSON]
    JSON --> Parquet[Normalized Parquet]
    Parquet --> Models[DuckDB + dbt]
    Models --> Validated[Validated candidate]
    Validated --> Snapshot[Atomic active snapshot]
    Snapshot --> API[Read-only FastAPI]
    API --> UI[React research desk]
```

Raw responses remain authoritative evidence; dbt owns metric selection and calculation; FastAPI serves physical approved marts; React formats but does not recalculate financial meaning. See the [Architecture Overview](docs/architecture/overview.md) for component, publication-safety, and managed-warehouse migration diagrams.

## Quickstart

Prerequisites:

- Python 3.11 or newer;
- Node.js 24.15.0 and npm 11.12.1 or compatible; and
- GNU Make.

From a clean clone:

```bash
make install
npm --prefix frontend ci
make reproduce-fixtures
make dev
```

Open:

- dashboard: `http://127.0.0.1:5173`;
- FastAPI documentation: `http://127.0.0.1:8000/docs`; and
- publication health: `http://127.0.0.1:8000/health`.

The dashboard routes are `/`, `/companies/MSFT`, and `/data-health`. An API-root 404 at `http://127.0.0.1:8000/` is expected because the service exposes only documented health and API routes.

Run every implemented check with:

```bash
make test
```

## Trace one value to SEC evidence

The live bundle records MSFT FY2025 revenue as `211915000000.000000000` USD, direct and
reported, from accession `0000950170-25-100235`. Run `make demo`, then query that exact
observation through the same API used by the dashboard:

```bash
curl --silent "http://127.0.0.1:8000/api/companies/MSFT/metrics?metric=revenue&period=annual&start_year=2025&end_year=2025"
```

Its SEC archive URL and evidence identity are pinned in the bundle
[manifest](demo/live-2026-08-07/manifest.json). For the deterministic reproduction path,
the committed fixture reports MSFT FY2025 revenue as `520.000000000` USD from accession
`0000789019-25-000004`, not a frontend calculation.

1. Query the same observation shown by the dashboard:

   ```bash
   curl --silent "http://127.0.0.1:8000/api/companies/MSFT/metrics?metric=revenue&period=annual&start_year=2025&end_year=2025"
   ```

2. Follow its governed lineage to the normalized and raw evidence:

   ```bash
   .venv/bin/python - <<'PY'
   import duckdb

   connection = duckdb.connect("data/warehouse/active.duckdb", read_only=True)
   print(connection.execute("""
       select metric_value, value_source, derivation_method, accession_number,
              source_snapshot, source_content_hash
       from marts.mart_metric_lineage
       where company_ticker = 'MSFT' and metric_key = 'revenue'
         and fiscal_year = 2025 and fiscal_period = 'FY'
   """).fetchone())
   connection.close()
   PY
   ```

3. Inspect the normalized fact selected by the governed revenue mapping:

   ```bash
   .venv/bin/python - <<'PY'
   import duckdb

   connection = duckdb.connect()
   print(connection.execute("""
       select company_ticker, concept, value, fiscal_year, fiscal_period,
              accession_number, source_content_hash
       from read_parquet('data/parquet/facts/**/*.parquet')
       where company_ticker = 'MSFT'
         and concept = 'RevenueFromContractWithCustomerExcludingAssessedTax'
         and accession_number = '0000789019-25-000004'
       order by end_date desc
   """).fetchall())
   connection.close()
   PY
   ```

The lineage result identifies `direct`, `reported`, the accession, immutable company-facts snapshot, and SHA-256; the Parquet query shows the typed source fact that entered dbt. The API also constructs the validated SEC archive URL from the numeric CIK, normalized accession, and stored primary document. See the [Refresh and Recovery Runbook](docs/operations/refresh-and-recovery.md) for the raw hash check and the [Metric Catalog](docs/metrics/catalog.md) for selection rules.

## Product evidence

![MSFT company detail showing annual and quarterly fixture history, metric evidence, and filing ledger](docs/assets/screenshots/msft-company-detail.png)

*Company detail preserves the annual and quarterly history returned by the fixture, including visible gaps, and connects observations to direct/derived badges, accession evidence, and the governed filing ledger.*

![Data-health view showing the complete five-company by eight-metric matrix and selected quality record](docs/assets/screenshots/data-health.png)

*Data health makes missing coverage, normalization rejections, conflicting candidates, derived quarters, dbt status, and lineage inspectable rather than hiding them.*

## Test and CI evidence

Normal GitHub CI runs two parallel fixture-only jobs on pull requests and pushes to `main`:

| CI check | Protected boundary |
|---|---|
| Python formatting, lint, and types | Static contracts across ingestion, orchestration, publication, and API code |
| Python unit tests | Governed configuration, SEC policy, snapshots, normalization, failure classification, workflows, and documentation |
| Fixture integration tests | Real Dagster → Parquet → dbt → validation → publication → API reproducibility and failure safety |
| API contract tests | Read-only schemas, filters, approved relation access, and SEC filing links |
| Frontend tests and build | API-consumer compatibility, product states, navigation, TypeScript, and production bundling |

The end-to-end suite runs the complete fixture graph twice and compares raw counts, Parquet logical hashes, mart grains, golden values, lineage, API output, business checksum, publication identity, and active database bytes. It separately injects malformed-source, dbt, and publication failures and proves the last valid snapshot remains unchanged.

The manual **Live SEC ingestion smoke** workflow requires the `SEC_USER_AGENT` repository secret, stays at two requests per second, and stops after normalized Parquet. It cannot publish or retain downloaded data as a CI artifact.

## Data modes

### Deterministic fixtures

Fixtures are the safe default and the only normal CI source. They encode five companies plus direct, derived, missing, rejected, and conflicting cases without network access:

```bash
make reproduce-fixtures
```

This is the canonical reproduction and CI contract. The included
[live bundle](demo/live-2026-08-07/README.md) is the separate immediate-inspection path.

### Explicit live SEC data

Replace the example identity with a real name and monitored email:

```bash
SEC_DATA_MODE=live \
SEC_USER_AGENT="Your Name your.email@example.com" \
SEC_DATA_ROOT=data \
SEC_MAX_REQUESTS_PER_SECOND=2 \
make refresh-fixtures
```

If ingestion/normalization succeeded but dbt or publication failed, repair the issue and run `make publish-existing-live` to reuse Parquet without another SEC request. Full operating and recovery instructions are in the [runbook](docs/operations/refresh-and-recovery.md).

## Limitations

- Version one supports exactly AAPL, AMZN, GOOGL, META, and MSFT and exactly eight canonical metrics.
- Current SEC company-facts and submissions endpoints do not guarantee complete FY2015–FY2026 history. Earlier archive retrieval is deferred.
- Company-specific mappings are governed and tested; this is not a generic XBRL parser.
- Missing, rejected, conflicting, and refused-derived data remain explicit; the product does not fill them with zero or estimates.
- The project has no stock prices, valuation model, forecast, recommendation, authentication, cloud deployment, or production paging.
- DuckDB and atomic filesystem publication are designed for a local analytical product, not multi-node warehouse concurrency.

See the dated [live coverage report](docs/operations/2026-08-07-live-data-coverage.md) for the demonstrated local snapshot ranges; they are evidence from that refresh, not a permanent completeness guarantee.

## Definition-of-done evidence

| # | Reviewer outcome | Inspectable evidence |
|---:|---|---|
| 1 | Run the fixture platform locally | [Quickstart](#quickstart), Make targets, and `tests/integration/test_fixture_pipeline.py` |
| 2 | Understand the problem and architecture quickly | Business question, hero screenshot, Mermaid flow, and [architecture overview](docs/architecture/overview.md) |
| 3 | Trace a displayed value to its SEC filing | [MSFT walkthrough](#trace-one-value-to-sec-evidence), company screenshot, API lineage, and accession |
| 4 | Verify repeated ingestion is idempotent | Two-run integration test and `tests/fixtures/expected/fixture_pipeline_manifest.json` |
| 5 | Inspect passing Python, dbt, API, and frontend CI | `.github/workflows/ci.yml` and [CI evidence](#test-and-ci-evidence) |
| 6 | Understand quarters, amendments, units, and missing facts | [Metric Catalog](docs/metrics/catalog.md) and dbt audit/tests |
| 7 | Compare all five supported companies | Peer overview, company detail, data-health screenshots, and frontend tests |
| 8 | Evaluate trade-offs and production migration | [Decision records](docs/decisions/0001-fixture-first-reproducibility.md) and managed-warehouse section |

## Documentation

- [Architecture Overview](docs/architecture/overview.md)
- [Raw Data Contracts](docs/architecture/raw-data-contracts.md)
- [Metric Catalog](docs/metrics/catalog.md)
- [Refresh and Recovery Runbook](docs/operations/refresh-and-recovery.md)
- [Five-Company Live Data Coverage](docs/operations/2026-08-07-live-data-coverage.md)
- Decisions: [fixture-first reproducibility](docs/decisions/0001-fixture-first-reproducibility.md), [atomic DuckDB publication](docs/decisions/0002-atomic-duckdb-publication.md), and [governed metrics/quarter derivation](docs/decisions/0003-governed-metrics-and-quarter-derivation.md)
