select fiscal_period_key
from {{ ref('dim_fiscal_period') }}
where period_start_date > period_end_date
   or duration_days <= 0
