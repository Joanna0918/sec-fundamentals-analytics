{% macro parquet_scan(dataset) -%}
    read_parquet(
        '{{ env_var("DBT_PARQUET_ROOT", "../data/parquet") | replace("'", "''") }}/{{ dataset }}/**/*.parquet',
        hive_partitioning = true
    )
{%- endmacro %}
