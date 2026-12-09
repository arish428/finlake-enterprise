select
    transaction_type,
    direction,
    type_description
from {{ ref('transaction_types') }}
