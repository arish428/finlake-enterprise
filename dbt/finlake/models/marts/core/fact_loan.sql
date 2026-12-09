select
    loan.loan_id,
    md5(loan.loan_id::text) as loan_sk,
    account.account_sk,
    loan.account_id,
    loan.customer_id,
    account.branch_id,
    loan.principal,
    loan.interest_rate,
    loan.term_months,
    loan.status,
    loan.start_date,
    loan.maturity_date,
    loan.outstanding_balance
from {{ ref('stg_loans') }} as loan
inner join {{ ref('dim_account') }} as account
    on account.account_id = loan.account_id
