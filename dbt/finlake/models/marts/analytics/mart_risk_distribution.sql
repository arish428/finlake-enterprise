select
    risk_rating,
    customer_segment,
    count(*)::bigint as customers,
    sum(total_balance_eur)::numeric(18, 2) as total_balance_eur
from {{ ref('mart_customer_360') }}
group by risk_rating, customer_segment
