select
    scenario_id,
    scenario_id || '|' || reagent_lot as grain_key,
    reagent_lot,
    count(*) as runs,
    sum(is_invalid) as invalids,
    sum(is_invalid) * 1.0 / count(*) as invalid_rate
from {{ ref('stg_runs') }}
group by scenario_id, reagent_lot
