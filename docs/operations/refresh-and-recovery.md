# Refresh and Recovery Runbook

## Safety model

Fixture mode is the default and the only automated CI mode. Live mode must be explicit, supply an identifying SEC User-Agent, and stays at or below two requests per second. Every warehouse refresh builds and validates an isolated candidate; failures preserve the last valid `data/warehouse/active.duckdb`.

Mutable raw data, metadata, Parquet, DuckDB databases, Dagster state, and dbt output under
`data/` stay local and are ignored by Git. The dated bundle under `demo/` is the narrow,
immutable exception.

## Inspect the committed live demo

After installation, verify all raw hashes, Parquet fingerprints and lineage, warehouse
checksums/grains, and representative API responses:

```bash
make verify-demo
make demo
```

Open `http://127.0.0.1:5173`; the API documentation remains at
`http://127.0.0.1:8000/docs`. `make demo` sets `API_DUCKDB_PATH` only for its API process and
does not copy or mutate the bundle. See the [bundle README](../../demo/live-2026-08-07/README.md)
and [manifest](../../demo/live-2026-08-07/manifest.json).

## Install and validate

```bash
make install
make test
```

The aggregate target runs Python formatting/lint/types, unit and integration tests, API contracts, frontend tests, and the production frontend build.

## Complete fixture refresh

```bash
make reproduce-fixtures
```

Expected result: all seven assets materialize, dbt passes, and `data/warehouse/active.duckdb` exists. Fixture mode makes no SEC request. Run it twice to observe unchanged raw snapshots and unchanged business publication.

To isolate this generated state, override `SEC_DATA_ROOT`, for example
`SEC_DATA_ROOT=/tmp/sec-fixtures make reproduce-fixtures`.

Start the applications:

```bash
make dev
```

- Dashboard: `http://127.0.0.1:5173`
- API documentation: `http://127.0.0.1:8000/docs`
- Health: `http://127.0.0.1:8000/health`

`http://127.0.0.1:8000/` returning `{"detail":"Not Found"}` is expected; the API has no root route.

## Intentional live refresh

Use a real name and monitored email:

```bash
SEC_DATA_MODE=live \
SEC_USER_AGENT="Your Name your.email@example.com" \
SEC_DATA_ROOT=data \
SEC_MAX_REQUESTS_PER_SECOND=2 \
make refresh-fixtures
```

Despite the historical Make target name, resource mode comes from `SEC_DATA_MODE`; this command performs the full live fetch, normalize, dbt, validate, and publish graph. It does not guarantee complete FY2015–FY2026 history. Current SEC endpoints and governed mappings provide partial company/metric ranges documented in [Five-Company Live Data Coverage](2026-08-07-live-data-coverage.md).

For connectivity and normalization without any warehouse build or publication:

```bash
SEC_DATA_MODE=live \
SEC_USER_AGENT="Your Name your.email@example.com" \
SEC_DATA_ROOT=data/smoke \
SEC_MAX_REQUESTS_PER_SECOND=2 \
make live-sec-smoke
```

This selects only company universe, submissions, company facts, and normalized Parquet. GitHub also exposes this path as the manual **Live SEC ingestion smoke** workflow.

## Restart without refetching the SEC

If live raw ingestion and Parquet normalization succeeded but dbt or publication failed, repair the model/configuration issue and reuse the existing Parquet:

```bash
SEC_DATA_ROOT=data make publish-existing-live
```

The target selects `dbt_models`, `warehouse_validation`, and `api_ready_snapshot` from the stored Dagster graph and sets `DBT_DATA_MODE=live`. It does not make another SEC request.

## Verify publication

Start the API and inspect its stable publication record:

```bash
make api
curl --silent http://127.0.0.1:8000/health
```

For direct inspection:

```bash
.venv/bin/python - <<'PY'
import duckdb

connection = duckdb.connect("data/warehouse/active.duckdb", read_only=True)
print(connection.execute("select * from governance.snapshot_publication").fetchall())
print(connection.execute("select count(*) from marts.mart_metric_lineage").fetchone())
connection.close()
PY
```

The publication row contains run ID, build hash, ordered business checksum, and publication time. An identical business result returns `unchanged` and preserves the active file bytes and stored publication identity.

## Failure classes and recovery

Failure records are written to `data/metadata/warehouse_runs/<run-id>.json` with status, stable failure class, owning asset, concise error, and UTC timestamp.

| Failure class | Owning stage | What remains safe | Recovery |
|---|---|---|---|
| `sec_or_network_availability_failure` | Source ingestion asset | Existing raw, Parquet, and last valid active snapshot | Check SEC availability, identity, and rate settings; retry the live refresh later |
| `malformed_source_payload` | Source or normalization asset | Existing evidence and last valid active snapshot | Inspect source/schema error; minimize it into a fixture before changing behavior; rerun ingestion |
| `dbt_model_or_test_failure` | `dbt_models` or `warehouse_validation` | Candidate is not published; last valid snapshot remains active | Inspect dbt diagnostics and failure record; fix and run `make publish-existing-live` when Parquet is sound |
| `api_snapshot_publication_failure` | `api_ready_snapshot` | Atomic replacement did not expose a partial database; last valid snapshot remains active | Check filesystem permissions/space and candidate validity; retry publication through `make publish-existing-live` |

Never delete or overwrite the active snapshot as a first recovery step. Resolve the cause and let candidate validation/publication replace it safely.

## Quality warnings are not hard failures

An incompatible unit, unsupported concept, conflicting fact, exact duplicate, or refused quarter derivation is retained as normalization or dbt audit evidence. It may produce a data-health warning or null metric without failing the entire refresh. Investigate the relevant rejection/audit row and accession before changing a mapping. A mapping change is complete only when represented by a minimized fixture and regression test.

## Alert-emission interface

This repository does not implement production paging. The operational emission boundary is a failed Dagster run plus `warehouse_runs/<run-id>.json`. A future adapter can forward these stable fields without changing pipeline semantics:

- `run_id`;
- `failure_class`;
- `failed_asset_context`;
- `recorded_at`; and
- concise `error`.

Route source availability separately from malformed payload and model/publication failures so operators can choose retry versus engineering review.

## Trace fixture MSFT revenue

After `make refresh-fixtures`, query the API:

```bash
curl --silent "http://127.0.0.1:8000/api/companies/MSFT/metrics?metric=revenue&period=annual&start_year=2025&end_year=2025"
```

The fixture result is `520.000000000` USD, direct/reported, accession `0000789019-25-000004`. Query its warehouse lineage and discover the portable run's raw snapshot/hash:

```bash
.venv/bin/python - <<'PY'
import duckdb

connection = duckdb.connect("data/warehouse/active.duckdb", read_only=True)
row = connection.execute("""
    select metric_value, value_source, derivation_method, accession_number,
           source_snapshot, source_content_hash
    from marts.mart_metric_lineage
    where company_ticker = 'MSFT' and metric_key = 'revenue'
      and fiscal_year = 2025 and fiscal_period = 'FY'
""").fetchone()
print(row)
connection.close()
PY
```

The raw file is content-addressed immutable evidence; verify its bytes with `shasum -a 256 <source_snapshot>` and compare the result with `source_content_hash`.

Inspect the normalized fact feeding the governed mapping:

```bash
.venv/bin/python - <<'PY'
import duckdb

connection = duckdb.connect()
rows = connection.execute("""
    select company_ticker, concept, value, fiscal_year, fiscal_period,
           accession_number, source_snapshot, source_content_hash
    from read_parquet('data/parquet/facts/**/*.parquet')
    where company_ticker = 'MSFT'
      and concept = 'RevenueFromContractWithCustomerExcludingAssessedTax'
      and accession_number = '0000789019-25-000004'
    order by end_date desc
""").fetchall()
print(rows)
connection.close()
PY
```

## Troubleshooting

- **`SEC_USER_AGENT is required`:** provide a real identifying name/email and set `SEC_DATA_MODE=live` only for intentional live runs.
- **Rate setting rejected:** `SEC_MAX_REQUESTS_PER_SECOND` must be greater than zero and no more than `2`.
- **Only recent years are present:** current SEC submissions/company-facts endpoints do not guarantee the requested historical window; do not treat missing history as zero.
- **Fixture golden tests fail on live data:** ensure `DBT_DATA_MODE=live`; normal `make refresh-fixtures` inherits the live SEC mode.
- **dbt build fails:** inspect the tail of the Dagster error and candidate target `run_results.json`; retain the active snapshot.
- **No active snapshot:** complete a successful fixture or live refresh before starting the API.
- **Port already in use:** stop the existing Uvicorn/Vite process or launch it on a different port.
- **API root returns 404:** expected; use `/docs`, `/health`, or `/api/...`.
- **Frontend shows API error:** confirm FastAPI is running at port 8000 and Vite's proxy can reach it.

## Optional local cleanup

Cleanup is intentionally never automatic. After confirming the target path, you may remove
an isolated scratch data root you created yourself. For the default mutable state, inspect
`data/` first and move it to the operating-system Trash if it is no longer needed. Never
remove `demo/live-2026-08-07/`; it is committed evidence, and `make verify-demo` should pass
before and after local cleanup.

See the [Architecture Overview](../architecture/overview.md) for publication boundaries and the [Metric Catalog](../metrics/catalog.md) for selection and derivation rules.
