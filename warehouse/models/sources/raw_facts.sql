select *
from {{ parquet_scan('facts') }}
