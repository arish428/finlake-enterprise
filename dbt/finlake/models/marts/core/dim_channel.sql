select
    channel,
    channel_name,
    channel_group
from {{ ref('channels') }}
