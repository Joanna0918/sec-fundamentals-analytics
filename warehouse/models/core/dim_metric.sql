select
    {{ stable_key(['metric_key']) }} as metric_id,
    metric_key,
    display_name,
    definition,
    expected_unit,
    display_unit,
    aggregation_behavior
from {{ ref('dim_metric_seed') }}
