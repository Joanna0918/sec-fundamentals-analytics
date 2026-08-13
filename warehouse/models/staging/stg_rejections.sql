select
    {{ stable_key([
        'source', 'record_type', 'reason_code', 'taxonomy', 'concept', 'unit',
        'accession_number', 'raw_record_json', 'source_content_hash'
    ]) }} as rejection_key,
    company_cik,
    company_ticker,
    source,
    record_type,
    reason_code,
    reason_detail,
    taxonomy,
    concept,
    unit,
    accession_number,
    raw_record_json,
    source_snapshot,
    source_content_hash,
    ingestion_run_id
from {{ ref('raw_rejections') }}
