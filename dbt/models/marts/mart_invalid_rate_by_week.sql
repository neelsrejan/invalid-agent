select
    scenario_id,
    scenario_id || '|' || cast(week_start as varchar) as grain_key,
    week_start,
    count(*) as runs,
    sum(is_invalid) as invalids,
    sum(is_invalid) * 1.0 / count(*) as invalid_rate,
    count(distinct run_date) as days
from {{ ref('stg_runs') }}
group by scenario_id, week_start
