-- Feature table a risk or churn model can train on without touching the lake.
select
    customer_id,
    customer_segment,
    risk_rating,
    country_code,
    account_count,
    total_balance_eur,
    txn_count_90d,
    spend_90d_eur,
    loan_outstanding_eur,
    case when risk_rating = 'HIGH' then 1 else 0 end as high_risk_flag
from {{ ref('mart_customer_360') }}
