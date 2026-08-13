# ADR 0002: Candidate Validation and Atomic DuckDB Publication

**Status:** Accepted
**Date:** 2026-08-12

## Context

FastAPI needs a stable read-only analytical snapshot while ingestion and dbt rebuild data. Building directly into the active database risks exposing partial models, failed tests, or a database being mutated while readers are connected.

## Decision

Build each refresh into a unique DuckDB candidate. Require the complete dbt build/tests, then validate physical mart relations, required columns, exact company/metric bounds, and critical quality rows. Compute an ordered business checksum across API-visible marts.

If business content is unchanged, discard the candidate and preserve the active file and publication identity. Otherwise write publication metadata into the closed candidate and atomically replace `data/warehouse/active.duckdb`. On build, validation, or replacement failure, record a classified run failure and retain the last valid active snapshot.

## Consequences

- API readers never observe a partially built warehouse.
- Failed refreshes do not erase the last known-good product state.
- Identical business results avoid unnecessary file replacement.
- Local publication depends on filesystem atomic-rename semantics and remains a single-node design.
- A managed-warehouse migration must replace file swapping with transactional schema/view promotion while preserving validation contracts.

## Rejected alternatives

- **Build directly into the active database:** rejected because readers could see intermediate or invalid relations.
- **Publish after dbt process success alone:** rejected because API-specific physical relation, boundary, and quality checks would be missing.
- **Copy table-by-table into the active database:** rejected because it has no single atomic visibility point.
- **Always replace the active file:** rejected because unchanged refreshes would churn publication identity and bytes without business benefit.
