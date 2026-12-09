select
    loan_id::bigint as loan_id,
    account_id::bigint as account_id,
    customer_id::bigint as customer_id,
    principal::numeric(18, 2) as principal,
    interest_rate::numeric(8, 4) as interest_rate,
    term_months::int as term_months,
    status,
    start_date::date as start_date,
    maturity_date::date as maturity_date,
    outstanding_balance::numeric(18, 2) as outstanding_balance
from {{ source('silver', 'loans') }}
