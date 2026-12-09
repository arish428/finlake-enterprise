select
    posting_date as business_date,
    count(*)::bigint as txn_count,
    sum(abs(amount_eur))::numeric(18, 2) as volume_eur,
    sum(case when amount_eur > 0 then amount_eur else 0 end)::numeric(18, 2) as inflow_eur,
    sum(case when amount_eur < 0 then amount_eur else 0 end)::numeric(18, 2) as outflow_eur,
    sum(case when transaction_type = 'FEE' then abs(amount_eur) else 0 end)::numeric(18, 2) as fee_eur,
    count(distinct customer_id)::bigint as active_customers
from {{ ref('fact_transaction') }}
group by posting_date
