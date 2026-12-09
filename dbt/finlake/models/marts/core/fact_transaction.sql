{{ config(
    materialized='incremental',
    unique_key='transaction_id',
    incremental_strategy='delete+insert',
    on_schema_change='append_new_columns',
    post_hook=[
        "create index if not exists ix_fact_transaction_posting_date on {{ this }} (posting_date)",
        "create index if not exists ix_fact_transaction_account on {{ this }} (account_sk)",
        "create index if not exists ix_fact_transaction_customer on {{ this }} (customer_id)"
    ]
) }}

with transactions as (
    select *
    from {{ ref('int_transactions_eur') }}
    {% if is_incremental() %}
    where posted_at >= (
        select coalesce(max(posted_at), timestamp '1970-01-01') - interval '2 days'
        from {{ this }}
    )
    {% endif %}
)

select
    transactions.transaction_id,
    account.account_sk,
    customer.customer_sk,
    account.customer_id,
    account.account_id,
    account.branch_id,
    account.product_id,
    calendar.date_sk,
    transactions.posted_at,
    transactions.posting_date,
    transactions.amount,
    transactions.amount_eur,
    transactions.currency_code,
    transactions.transaction_type,
    transactions.channel,
    transactions.status,
    transactions.mcc,
    transactions.merchant_name,
    transactions.reference
from transactions
inner join {{ ref('dim_account') }} as account
    on account.account_id = transactions.account_id
inner join {{ ref('dim_date') }} as calendar
    on calendar.date_day = transactions.posting_date
left join {{ ref('dim_customer') }} as customer
    on customer.customer_id = account.customer_id
    and transactions.posted_at >= customer.effective_from
    and transactions.posted_at < customer.effective_to
