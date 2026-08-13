{{ config(tags=['fixture_only']) }}

select company_quarter_key
from {{ ref('mart_company_quarterly') }}
where company_ticker = 'AMZN'
  and fiscal_year = 2025
  and fiscal_period = 'Q1'
  and (
      revenue is not null
      or gross_margin is not null
      or operating_margin is not null
      or research_and_development_ratio is not null
      or free_cash_flow_margin is not null
  )
