select
    batch_id,
    entity_name,
    rule_name,
    severity,
    failed_rows,
    passed_rows,
    case
        when failed_rows + passed_rows = 0 then 1::numeric
        else round(passed_rows::numeric / (failed_rows + passed_rows), 4)
    end as pass_rate,
    checked_at,
    batch_id = (select max(batch_id) from {{ source('meta', 'dq_results') }}) as is_latest_batch
from {{ source('meta', 'dq_results') }}
