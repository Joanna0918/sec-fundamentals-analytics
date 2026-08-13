with ranked as (
    select
        *,
        row_number() over (
            partition by company_key, metric_id, reported_fiscal_year,
                reported_fiscal_period, filing_key
            order by mapping_priority, sec_fact_key
        ) as filing_candidate_rank
    from {{ ref('int_metric_candidate_audit') }}
    where is_mapping_eligible
      and period_kind in ('annual', 'discrete_quarter')
)

select *
from ranked
where filing_candidate_rank = 1
