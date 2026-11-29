with totals as (
    select scenario_id, count(*) as runs
    from {{ ref('stg_runs') }}
    group by scenario_id
)
select
    s.scenario_id,
    s.scenario_id || '|' || s.invalid_code as grain_key,
    s.invalid_code,
    t.runs,
    count(*) as invalids,
    count(*) * 1.0 / t.runs as invalid_rate,
    count(*) * 1.0 / sum(count(*)) over (partition by s.scenario_id) as share_of_invalids
from {{ ref('stg_runs') }} s
inner join totals t using (scenario_id)
where s.is_invalid = 1
group by s.scenario_id, s.invalid_code, t.runs
