select
    rate_date::date as rate_date,
    currency_code,
    eur_rate::numeric(18, 8) as eur_rate
from {{ source('silver', 'exchange_rates') }}
