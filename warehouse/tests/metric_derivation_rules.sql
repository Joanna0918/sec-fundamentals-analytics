{{ config(tags=['fixture_only']) }}

with assertions as (
    select
        count(*) filter (
            where company_ticker = 'MSFT' and fiscal_period = 'Q2'
              and derived_value = 120 and is_valid_derivation
        ) as valid_q2,
        count(*) filter (
            where company_ticker = 'MSFT' and fiscal_period = 'Q3'
              and derived_value = 140 and is_valid_derivation
        ) as valid_q3,
        count(*) filter (
            where company_ticker = 'GOOGL' and metric_key = 'revenue'
              and fiscal_year = 2025
              and fiscal_period = 'Q4' and refusal_reason = 'missing_quarter_contributor'
        ) as refused_q4
    from {{ ref('int_quarter_derivation_audit') }}
)

select * from assertions
where valid_q2 <> 1
   or valid_q3 <> 1
   or refused_q4 <> 1
