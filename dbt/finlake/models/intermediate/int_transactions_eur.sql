select
    txn.transaction_id,
    txn.account_id,
    txn.posted_at,
    txn.posting_date,
    txn.amount,
    txn.currency_code,
    txn.transaction_type,
    txn.channel,
    txn.merchant_name,
    txn.mcc,
    txn.status,
    txn.reference,
    fx.eur_rate,
    round(txn.amount * fx.eur_rate, 2) as amount_eur
from {{ ref('stg_transactions') }} as txn
inner join {{ ref('stg_exchange_rates') }} as fx
    on fx.currency_code = txn.currency_code
    and fx.rate_date = txn.posting_date
