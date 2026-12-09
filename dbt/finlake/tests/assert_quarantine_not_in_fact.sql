-- Critical failures carry a business key. A zero-amount or unknown-currency
-- transaction must not survive into the fact.
select fact.transaction_id
from {{ ref('fact_transaction') }} as fact
inner join {{ source('silver', 'quarantine') }} as quarantine
    on quarantine.entity_name = 'transactions'
    and quarantine.business_key = fact.transaction_id::text
