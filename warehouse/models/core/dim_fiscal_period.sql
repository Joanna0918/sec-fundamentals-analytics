with reported_periods as (
    select distinct
        company_key,
        company_cik,
        company_ticker,
        reported_fiscal_year as fiscal_year,
        reported_fiscal_period as fiscal_period,
        case reported_fiscal_period
            when 'Q1' then 1
            when 'Q2' then 2
            when 'Q3' then 3
            when 'Q4' then 4
        end as fiscal_quarter,
        period_start_date,
        period_end_date,
        date_diff('day', period_start_date, period_end_date) + 1 as duration_days
    from {{ ref('fct_sec_fact') }}
    where period_start_date is not null
      and reported_fiscal_year is not null
      and reported_fiscal_period in ('Q1', 'Q2', 'Q3', 'Q4', 'FY')
),

ranked as (
    select
        *,
        row_number() over (
            partition by company_key, fiscal_year, fiscal_period
            order by duration_days, period_end_date desc, period_start_date desc
        ) as period_rank
    from reported_periods
),

selected_reported as (
    select * exclude (period_rank)
    from ranked
    where period_rank = 1
),

derived_q4 as (
    select
        annual.company_key,
        annual.company_cik,
        annual.company_ticker,
        annual.fiscal_year,
        'Q4' as fiscal_period,
        4 as fiscal_quarter,
        q3.period_end_date + interval 1 day as period_start_date,
        annual.period_end_date,
        date_diff('day', q3.period_end_date + interval 1 day, annual.period_end_date) + 1
            as duration_days
    from selected_reported as annual
    inner join selected_reported as q3
        on annual.company_key = q3.company_key
        and annual.fiscal_year = q3.fiscal_year
        and q3.fiscal_period = 'Q3'
    where annual.fiscal_period = 'FY'
      and q3.period_end_date < annual.period_end_date
),

all_periods as (
    select * from selected_reported
    union all
    select * from derived_q4
)

select
    {{ stable_key(['company_key', 'fiscal_year', 'fiscal_period']) }} as fiscal_period_key,
    company_key,
    company_cik,
    company_ticker,
    fiscal_year,
    fiscal_period,
    fiscal_quarter,
    period_start_date,
    period_end_date,
    duration_days
from all_periods
