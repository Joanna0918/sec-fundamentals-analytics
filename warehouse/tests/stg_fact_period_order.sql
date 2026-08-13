select sec_fact_key
from {{ ref('stg_sec_facts') }}
where period_start_date is not null
  and period_start_date > period_end_date
