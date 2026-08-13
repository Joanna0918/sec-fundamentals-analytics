select metric.company_metric_key
from {{ ref('fct_company_metric') }} as metric
inner join {{ ref('dim_metric') }} as definition using (metric_id)
where metric.unit <> definition.expected_unit
