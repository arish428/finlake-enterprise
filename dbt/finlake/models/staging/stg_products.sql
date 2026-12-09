select
    product_id::bigint as product_id,
    product_code,
    product_name,
    product_family,
    currency_code
from {{ source('silver', 'products') }}
