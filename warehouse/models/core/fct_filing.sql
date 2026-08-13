select
    filing_key,
    company.company_key,
    filings.company_cik,
    filings.company_ticker,
    accession_number,
    form,
    filed_date,
    accepted_at,
    report_date,
    primary_document,
    is_amendment,
    case when is_amendment then 'amendment' else 'original' end as filing_version_type,
    source_snapshot,
    source_content_hash,
    ingestion_run_id
from {{ ref('stg_filings') }} as filings
inner join {{ ref('dim_company') }} as company
    on filings.company_cik = company.company_cik
