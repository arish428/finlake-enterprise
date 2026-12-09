select
    card_id,
    account_id,
    card_number_masked,
    card_type,
    status,
    issued_date,
    expiry_date
from {{ ref('stg_cards') }}
