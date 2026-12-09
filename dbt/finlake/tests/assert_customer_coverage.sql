with stats as (
    select
        count(*) as total_rows,
        count(*) filter (where customer_sk is null) as missing_customer
    from {{ ref('fact_transaction') }}
)

select *
from stats
where total_rows > 0
  and missing_customer::numeric / total_rows > 0.02
