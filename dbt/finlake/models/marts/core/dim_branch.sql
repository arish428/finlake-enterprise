select
    branch_id,
    branch_code,
    branch_name,
    city,
    region,
    country_code,
    opened_date
from {{ ref('stg_branches') }}
