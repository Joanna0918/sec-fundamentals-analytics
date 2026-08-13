# ADR 0003: Governed Metric Mappings and Audited Quarter Derivation

**Status:** Accepted
**Date:** 2026-08-12

## Context

Companies can report economically comparable fundamentals under different XBRL concepts, duration shapes, filing versions, and units. A generic first-match rule can select an incompatible fact or silently confuse cumulative year-to-date values with discrete quarters.

## Decision

Define eight canonical metrics and company-specific XBRL mappings in governed seeds. Each mapping declares taxonomy, concept, exact unit, eligible forms, duration behavior, and explicit priority. Audit every candidate for company, taxonomy, unit, form, duration, duplicates, and conflicts before selection.

Prefer eligible direct discrete facts. Derive Q2/Q3 from cumulative year-to-date differences and Q4 from annual minus Q1–Q3 only with complete same-unit contributors. Derive free cash flow from operating cash flow minus capital expenditures. Preserve direct/derived status, method, contributor keys, filing/accession, amendment state, accepted/filed dates, snapshot, hash, and run lineage. Refused derivations and rejected candidates remain visible.

## Consequences

- Metric meaning is reviewable and tested for the fixed company universe.
- Missing or incompatible evidence remains null/warning rather than becoming a fabricated value.
- Company onboarding and new concept mappings require explicit governance and regression fixtures.
- The approach is intentionally not a generic XBRL ontology or automatic semantic mapper.
- Amendment and latest-filing ordering are deterministic and visible in lineage.

## Rejected alternatives

- **One global concept per metric:** rejected because revenue and other concepts differ across issuers and periods.
- **Accept any numeric unit and convert later:** rejected because unit coercion could manufacture invalid comparisons.
- **Treat every Q2/Q3 fact as a discrete quarter:** rejected because SEC company facts commonly include cumulative durations.
- **Fill missing values with zero or estimates:** rejected because it hides source uncertainty.
- **Drop rejected/conflicting records:** rejected because reviewers and operators need the evidence explaining canonical selection.
