{{ config(tags=['fixture_only']) }}

select company_metric_key
from {{ ref('fct_company_metric') }}
where company_ticker = 'AMZN'
  and metric_key = 'revenue'
  and fiscal_year = 2025
  and fiscal_period = 'Q1'
