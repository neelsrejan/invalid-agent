select
    scenario_id,
    run_id,
    cast(run_date as date) as run_date,
    cast(week_start as date) as week_start,
    case
        when nullif(trim(manufacturer), '') is not null then trim(manufacturer)
        else trim(customer)
    end as manufacturer,
    case
        when nullif(trim(manufacturer), '') is not null then 'manufacturer'
        else 'customer'
    end as party_kind,
    coalesce(nullif(trim(invalid_code), ''), 'NONE') as invalid_code,
    coalesce(nullif(trim(reagent_lot), ''), 'UNREPORTED') as reagent_lot,
    cast(is_invalid as integer) as is_invalid
from {{ ref('runs') }}
