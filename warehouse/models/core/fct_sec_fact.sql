with classified as (
    select
        facts.*,
        count(*) over (
            partition by
                company_cik, taxonomy, concept, unit, reported_value,
                period_start_date, period_end_date, accession_number
        ) as exact_duplicate_count,
        count(distinct reported_value) over (
            partition by
                company_cik, taxonomy, concept, unit,
                period_start_date, period_end_date, accession_number
        ) as conflicting_value_count
    from {{ ref('stg_sec_facts') }} as facts
)

select
    classified.sec_fact_key,
    company.company_key,
    filing.filing_key,
    classified.company_cik,
    classified.company_ticker,
    classified.taxonomy,
    classified.concept,
    classified.unit,
    classified.reported_value,
    classified.reported_value_text,
    classified.period_start_date,
    classified.period_end_date,
    classified.reported_fiscal_year,
    classified.reported_fiscal_period,
    classified.form,
    classified.filed_date,
    classified.accession_number,
    classified.frame,
    classified.source_duplicate_ordinal,
    classified.exact_duplicate_count,
    classified.conflicting_value_count,
    classified.exact_duplicate_count > 1 as is_exact_duplicate,
    classified.conflicting_value_count > 1 as is_conflicting_duplicate,
    case
        when classified.conflicting_value_count > 1 then 'conflicting_duplicate'
        when classified.exact_duplicate_count > 1 then 'exact_duplicate'
        else 'unique'
    end as duplicate_classification,
    classified.source_snapshot,
    classified.source_content_hash,
    classified.ingestion_run_id
from classified
inner join {{ ref('dim_company') }} as company
    on classified.company_cik = company.company_cik
inner join {{ ref('fct_filing') }} as filing
    on classified.accession_number = filing.accession_number
