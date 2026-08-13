# Raw Data Contracts

The ingestion layer preserves SEC source evidence while exposing deterministic, typed records to DuckDB and dbt. Raw JSON remains the authoritative response; Parquet is a normalized projection, not a replacement for the source snapshot.

## Lineage requirements

Every accepted filing and fact contains:

- the source snapshot path;
- the SHA-256 of the exact snapshot bytes; and
- the ingestion run ID.

Normalization verifies the declared SHA-256 before parsing. A snapshot with mismatched lineage or an unsupported company CIK fails the batch rather than producing records with uncertain provenance.

## Parquet layout

```text
data/parquet/
|-- filings/company_ticker=<TICKER>/part-00000.parquet
|-- facts/company_ticker=<TICKER>/part-00000.parquet
`-- rejections/company_ticker=<TICKER>/part-00000.parquet
```

Rows are sorted by stable business fields before writing. A logical company partition is written to a temporary file and atomically published. An identical rerun reuses the existing file; a changed logical partition replaces that one file rather than appending duplicate rows.

## Filings dataset

**Grain:** one normalized row per submissions-array entry, keyed downstream by accession number.

| Field | Arrow type | Notes |
|---|---|---|
| `company_cik` | string | Ten-digit SEC CIK |
| `company_ticker` | string | Approved version-one ticker |
| `accession_number` | string | SEC accession in `##########-##-######` form |
| `form` | string | Reported SEC form |
| `filed_date` | date32 | Filing date |
| `accepted_at` | UTC timestamp | SEC acceptance timestamp |
| `report_date` | date32 | Financial report date |
| `primary_document` | string | Filing document used for accession links |
| `is_amendment` | boolean | True when the form ends in `/A` |
| lineage fields | string | Snapshot path, content hash, and run ID |

Malformed or incomplete parallel-array entries are retained in `rejections` rather than partially populated as filings.

## Facts dataset

**Grain:** one reported fact entry per taxonomy, concept, unit, accession, and financial period. Exact duplicates and conflicting values remain present here so dbt can classify them with full source lineage.

| Field | Arrow type | Notes |
|---|---|---|
| `company_cik`, `company_ticker` | string | Governed company identity |
| `taxonomy`, `concept`, `unit` | string | Original SEC XBRL identity |
| `value` | decimal(38,9) | Numeric value; never converted between units |
| `value_text` | string | Source numeric representation used during parsing |
| `start_date` | nullable date32 | Null for instant facts |
| `end_date` | date32 | Required period end |
| `fiscal_year`, `fiscal_period` | nullable integer/string | SEC `fy` and `fp` values |
| `form`, `filed_date`, `accession_number` | typed fields | Filing availability lineage |
| `frame` | nullable string | SEC frame when supplied |
| lineage fields | string | Snapshot path, content hash, and run ID |

Values with more than 29 integer digits or nine non-zero fractional digits cannot fit `decimal(38,9)` without loss and are rejected. They are never rounded. This warehouse contract is sufficient for the approved USD fundamentals and does not claim to be a generic XBRL numeric representation.

## Rejections dataset

**Grain:** one normalization or governed-unit validation result for a source record.

The dataset records company identity when available, source and record type, stable reason code, human-readable detail, taxonomy/concept/unit/accession context, a deterministic JSON representation of the source record, and complete snapshot/run lineage.

Important reason codes include:

- `missing_required_field`;
- `invalid_filing_field` or `invalid_fact_field`;
- `unsupported_numeric_precision`;
- `invalid_record_shape`, `invalid_units_shape`, or `invalid_unit_facts_shape`; and
- `incompatible_mapped_unit`.

A structurally valid fact in an incompatible unit remains in `facts` for complete reported-fact lineage and also receives an `incompatible_mapped_unit` validation row. Canonical metric models must use the governed expected unit and must not coerce the incompatible value.
