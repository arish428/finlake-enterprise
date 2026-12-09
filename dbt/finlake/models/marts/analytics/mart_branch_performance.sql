with as_of as (
    select max(posting_date) as business_date
    from {{ ref('fact_transaction') }}
),

balances as (
    select
        account.branch_id,
        count(*)::bigint as account_count,
        sum(account.current_balance * coalesce(fx.eur_rate, 1))::numeric(18, 2) as total_balance_eur
    from {{ ref('dim_account') }} as account
    left join {{ ref('stg_exchange_rates') }} as fx
        on fx.currency_code = account.currency_code
        and fx.rate_date = (select business_date from as_of)
    group by account.branch_id
),

activity as (
    select
        fact.branch_id,
        sum(abs(fact.amount_eur))::numeric(18, 2) as txn_volume_30d_eur
    from {{ ref('fact_transaction') }} as fact
    cross join as_of
    where fact.posting_date >= as_of.business_date - 30
    group by fact.branch_id
),

loans as (
    select
        branch_id,
        sum(outstanding_balance)::numeric(18, 2) as loan_outstanding_eur
    from {{ ref('fact_loan') }}
    where status <> 'CLOSED'
    group by branch_id
)

select
    branch.branch_id,
    branch.branch_code,
    branch.branch_name,
    branch.city,
    branch.region,
    branch.country_code,
    coalesce(balances.account_count, 0) as account_count,
    coalesce(balances.total_balance_eur, 0) as total_balance_eur,
    coalesce(activity.txn_volume_30d_eur, 0) as txn_volume_30d_eur,
    coalesce(loans.loan_outstanding_eur, 0) as loan_outstanding_eur
from {{ ref('dim_branch') }} as branch
left join balances
    on balances.branch_id = branch.branch_id
left join activity
    on activity.branch_id = branch.branch_id
left join loans
    on loans.branch_id = branch.branch_id
