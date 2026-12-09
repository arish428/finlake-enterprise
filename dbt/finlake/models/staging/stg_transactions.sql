select
    transaction_id::bigint as transaction_id,
    account_id::bigint as account_id,
    posted_at::timestamp as posted_at,
    posting_date::date as posting_date,
    amount::numeric(18, 2) as amount,
    currency_code,
    transaction_type,
    channel,
    merchant_name,
    mcc,
    status,
    reference,
    _batch_id
from {{ source('silver', 'transactions') }}
