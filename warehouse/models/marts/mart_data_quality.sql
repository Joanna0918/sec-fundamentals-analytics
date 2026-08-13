with latest_year as (
    select company_key, max(fiscal_year) as fiscal_year
    from {{ ref('dim_fiscal_period') }}
    where fiscal_period = 'FY'
    group by company_key
),

company_metrics as (
    select
        company.company_key,
        company.company_cik,
        company.company_ticker,
        metric.metric_id,
        metric.metric_key,
        metric.expected_unit,
        latest_year.fiscal_year
    from {{ ref('dim_company') }} as company
    cross join {{ ref('dim_metric') }} as metric
    inner join latest_year using (company_key)
),

annual_coverage as (
    select
        company_key,
        metric_id,
        fiscal_year,
        metric_value,
        filed_date,
        accepted_at,
        accession_number,
        value_source
    from {{ ref('int_latest_company_metrics') }}
    where fiscal_period = 'FY'
),

candidate_issues as (
    select
        company_key,
        metric_id,
        count(*) filter (where rejection_reason is not null) as rejected_candidate_count,
        count(*) filter (where rejection_reason = 'conflicting_fact') as conflicting_fact_count
    from {{ ref('int_metric_candidate_audit') }}
    where mapped_company_ticker = company_ticker
    group by company_key, metric_id
),

derived_quarters as (
    select company_key, metric_id, count(*) as derived_quarter_count
    from {{ ref('fct_company_metric') }}
    where is_latest_valid
      and value_source = 'derived'
      and fiscal_period in ('Q1', 'Q2', 'Q3', 'Q4')
    group by company_key, metric_id
),

normalization_rejections as (
    select
        company.company_key,
        mapping.metric_id,
        count(*) as normalization_rejection_count
    from {{ ref('stg_rejections') }} as rejection
    inner join {{ ref('dim_company') }} as company using (company_ticker)
    inner join {{ ref('int_metric_mapping_rules') }} as mapping
        on rejection.company_ticker = mapping.company_ticker
        and rejection.concept = mapping.concept
    group by company.company_key, mapping.metric_id
)

select
    {{ stable_key(['grid.company_key', 'grid.metric_id', 'grid.fiscal_year']) }}
        as data_quality_key,
    grid.company_key,
    grid.company_cik,
    grid.company_ticker,
    grid.metric_id,
    grid.metric_key,
    grid.expected_unit,
    grid.fiscal_year,
    case when coverage.metric_value is null then 'missing' else 'available' end as coverage_status,
    coverage.metric_value as latest_annual_value,
    coverage.value_source,
    coverage.accession_number,
    coverage.filed_date as latest_filing_date,
    coverage.accepted_at as data_freshness_at,
    case when coverage.accepted_at is null then 'unavailable' else 'available' end
        as freshness_status,
    coalesce(issues.rejected_candidate_count, 0) as rejected_candidate_count,
    coalesce(rejections.normalization_rejection_count, 0) as normalization_rejection_count,
    coalesce(issues.conflicting_fact_count, 0) as conflicting_fact_count,
    coalesce(derived.derived_quarter_count, 0) as derived_quarter_count,
    case
        when coverage.metric_value is null then 'warning'
        when coalesce(issues.rejected_candidate_count, 0) > 0
          or coalesce(rejections.normalization_rejection_count, 0) > 0 then 'warning'
        else 'pass'
    end as validation_status,
    'validated_by_dbt_build' as dbt_validation_status
from company_metrics as grid
left join annual_coverage as coverage
    on grid.company_key = coverage.company_key
    and grid.metric_id = coverage.metric_id
    and grid.fiscal_year = coverage.fiscal_year
left join candidate_issues as issues
    on grid.company_key = issues.company_key
    and grid.metric_id = issues.metric_id
left join normalization_rejections as rejections
    on grid.company_key = rejections.company_key
    and grid.metric_id = rejections.metric_id
left join derived_quarters as derived
    on grid.company_key = derived.company_key
    and grid.metric_id = derived.metric_id
