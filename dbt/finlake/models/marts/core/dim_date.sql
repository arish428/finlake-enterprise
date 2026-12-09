with spine as (
    select generate_series(
        date '2022-01-01',
        date '2028-12-31',
        interval '1 day'
    )::date as date_day
)

select
    to_char(date_day, 'YYYYMMDD')::int as date_sk,
    date_day,
    extract(year from date_day)::int as year_number,
    extract(quarter from date_day)::int as quarter_number,
    extract(month from date_day)::int as month_number,
    to_char(date_day, 'YYYY-MM') as year_month,
    extract(day from date_day)::int as day_of_month,
    extract(dow from date_day)::int as day_of_week,
    trim(to_char(date_day, 'Day')) as day_name,
    trim(to_char(date_day, 'Month')) as month_name,
    extract(dow from date_day) in (0, 6) as is_weekend
from spine
