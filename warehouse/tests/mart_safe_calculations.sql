select company_year_key
from {{ ref('mart_company_annual') }}
where (revenue = 0 and (
        gross_margin is not null
        or operating_margin is not null
        or research_and_development_ratio is not null
        or free_cash_flow_margin is not null
    ))
   or (gross_profit is not null and gross_margin <> gross_profit / nullif(revenue, 0))
   or (operating_income is not null and operating_margin <> operating_income / nullif(revenue, 0))
   or (
       research_and_development_expense is not null
       and research_and_development_ratio
           <> research_and_development_expense / nullif(revenue, 0)
   )
   or (free_cash_flow is not null and free_cash_flow_margin <> free_cash_flow / nullif(revenue, 0))
