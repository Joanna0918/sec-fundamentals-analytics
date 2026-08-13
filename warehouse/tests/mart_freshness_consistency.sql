select data_quality_key
from {{ ref('mart_data_quality') }}
where (coverage_status = 'available' and (
        data_freshness_at is null or freshness_status <> 'available'
    ))
   or (coverage_status = 'missing' and freshness_status <> 'unavailable')
