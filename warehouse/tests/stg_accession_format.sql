select accession_number
from {{ ref('stg_filings') }}
where not regexp_matches(accession_number, '^[0-9]{10}-[0-9]{2}-[0-9]{6}$')
