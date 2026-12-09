select
    branch_id::bigint as branch_id,
    branch_code,
    branch_name,
    city,
    region,
    country_code,
    opened_date::date as opened_date
from {{ source('silver', 'branches') }}
