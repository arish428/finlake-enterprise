select
    product_id,
    product_code,
    product_name,
    product_family,
    currency_code
from {{ ref('stg_products') }}
