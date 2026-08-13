select
    company_key,
    metric_id,
    fiscal_year,
    fiscal_period,
    count(*) as row_count
from {{ ref('mart_metric_lineage') }}
group by company_key, metric_id, fiscal_year, fiscal_period
having count(*) > 1
