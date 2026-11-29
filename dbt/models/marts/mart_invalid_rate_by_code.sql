select
    scenario_id,
    scenario_id || '|' || invalid_code as grain_key,
    invalid_code,
    count(*) as runs,
    sum(is_invalid) as invalids,
    sum(is_invalid) * 1.0 / count(*) as invalid_rate
from {{ ref('stg_runs') }}
group by scenario_id, invalid_code
