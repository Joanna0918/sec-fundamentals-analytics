select
    {{ stable_key(['company_cik']) }} as company_key,
    company_cik,
    company_ticker,
    company_name,
    exchange,
    fiscal_year_end
from {{ ref('dim_company_seed') }}
