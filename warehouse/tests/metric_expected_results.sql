{{ config(tags=['fixture_only']) }}

select
    expected.company_ticker,
    expected.metric_key,
    expected.fiscal_year,
    expected.fiscal_period,
    expected.expected_value,
    actual.metric_value,
    expected.value_source as expected_value_source,
    actual.value_source as actual_value_source,
    expected.accession_number as expected_accession,
    actual.accession_number as actual_accession
from {{ ref('expected_company_metrics') }} as expected
left join {{ ref('fct_company_metric') }} as actual
    on expected.company_ticker = actual.company_ticker
    and expected.metric_key = actual.metric_key
    and expected.fiscal_year = actual.fiscal_year
    and expected.fiscal_period = actual.fiscal_period
    and actual.is_latest_valid
where actual.company_metric_key is null
   or expected.expected_value <> actual.metric_value
   or expected.value_source <> actual.value_source
   or expected.accession_number <> actual.accession_number
