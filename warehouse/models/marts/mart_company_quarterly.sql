with periods as (
    select *
    from {{ ref('dim_fiscal_period') }}
    where fiscal_period in ('Q1', 'Q2', 'Q3', 'Q4')
),

pivoted as (
    select
        periods.fiscal_period_key as company_quarter_key,
        periods.company_key,
        periods.company_cik,
        periods.company_ticker,
        periods.fiscal_year,
        periods.fiscal_period,
        periods.fiscal_quarter,
        periods.period_start_date,
        periods.period_end_date,
        max(metric_value) filter (where metric_key = 'revenue') as revenue,
        max(metric_value) filter (where metric_key = 'gross_profit') as gross_profit,
        max(metric_value) filter (where metric_key = 'operating_income') as operating_income,
        max(metric_value) filter (where metric_key = 'net_income') as net_income,
        max(metric_value) filter (
            where metric_key = 'research_and_development_expense'
        ) as research_and_development_expense,
        max(metric_value) filter (
            where metric_key = 'operating_cash_flow'
        ) as operating_cash_flow,
        max(metric_value) filter (
            where metric_key = 'capital_expenditures'
        ) as capital_expenditures,
        max(metric_value) filter (where metric_key = 'free_cash_flow') as free_cash_flow,
        max(value_source) filter (where metric_key = 'revenue') as revenue_value_source,
        max(value_source) filter (
            where metric_key = 'free_cash_flow'
        ) as free_cash_flow_value_source,
        max(accession_number) filter (where metric_key = 'revenue') as revenue_accession_number,
        max(filed_date) filter (where metric_key = 'revenue') as revenue_filed_date,
        max(accepted_at) as data_freshness_at,
        count(metrics.company_metric_key) as selected_metric_count,
        count(*) filter (where value_source = 'derived') as derived_metric_count
    from periods
    left join {{ ref('int_latest_company_metrics') }} as metrics using (fiscal_period_key)
    group by all
),

with_prior as (
    select
        *,
        lag(revenue) over (
            partition by company_key, fiscal_quarter
            order by fiscal_year
        ) as prior_year_revenue
    from pivoted
)

select
    *,
    (revenue - prior_year_revenue) / nullif(prior_year_revenue, 0) as revenue_yoy_growth,
    gross_profit / nullif(revenue, 0) as gross_margin,
    operating_income / nullif(revenue, 0) as operating_margin,
    research_and_development_expense / nullif(revenue, 0) as research_and_development_ratio,
    free_cash_flow / nullif(revenue, 0) as free_cash_flow_margin
from with_prior
