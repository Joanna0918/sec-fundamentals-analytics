with filing_coverage as (
    select company_key, count(*) as filing_count
    from {{ ref('fct_filing') }}
    group by company_key
),

fact_coverage as (
    select company_key, count(*) as fact_count
    from {{ ref('fct_sec_fact') }}
    group by company_key
),

lineage_coverage as (
    select company_key, count(*) as lineage_count
    from {{ ref('mart_metric_lineage') }}
    group by company_key
),

quality_coverage as (
    select company_key, count(distinct metric_id) as metric_count
    from {{ ref('mart_data_quality') }}
    group by company_key
)

select company.company_key
from {{ ref('dim_company') }} as company
left join filing_coverage using (company_key)
left join fact_coverage using (company_key)
left join lineage_coverage using (company_key)
left join quality_coverage using (company_key)
where coalesce(filing_count, 0) = 0
   or coalesce(fact_count, 0) = 0
   or coalesce(lineage_count, 0) = 0
   or coalesce(metric_count, 0) <> 8
