# ADR 0001: Fixture-First Reproducibility

**Status:** Accepted
**Date:** 2026-08-12

## Context

SEC availability, payload evolution, and filing timing are external to the project. Tests that call the live service are slow, nondeterministic, and unsuitable as the only proof of financial selection rules. The pipeline still needs realistic SEC-shaped evidence and a deliberate path for checking current live connectivity.

## Decision

Commit a small five-company SEC fixture corpus with exact content hashes and use fixture mode as the safe default for local development and normal CI. Run the production Dagster assets, normalizer, real dbt build/tests, publication boundary, API, and frontend against these fixtures. Deny live client construction and Python socket connections in the end-to-end reliability test.

Keep live access explicit through `SEC_DATA_MODE=live`, a required identifying `SEC_USER_AGENT`, and a maximum of two requests per second. A manual GitHub workflow exercises live ingestion only through normalized Parquet and cannot publish.

## Consequences

- Pull requests receive stable source-to-API evidence without SEC availability.
- Golden data can encode direct, derived, missing, rejected, and conflicting cases.
- Fixture results demonstrate logic, not current market/company performance.
- Live payload changes require a reviewed minimized fixture and regression test before behavior changes.
- The manual smoke workflow is useful operational evidence but is not a required CI check.

## Rejected alternatives

- **Live SEC calls in normal CI:** rejected because availability and source changes would make unrelated pull requests flaky.
- **Mock only the final database/API:** rejected because it would bypass ingestion, normalization, dbt, and publication boundaries.
- **Commit generated Parquet or DuckDB outputs:** rejected because derived artifacts obscure reproducibility and create platform-dependent repository state.
