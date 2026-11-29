-- Each code rate is invalids with that code over all runs, so the rates
-- for a scenario must sum to the file's overall invalid rate.
with code as (
    select scenario_id, sum(invalid_rate) as code_rate
    from {{ ref('mart_invalid_rate_by_code') }}
    group by scenario_id
),
overall as (
    select scenario_id, sum(invalids) * 1.0 / sum(runs) as overall_rate
    from {{ ref('mart_invalid_rate_by_week') }}
    group by scenario_id
)
select code.scenario_id, code.code_rate, overall.overall_rate
from code
inner join overall using (scenario_id)
where abs(code.code_rate - overall.overall_rate) > 1e-9
