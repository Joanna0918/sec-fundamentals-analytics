{{ config(tags=['fixture_only']) }}

with assertions as (
    select
        count(*) filter (
            where company_ticker = 'META'
              and unit = 'shares'
              and rejection_reason = 'unit_mismatch'
        ) as unit_rejections,
        count(*) filter (
            where company_ticker = 'AMZN'
              and reported_fiscal_period = 'Q1'
              and rejection_reason = 'conflicting_fact'
        ) as conflict_rejections
    from {{ ref('int_metric_candidate_audit') }}
)

select * from assertions
where unit_rejections <> 1
   or conflict_rejections <> 3
