{{ config(tags=['fixture_only']) }}

with counts as (
    select
        (select count(*) from {{ ref('mart_company_annual') }}) as annual_rows,
        (select count(*) from {{ ref('mart_company_quarterly') }}) as quarterly_rows,
        (select count(*) from {{ ref('mart_data_quality') }}) as quality_rows
)

select * from counts
where annual_rows <> 10
   or quarterly_rows <> 7
   or quality_rows <> 40
