with source as (
    select * from {{ ref('raw_filings') }}
)

select
    {{ stable_key(['accession_number']) }} as filing_key,
    trim(company_cik) as company_cik,
    upper(trim(company_ticker)) as company_ticker,
    upper(trim(accession_number)) as accession_number,
    upper(trim(form)) as form,
    cast(filed_date as date) as filed_date,
    cast(accepted_at as timestamp with time zone) as accepted_at,
    cast(report_date as date) as report_date,
    trim(primary_document) as primary_document,
    cast(is_amendment as boolean) as is_amendment,
    source_snapshot,
    source_content_hash,
    ingestion_run_id
from source
where upper(trim(form)) in ('10-K', '10-Q', '10-K/A', '10-Q/A')
