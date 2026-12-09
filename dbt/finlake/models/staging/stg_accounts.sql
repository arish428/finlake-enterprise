select
    account_id::bigint as account_id,
    account_number,
    customer_id::bigint as customer_id,
    product_id::bigint as product_id,
    branch_id::bigint as branch_id,
    currency_code,
    status,
    opened_date::date as opened_date,
    closed_date::date as closed_date,
    current_balance::numeric(18, 2) as current_balance,
    available_balance::numeric(18, 2) as available_balance,
    credit_limit::numeric(18, 2) as credit_limit,
    created_at::timestamp as created_at,
    updated_at::timestamp as updated_at,
    _batch_id
from {{ source('silver', 'accounts') }}
