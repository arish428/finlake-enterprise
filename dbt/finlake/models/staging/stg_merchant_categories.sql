select
    mcc,
    category_name,
    category_group
from {{ source('silver', 'merchant_categories') }}
