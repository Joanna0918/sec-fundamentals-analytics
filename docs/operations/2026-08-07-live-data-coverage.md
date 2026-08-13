# Five-Company Live Data Coverage

## Snapshot status

The successful live run was curated into an immutable, portable demonstration bundle. This
report describes that dated evidence; it does not claim current data or guaranteed
FY2015–FY2026 completeness. The exact file inventory and integrity contract are in the
[bundle manifest](../../demo/live-2026-08-07/manifest.json).

| Field | Value |
| --- | --- |
| Portable database | `demo/live-2026-08-07/active.duckdb` |
| Source ingestion/publication run ID | `7dc228f7-5d2d-4a3b-8d44-c5940527dd6d` |
| Original build hash | `8d892e003b54bedd316c10f867e982ee455f52ea5382da7fb6dcc0cbacb12268` |
| Original business checksum | `615e7209ac42b94f3626d355f0f5b7d8935393bb8eaf3a3901839604cd0de799` |
| Published at | `2026-08-07 22:30:06 UTC` |
| Retrieval window | `2026-08-07 22:29:41–22:29:45 UTC` |

The manifest separates the original live identity from the portable publication identity.
Only machine-specific lineage paths changed; the builder compares normalized and modeled
business relations before accepting the bundle.

## Input and governed filing boundary

The raw layer preserves 3,517 filings, 126,198 facts, and 1,504 rejected normalization
records. Governed filing lineage contains 117 periodic filings: 29 `10-K` and 88 `10-Q`.
Other SEC forms remain in raw evidence but cannot enter analytical filing lineage.

## Published mart coverage

All four API marts are physical DuckDB tables.

| Mart | Rows |
| --- | ---: |
| `mart_company_annual` | 29 |
| `mart_company_quarterly` | 100 |
| `mart_data_quality` | 40 |
| `mart_metric_lineage` | 784 |

| Company | Annual fiscal years | Annual rows | Quarterly fiscal years | Quarterly rows |
| --- | --- | ---: | --- | ---: |
| AAPL | FY2015-FY2025 | 11 | FY2015-FY2026 | 44 |
| AMZN | FY2020-FY2025 | 6 | FY2020-FY2026 | 21 |
| GOOGL | FY2023-FY2025 | 3 | FY2023-FY2026 | 11 |
| META | FY2024-FY2025 | 2 | FY2024-FY2026 | 6 |
| MSFT | FY2020-FY2026 | 7 | FY2021-FY2026 | 18 |

The ranges above mean at least one mart row exists in each displayed fiscal-year span. They do not mean every metric or every quarter is populated.

## Annual metric coverage

Each cell lists fiscal years with a non-null value. `None` means the metric is null for every annual mart row currently available for that company.

| Company | Revenue | Gross profit | Operating income | Net income |
| --- | --- | --- | --- | --- |
| AAPL | FY2019-FY2025 | FY2015-FY2025 | FY2015-FY2025 | FY2015-FY2025 |
| AMZN | FY2020-FY2025 | None | FY2020-FY2025 | FY2020-FY2025 |
| GOOGL | FY2025 | None | FY2023-FY2025 | FY2023-FY2025 |
| META | FY2024-FY2025 | None | FY2024-FY2025 | FY2024-FY2025 |
| MSFT | FY2020-FY2026 | FY2020-FY2026 | FY2020-FY2026 | FY2020-FY2026 |

| Company | R&D expense | Operating cash flow | Capital expenditures | Free cash flow |
| --- | --- | --- | --- | --- |
| AAPL | FY2015-FY2025 | FY2017-FY2025 | FY2015-FY2025 | FY2017-FY2025 |
| AMZN | None | FY2020-FY2025 | None | None |
| GOOGL | FY2023-FY2025 | FY2023-FY2025 | FY2023-FY2025 | FY2023-FY2025 |
| META | FY2024-FY2025 | FY2024-FY2025 | FY2024-FY2025 | FY2024-FY2025 |
| MSFT | FY2020-FY2026 | FY2020-FY2026 | FY2020-FY2026 | FY2020-FY2026 |

Latest annual quality status:

| Company | Latest annual FY | Available metrics | Missing metrics | Warnings |
| --- | ---: | ---: | ---: | ---: |
| AAPL | 2025 | 8 | 0 | 0 |
| AMZN | 2025 | 4 | 4 | 4 |
| GOOGL | 2025 | 7 | 1 | 1 |
| META | 2025 | 7 | 1 | 1 |
| MSFT | 2026 | 8 | 0 | 0 |

The missing latest metrics are gross profit, R&D expense, capital expenditures, and free cash flow for AMZN; gross profit for GOOGL; and gross profit for META.

## Quarterly metric coverage

Each cell shows fiscal years containing at least one non-null quarterly value, followed by the exact number of non-null quarterly rows in parentheses. A fiscal year appearing here does not imply that all four quarters exist.

| Company | Revenue | Gross profit | Operating income | Net income |
| --- | --- | --- | --- | --- |
| AAPL | FY2019-FY2026 (30) | FY2015-FY2026 (43) | FY2015-FY2026 (43) | FY2015-FY2026 (43) |
| AMZN | FY2020-FY2026 (21) | None (0) | FY2020-FY2026 (21) | FY2020-FY2026 (21) |
| GOOGL | FY2025-FY2026 (4) | None (0) | FY2023-FY2026 (10) | FY2023-FY2026 (10) |
| META | FY2024-FY2026 (6) | None (0) | FY2024-FY2026 (6) | FY2024-FY2026 (6) |
| MSFT | FY2021-FY2026 (18) | FY2021-FY2026 (18) | FY2021-FY2026 (18) | FY2021-FY2026 (18) |

| Company | R&D expense | Operating cash flow | Capital expenditures | Free cash flow |
| --- | --- | --- | --- | --- |
| AAPL | FY2015-FY2026 (43) | FY2017-FY2026 (28) | FY2016-FY2026 (33) | FY2018-FY2026 (9) |
| AMZN | None (0) | FY2020-FY2026 (21) | None (0) | None (0) |
| GOOGL | FY2023-FY2026 (10) | FY2023-FY2026 (9) | FY2023-FY2026 (9) | FY2024-FY2026 (3) |
| META | FY2024-FY2026 (6) | FY2024-FY2026 (5) | FY2024-FY2026 (5) | FY2025-FY2026 (2) |
| MSFT | FY2021-FY2026 (18) | FY2021-FY2026 (18) | FY2021-FY2026 (18) | FY2021-FY2026 (18) |

## Known gaps and next ingestion milestone

- FY2026 annual data is currently complete only for MSFT. The other companies' FY2026 quarterly observations are not substitutes for completed annual results.
- The current SEC company-facts/submissions inputs do not provide a complete FY2015-FY2026 analytical window for all companies and metrics.
- AMZN, GOOGL, and META gross-profit coverage and AMZN R&D/capital-expenditure/free-cash-flow coverage require separately reviewed mapping work.
- Earlier fiscal years require the deferred historical-ingestion design, including SEC `filings.files` archive retrieval, restatement policy, mapping expansion, and explicit completeness thresholds.

The next full SEC ingestion can be run now for the repaired current-endpoint pipeline. A full ingestion that guarantees FY2015-FY2026 should wait until the deferred historical design is approved and implemented.
