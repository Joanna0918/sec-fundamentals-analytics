with cumulative as (
    select *
    from {{ ref('int_metric_candidate_audit') }}
    where is_mapping_eligible
      and period_kind = 'cumulative_ytd'
    qualify row_number() over (
        partition by company_key, metric_id, reported_fiscal_year, reported_fiscal_period
        order by accepted_at desc, filed_date desc, mapping_priority, sec_fact_key
    ) = 1
),

latest_direct as (
    select *
    from {{ ref('int_direct_metric_selection') }}
    qualify row_number() over (
        partition by company_key, metric_id, reported_fiscal_year, reported_fiscal_period
        order by accepted_at desc, filed_date desc, mapping_priority, sec_fact_key
    ) = 1
),

prior_periods as (
    select
        company_key,
        metric_id,
        reported_fiscal_year,
        reported_fiscal_period,
        unit,
        reported_value,
        sec_fact_key
    from cumulative
    union all
    select
        company_key,
        metric_id,
        reported_fiscal_year,
        reported_fiscal_period,
        unit,
        reported_value,
        sec_fact_key
    from latest_direct
    where reported_fiscal_period = 'Q1'
),

q2_q3 as (
    select
        current.company_key,
        current.company_cik,
        current.company_ticker,
        current.metric_id,
        current.metric_key,
        current.mapping_key,
        current.mapping_priority,
        current.reported_fiscal_year as fiscal_year,
        current.reported_fiscal_period as fiscal_period,
        current.unit,
        current.filing_key,
        current.accession_number,
        current.filed_date,
        current.accepted_at,
        current.is_amendment,
        current.source_snapshot,
        current.source_content_hash,
        current.ingestion_run_id,
        current.reported_value - prior.reported_value as derived_value,
        current.sec_fact_key as anchor_fact_key,
        concat_ws(',', prior.sec_fact_key, current.sec_fact_key) as contributor_fact_keys,
        case
            when prior.sec_fact_key is null then 'missing_prior_cumulative_contributor'
            when prior.unit <> current.unit then 'unit_mismatch'
        end as refusal_reason,
        case current.reported_fiscal_period
            when 'Q2' then 'cumulative_q2_minus_q1'
            when 'Q3' then 'cumulative_q3_minus_q2'
        end as derivation_method
    from cumulative as current
    left join prior_periods as prior
        on current.company_key = prior.company_key
        and current.metric_id = prior.metric_id
        and current.reported_fiscal_year = prior.reported_fiscal_year
        and prior.reported_fiscal_period = case current.reported_fiscal_period
            when 'Q2' then 'Q1'
            when 'Q3' then 'Q2'
        end
    where current.reported_fiscal_period in ('Q2', 'Q3')
),

q4 as (
    select
        annual.company_key,
        annual.company_cik,
        annual.company_ticker,
        annual.metric_id,
        annual.metric_key,
        annual.mapping_key,
        annual.mapping_priority,
        annual.reported_fiscal_year as fiscal_year,
        'Q4' as fiscal_period,
        annual.unit,
        annual.filing_key,
        annual.accession_number,
        annual.filed_date,
        annual.accepted_at,
        annual.is_amendment,
        annual.source_snapshot,
        annual.source_content_hash,
        annual.ingestion_run_id,
        annual.reported_value - q1.reported_value - q2.reported_value - q3.reported_value
            as derived_value,
        annual.sec_fact_key as anchor_fact_key,
        concat_ws(',', q1.sec_fact_key, q2.sec_fact_key, q3.sec_fact_key, annual.sec_fact_key)
            as contributor_fact_keys,
        case
            when q1.sec_fact_key is null or q2.sec_fact_key is null or q3.sec_fact_key is null
                then 'missing_quarter_contributor'
            when q1.unit <> annual.unit or q2.unit <> annual.unit or q3.unit <> annual.unit
                then 'unit_mismatch'
        end as refusal_reason,
        'annual_minus_q1_q2_q3' as derivation_method
    from latest_direct as annual
    left join latest_direct as q1
        on annual.company_key = q1.company_key
        and annual.metric_id = q1.metric_id
        and annual.reported_fiscal_year = q1.reported_fiscal_year
        and q1.reported_fiscal_period = 'Q1'
    left join latest_direct as q2
        on annual.company_key = q2.company_key
        and annual.metric_id = q2.metric_id
        and annual.reported_fiscal_year = q2.reported_fiscal_year
        and q2.reported_fiscal_period = 'Q2'
    left join latest_direct as q3
        on annual.company_key = q3.company_key
        and annual.metric_id = q3.metric_id
        and annual.reported_fiscal_year = q3.reported_fiscal_year
        and q3.reported_fiscal_period = 'Q3'
    where annual.reported_fiscal_period = 'FY'
)

select *, refusal_reason is null as is_valid_derivation from q2_q3
union all
select *, refusal_reason is null as is_valid_derivation from q4
