{{ config(tags=['fixture_only']) }}

select annual.company_year_key
from {{ ref('mart_company_annual') }} as annual
left join {{ ref('mart_metric_lineage') }} as lineage
    on annual.company_key = lineage.company_key
    and annual.fiscal_year = lineage.fiscal_year
    and lineage.fiscal_period = 'FY'
    and lineage.metric_key = 'revenue'
where annual.company_ticker = 'MSFT'
  and annual.fiscal_year = 2025
  and (
      annual.revenue <> 520
      or annual.revenue_accession_number <> '0000789019-25-000004'
      or lineage.metric_value <> annual.revenue
      or lineage.accession_number <> annual.revenue_accession_number
      or lineage.source_snapshot not like '%9cf8041a9cb509fd5e5a4e415d0a210ca45c91d3bac7a6c325f1d2c33413ff8e.json'
      or lineage.source_content_hash <> '9cf8041a9cb509fd5e5a4e415d0a210ca45c91d3bac7a6c325f1d2c33413ff8e'
  )
