select *
from {{ parquet_scan('filings') }}
