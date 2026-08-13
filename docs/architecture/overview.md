# Architecture Overview

## Business boundary

SEC Fundamentals Analytics compares eight reported fundamentals for five companies: AAPL, AMZN, GOOGL, META, and MSFT. It is deliberately narrower than a generic XBRL platform. That fixed boundary makes company-specific concept mappings, fiscal-period rules, missing data, and filing lineage explicit and testable.

## Source-to-dashboard flow

```mermaid
flowchart LR
    SEC[SEC EDGAR JSON] --> Client[Identified, rate-limited SEC gateway]
    Client --> Raw[Immutable content-addressed JSON]
    Raw --> Normalize[Typed normalization]
    Normalize --> Accepted[Filings and facts Parquet]
    Normalize --> Rejected[Rejections Parquet]
    Accepted --> Dagster[Dagster asset graph]
    Rejected --> Dagster
    Dagster --> dbt[dbt staging, core, intermediate, marts]
    dbt --> Candidate[Candidate DuckDB]
    Candidate --> Validate[Readiness validation]
    Validate --> Active[Atomic active.duckdb]
    Active --> API[Read-only FastAPI]
    API --> React[React research desk]
```

| Layer | Responsibility | Stable interface |
|---|---|---|
| Governed configuration | Five companies, eight metrics, company-specific concepts, units, forms, and priorities | YAML and CSV parsed into typed models |
| SEC gateway | Identification, at-most-two-requests-per-second policy, retries, and payload validation | `SecGateway` protocol returning validated `SecResponse` |
| Raw snapshots | Preserve exact source bytes and retrieval evidence | Content-addressed JSON plus observation metadata |
| Normalization | Produce lossless typed filings/facts and explicit rejections | Partitioned Parquet with snapshot hash and run lineage |
| Dagster | Order assets, inject resources, classify failures, and record metadata | Seven production assets |
| dbt | Own financial selection, derivation, validation, and analytical grains | Staging, core, intermediate, and four physical marts |
| Publication | Validate a closed candidate and preserve the last valid snapshot | `data/warehouse/active.duckdb` |
| FastAPI | Expose fixed, parameterized, read-only queries | Versioned Pydantic response envelopes |
| React | Present comparison, company research, and data-health evidence | API contracts; no financial recalculation |

## Evidence and analytical ownership

Raw JSON is the authoritative source response. Normalized Parquet is a typed transport projection, not a replacement for that evidence. Every accepted filing and fact retains `source_snapshot`, `source_content_hash`, and `ingestion_run_id`. Rejection rows keep source context and a deterministic representation of the rejected record.

dbt owns business meaning. It applies company-specific mappings, expected units, eligible forms, duration classification, duplicate/conflict handling, filing selection, quarter derivation, free-cash-flow calculation, and safe ratios. The API reads approved physical marts through fixed SQL. React formats decimals, dates, and labels, but does not redefine a metric or derive a financial value.

The API boundary is intentionally read-only. The snapshot database opens with DuckDB read-only mode, validates the expected relation and column contract, and exposes only approved schemas. Source ingestion and publication are separate operational workflows.

## dbt model layers

- **Sources and staging:** read deterministic Parquet and normalize names/types for filings, facts, and rejections.
- **Core:** establish company, metric, fiscal-period, filing, SEC-fact, and selected company-metric grains.
- **Intermediate:** audit every mapping candidate; select direct facts; derive or refuse cumulative quarters and Q4; calculate free-cash-flow candidates; choose the latest governed observation.
- **Marts:** create annual, quarterly, metric-lineage, and data-quality physical tables for the API.

The lineage mart carries the selected metric value, period, source type, derivation method, contributing fact keys, mapping priority, filing/accession, accepted/filed dates, amendment flag, raw snapshot path, source hash, and ingestion run.

## Candidate validation and atomic publication

```mermaid
flowchart TD
    P[Normalized Parquet] --> B[Build unique candidate DuckDB]
    B --> T{dbt models and tests pass?}
    T -- no --> Keep[Keep prior active snapshot]
    T -- yes --> V{Relations, columns, company/metric bounds, and quality valid?}
    V -- no --> Keep
    V -- yes --> C{Business checksum changed?}
    C -- no --> Same[Discard candidate; active bytes unchanged]
    C -- yes --> M[Write publication metadata into candidate]
    M --> R{Atomic os.replace succeeds?}
    R -- no --> Keep
    R -- yes --> A[New active.duckdb]
```

Each refresh builds into a unique candidate file. dbt must finish successfully, including its schema, data, singular, and fixture-mode golden tests. Candidate validation then checks that all four API marts are physical tables, required columns exist, the company and metric universes match exactly, and no critical validation row failed.

Only a validated closed database can cross the publication boundary. If its ordered business checksum matches both the active database and stored publication record, the candidate is discarded and the active file remains byte-identical. Otherwise publication metadata is written into the candidate and one atomic filesystem replacement makes it visible. Build, validation, and replacement failures preserve the last valid `active.duckdb`.

## Failure containment

Dagster records hard failures as concise JSON under `data/metadata/warehouse_runs/<run-id>.json`. The stable record contains the run ID, failure class, failed asset, error, and UTC timestamp. Source availability, malformed payload, dbt/validation, and publication failures remain distinguishable. Unit mismatches, unsupported candidates, conflicting facts, and refused derivations are governed quality evidence; they do not automatically invalidate a refresh.

The Task 15 integration suite materializes the real graph twice, queries the published API, and injects failures at source, dbt, and publication boundaries. It proves logical reproducibility and byte-identical preservation of the active snapshot.

## Managed warehouse migration boundary

The local architecture has a deliberate seam for migration, not a hidden promise of cloud scale.

```mermaid
flowchart LR
    subgraph Stable[Contracts that remain]
        Config[Governed config]
        Object[Immutable JSON and Parquet]
        Models[dbt model semantics and tests]
        Validation[Readiness contracts]
        APIContract[Read-only API schemas]
    end
    subgraph Replace[Infrastructure to replace]
        FS[Local filesystem] --> Storage[Object storage]
        Duck[DuckDB candidate file] --> WH[Managed warehouse candidate schema]
        Swap[os.replace] --> Promote[Transactional schema/view promotion]
        Conn[Per-request DuckDB connection] --> Pool[Read-only pool or query service]
    end
```

A production migration would keep immutable evidence and normalized Parquet in object storage, move dbt execution to a managed warehouse adapter, build candidates in isolated schemas or databases, and promote validated relations transactionally through a stable read schema or views. FastAPI would use a least-privilege read-only connection pool or a separate query service while preserving response contracts.

Production operation would additionally require secret management, object lifecycle and retention policies, centralized logs and metrics, alert routing, role-based access, backup/recovery objectives, concurrency controls, cost monitoring, and warehouse-specific performance tests. This project intentionally does not choose or provision a vendor.

## Key trade-offs

- A fixed universe favors explicit correctness and traceability over arbitrary ticker onboarding.
- Company-specific mappings favor governed semantics over a broad but opaque concept heuristic.
- Physical DuckDB snapshots make local reads simple and safe, but are single-node artifacts rather than a concurrent cloud warehouse.
- Fixture-first CI is reliable and reviewable, while a separate manual smoke workflow acknowledges that live-source availability is external and unstable.
- Null and warning states preserve uncertainty instead of manufacturing complete comparisons.

See [Raw Data Contracts](raw-data-contracts.md), the [Metric Catalog](../metrics/catalog.md), the [Refresh and Recovery Runbook](../operations/refresh-and-recovery.md), and the [decision records](../decisions/0001-fixture-first-reproducibility.md).
