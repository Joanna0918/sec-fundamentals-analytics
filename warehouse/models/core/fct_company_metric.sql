with direct_candidates as (
    select
        company_key,
        company_cik,
        company_ticker,
        metric_id,
        metric_key,
        reported_fiscal_year as fiscal_year,
        reported_fiscal_period as fiscal_period,
        filing_key,
        accession_number,
        filed_date,
        accepted_at,
        is_amendment,
        unit,
        reported_value as metric_value,
        'direct' as value_source,
        'reported' as derivation_method,
        sec_fact_key as source_fact_key,
        sec_fact_key as contributor_fact_keys,
        mapping_key,
        mapping_priority,
        source_snapshot,
        source_content_hash,
        ingestion_run_id,
        1 as method_preference
    from {{ ref('int_direct_metric_selection') }}
),

quarter_candidates as (
    select
        company_key,
        company_cik,
        company_ticker,
        metric_id,
        metric_key,
        fiscal_year,
        fiscal_period,
        filing_key,
        accession_number,
        filed_date,
        accepted_at,
        is_amendment,
        unit,
        derived_value as metric_value,
        'derived' as value_source,
        derivation_method,
        anchor_fact_key as source_fact_key,
        contributor_fact_keys,
        mapping_key,
        mapping_priority,
        source_snapshot,
        source_content_hash,
        ingestion_run_id,
        2 as method_preference
    from {{ ref('int_quarter_derivation_audit') }}
    where is_valid_derivation
),

free_cash_flow_candidates as (
    select
        company_key,
        company_cik,
        company_ticker,
        metric_id,
        metric_key,
        fiscal_year,
        fiscal_period,
        filing_key,
        accession_number,
        filed_date,
        accepted_at,
        is_amendment,
        unit,
        metric_value,
        'derived' as value_source,
        'operating_cash_flow_minus_capital_expenditures' as derivation_method,
        cast(null as varchar) as source_fact_key,
        contributor_fact_keys,
        cast(null as varchar) as mapping_key,
        cast(null as integer) as mapping_priority,
        source_snapshot,
        source_content_hash,
        ingestion_run_id,
        2 as method_preference
    from {{ ref('int_free_cash_flow_candidates') }}
),

all_candidates as (
    select * from direct_candidates
    union all
    select * from quarter_candidates
    union all
    select * from free_cash_flow_candidates
),

selected_per_filing as (
    select *
    from all_candidates
    qualify row_number() over (
        partition by company_key, metric_id, fiscal_year, fiscal_period, filing_key
        order by method_preference, mapping_priority nulls last, source_fact_key nulls last
    ) = 1
),

with_period as (
    select
        candidates.*,
        period.fiscal_period_key,
        row_number() over (
            partition by candidates.company_key, candidates.metric_id,
                candidates.fiscal_year, candidates.fiscal_period
            order by candidates.accepted_at desc, candidates.filed_date desc,
                candidates.is_amendment desc, candidates.filing_key desc
        ) = 1 as is_latest_valid
    from selected_per_filing as candidates
    inner join {{ ref('dim_fiscal_period') }} as period
        on candidates.company_key = period.company_key
        and candidates.fiscal_year = period.fiscal_year
        and candidates.fiscal_period = period.fiscal_period
)

select
    {{ stable_key(['company_key', 'metric_id', 'fiscal_year', 'fiscal_period', 'filing_key']) }}
        as company_metric_key,
    *
from with_period
