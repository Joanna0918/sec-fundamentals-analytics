with facts_ranked as (
    select
        *,
        row_number() over (
            partition by
                company_key, taxonomy, concept, unit,
                reported_value, period_start_date, period_end_date, accession_number
            order by sec_fact_key
        ) as exact_fact_rank
    from {{ ref('fct_sec_fact') }}
),

joined as (
    select
        facts.*,
        mappings.mapping_key,
        mappings.company_ticker as mapped_company_ticker,
        mappings.metric_id,
        mappings.metric_key,
        mappings.mapping_priority,
        mappings.taxonomy as mapped_taxonomy,
        mappings.expected_unit,
        mappings.forms as accepted_forms,
        mappings.duration_behavior,
        filing.accepted_at,
        filing.is_amendment,
        date_diff('day', facts.period_start_date, facts.period_end_date) + 1 as duration_days
    from facts_ranked as facts
    inner join {{ ref('fct_filing') }} as filing using (filing_key)
    left join {{ ref('int_metric_mapping_rules') }} as mappings
        on facts.concept = mappings.concept
),

classified as (
    select
        *,
        case
            when mapping_key is null then 'unsupported_concept'
            when company_ticker <> mapped_company_ticker then 'company_mismatch'
            when taxonomy <> mapped_taxonomy then 'taxonomy_mismatch'
            when unit <> expected_unit then 'unit_mismatch'
            when not list_contains(string_split(accepted_forms, '|'), form) then 'form_mismatch'
            when duration_behavior = 'duration' and period_start_date is null
                then 'duration_mismatch'
            when is_conflicting_duplicate then 'conflicting_fact'
            when exact_fact_rank > 1 then 'exact_duplicate_suppressed'
        end as rejection_reason,
        case
            when reported_fiscal_period = 'FY' and duration_days >= 300 then 'annual'
            when reported_fiscal_period in ('Q1', 'Q2', 'Q3', 'Q4')
                and duration_days between 70 and 110 then 'discrete_quarter'
            when reported_fiscal_period in ('Q1', 'Q2', 'Q3') and duration_days > 110
                then 'cumulative_ytd'
            else 'unsupported_period'
        end as period_kind
    from joined
)

select
    {{ stable_key(['sec_fact_key', 'mapping_key']) }} as candidate_key,
    *,
    rejection_reason is null as is_mapping_eligible
from classified
