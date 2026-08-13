select *
from {{ parquet_scan('rejections') }}
