# Curated Live SEC Demo — 2026-08-07

This immutable bundle is portable evidence from one successful live SEC ingestion and
publication. It is dated analytical evidence, not current market data or investment advice.

It contains the eleven source payloads used by the run, normalized Parquet, one validated
DuckDB API snapshot, and an integrity manifest. Machine-specific lineage locations were
replaced with paths rooted in this bundle; raw SEC bytes and content hashes are unchanged.

From the repository root:

```bash
make verify-demo
make demo
```

Fixtures under `tests/fixtures/` remain the canonical deterministic reproduction and CI path.
See the root README and `docs/operations/refresh-and-recovery.md` for limitations and refresh
instructions.
