select
    to_char(fact.posting_date, 'YYYY-MM') as year_month,
    fact.channel,
    channel.channel_name,
    channel.channel_group,
    count(*)::bigint as txn_count,
    sum(abs(fact.amount_eur))::numeric(18, 2) as volume_eur
from {{ ref('fact_transaction') }} as fact
left join {{ ref('dim_channel') }} as channel
    on channel.channel = fact.channel
group by 1, 2, 3, 4
