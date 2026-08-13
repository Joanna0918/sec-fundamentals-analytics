with direct as (
    select * from {{ ref('int_direct_metric_selection') }}
),

paired as (
    select
        cash.company_key,
        cash.company_cik,
        cash.company_ticker,
        metric.metric_id,
        metric.metric_key,
        cash.reported_fiscal_year as fiscal_year,
        cash.reported_fiscal_period as fiscal_period,
        cash.filing_key,
        cash.accession_number,
        cash.filed_date,
        cash.accepted_at,
        cash.is_amendment,
        metric.expected_unit as unit,
        cash.reported_value - capex.reported_value as metric_value,
        concat_ws(',', cash.sec_fact_key, capex.sec_fact_key) as contributor_fact_keys,
        cash.source_snapshot,
        cash.source_content_hash,
        cash.ingestion_run_id
    from direct as cash
    inner join direct as capex
        on cash.company_key = capex.company_key
        and cash.reported_fiscal_year = capex.reported_fiscal_year
        and cash.reported_fiscal_period = capex.reported_fiscal_period
        and cash.filing_key = capex.filing_key
        and capex.metric_key = 'capital_expenditures'
    inner join {{ ref('dim_metric') }} as metric
        on metric.metric_key = 'free_cash_flow'
    where cash.metric_key = 'operating_cash_flow'
      and cash.unit = capex.unit
)

select * from paired
