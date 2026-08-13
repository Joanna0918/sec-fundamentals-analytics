{{ config(tags=['fixture_only']) }}

with expected as (
    select *
    from {{ ref('mart_data_quality') }}
    where company_ticker = 'AMZN'
      and metric_key = 'research_and_development_expense'
)

select * from expected
where coverage_status <> 'missing'
   or validation_status <> 'warning'
   or data_freshness_at is not null

union all

select *
from expected
where (select count(*) from expected) <> 1
