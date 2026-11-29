select
    scenario_id,
    scenario_id || '|' || manufacturer || '|' || party_kind as grain_key,
    manufacturer,
    party_kind,
    count(*) as runs,
    sum(is_invalid) as invalids,
    sum(is_invalid) * 1.0 / count(*) as invalid_rate
from {{ ref('stg_runs') }}
group by scenario_id, manufacturer, party_kind
