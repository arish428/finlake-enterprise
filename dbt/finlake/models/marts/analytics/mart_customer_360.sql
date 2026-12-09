with as_of as (
    select max(posting_date) as business_date
    from {{ ref('fact_transaction') }}
),

balances as (
    select
        account.customer_id,
        count(*)::bigint as account_count,
        sum(account.current_balance * coalesce(fx.eur_rate, 1))::numeric(18, 2) as total_balance_eur
    from {{ ref('dim_account') }} as account
    left join {{ ref('stg_exchange_rates') }} as fx
        on fx.currency_code = account.currency_code
        and fx.rate_date = (select business_date from as_of)
    group by account.customer_id
),

activity as (
    select
        fact.customer_id,
        count(*)::bigint as txn_count_90d,
        sum(
            case
                when fact.amount_eur < 0 then abs(fact.amount_eur)
                else 0
            end
        )::numeric(18, 2) as spend_90d_eur
    from {{ ref('fact_transaction') }} as fact
    cross join as_of
    where fact.posting_date >= as_of.business_date - 90
    group by fact.customer_id
),

loans as (
    select
        customer_id,
        sum(outstanding_balance)::numeric(18, 2) as loan_outstanding_eur
    from {{ ref('fact_loan') }}
    where status <> 'CLOSED'
    group by customer_id
)

select
    customer.customer_sk,
    customer.customer_id,
    customer.customer_number,
    customer.full_name,
    customer.city,
    customer.country_code,
    customer.customer_segment,
    customer.risk_rating,
    customer.kyc_status,
    customer.is_current,
    coalesce(balances.account_count, 0) as account_count,
    coalesce(balances.total_balance_eur, 0) as total_balance_eur,
    coalesce(activity.txn_count_90d, 0) as txn_count_90d,
    coalesce(activity.spend_90d_eur, 0) as spend_90d_eur,
    coalesce(loans.loan_outstanding_eur, 0) as loan_outstanding_eur
from {{ ref('dim_customer') }} as customer
left join balances
    on balances.customer_id = customer.customer_id
left join activity
    on activity.customer_id = customer.customer_id
left join loans
    on loans.customer_id = customer.customer_id
where customer.is_current
