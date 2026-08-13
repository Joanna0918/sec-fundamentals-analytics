with source as (
    select * from {{ ref('raw_facts') }}
),

numbered as (
    select
        *,
        row_number() over (
            partition by
                company_cik, taxonomy, concept, unit, value, start_date, end_date,
                fiscal_year, fiscal_period, form, filed_date, accession_number, frame,
                source_content_hash
            order by source_snapshot, ingestion_run_id
        ) as source_duplicate_ordinal
    from source
)

select
    {{ stable_key([
        'company_cik', 'taxonomy', 'concept', 'unit', 'value', 'start_date', 'end_date',
        'fiscal_year', 'fiscal_period', 'form', 'filed_date', 'accession_number', 'frame',
        'source_content_hash', 'source_duplicate_ordinal'
    ]) }} as sec_fact_key,
    trim(company_cik) as company_cik,
    upper(trim(company_ticker)) as company_ticker,
    trim(taxonomy) as taxonomy,
    trim(concept) as concept,
    trim(unit) as unit,
    cast(value as decimal(38, 9)) as reported_value,
    value_text as reported_value_text,
    cast(start_date as date) as period_start_date,
    cast(end_date as date) as period_end_date,
    cast(fiscal_year as integer) as reported_fiscal_year,
    upper(trim(fiscal_period)) as reported_fiscal_period,
    upper(trim(form)) as form,
    cast(filed_date as date) as filed_date,
    upper(trim(accession_number)) as accession_number,
    frame,
    source_duplicate_ordinal,
    source_snapshot,
    source_content_hash,
    ingestion_run_id
from numbered
