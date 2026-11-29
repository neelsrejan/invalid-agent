with rates as (
    select invalid_rate, invalids, runs from {{ ref('mart_invalid_rate_by_week') }}
    union all
    select invalid_rate, invalids, runs from {{ ref('mart_invalid_rate_by_lot') }}
    union all
    select invalid_rate, invalids, runs from {{ ref('mart_invalid_rate_by_code') }}
    union all
    select invalid_rate, invalids, runs from {{ ref('mart_invalid_rate_by_manufacturer') }}
)
select *
from rates
where invalid_rate < 0
    or invalid_rate > 1
    or invalids > runs
    or runs <= 0
    or invalids < 0
