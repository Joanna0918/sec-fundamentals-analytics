select
    {{ stable_key(['company_ticker', 'metric_key', 'priority']) }} as mapping_key,
    company_ticker,
    metric.metric_id,
    mappings.metric_key,
    cast(priority as integer) as mapping_priority,
    taxonomy,
    concept,
    unit as expected_unit,
    forms,
    duration_behavior
from {{ ref('metric_mapping_seed') }} as mappings
inner join {{ ref('dim_metric') }} as metric using (metric_key)
