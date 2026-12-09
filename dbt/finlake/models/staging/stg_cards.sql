select
    card_id::bigint as card_id,
    account_id::bigint as account_id,
    card_number_masked,
    card_type,
    status,
    issued_date::date as issued_date,
    expiry_date::date as expiry_date
from {{ source('silver', 'cards') }}
