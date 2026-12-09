select
    md5(account.account_id::text) as account_sk,
    account.account_id,
    account.account_number,
    account.customer_id,
    account.product_id,
    product.product_code,
    product.product_family,
    account.branch_id,
    branch.branch_code,
    account.currency_code,
    account.status,
    account.opened_date,
    account.closed_date,
    account.current_balance,
    account.available_balance,
    account.credit_limit
from {{ ref('stg_accounts') }} as account
inner join {{ ref('stg_products') }} as product
    on product.product_id = account.product_id
inner join {{ ref('stg_branches') }} as branch
    on branch.branch_id = account.branch_id
