{{ config(materialized='view') }}

select
    sec_fact_key,
    company_key,
    filing_key,
    company_ticker,
    accession_number,
    taxonomy,
    concept,
    unit,
    reported_value,
    period_start_date,
    period_end_date,
    duplicate_classification,
    exact_duplicate_count,
    conflicting_value_count,
    source_snapshot,
    source_content_hash,
    ingestion_run_id
from {{ ref('fct_sec_fact') }}
where duplicate_classification <> 'unique'
