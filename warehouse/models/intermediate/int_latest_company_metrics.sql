select
    metric.*,
    period.period_start_date,
    period.period_end_date,
    period.fiscal_quarter,
    definition.display_name,
    definition.definition as metric_definition,
    definition.display_unit
from {{ ref('fct_company_metric') }} as metric
inner join {{ ref('dim_fiscal_period') }} as period using (fiscal_period_key)
inner join {{ ref('dim_metric') }} as definition using (metric_id)
where metric.is_latest_valid
