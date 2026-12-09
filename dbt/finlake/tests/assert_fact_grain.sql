select transaction_id
from {{ ref('fact_transaction') }}
group by transaction_id
having count(*) > 1
