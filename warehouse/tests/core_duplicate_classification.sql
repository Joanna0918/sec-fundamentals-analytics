{{ config(tags=['fixture_only']) }}

with expected as (
    select
        count(*) filter (where duplicate_classification = 'conflicting_duplicate') as conflicts,
        count(*) filter (where is_exact_duplicate) as exact_duplicates
    from {{ ref('fct_sec_fact') }}
    where company_ticker = 'AMZN'
      and concept = 'RevenueFromContractWithCustomerExcludingAssessedTax'
      and reported_fiscal_period = 'Q1'
)

select *
from expected
where conflicts <> 3
   or exact_duplicates <> 2
