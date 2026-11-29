# ADR 0007: dbt and DuckDB for the practice marts

## Status

Accepted.

## Context

The page already computes rates in Python. A reviewer asked for a warehouse they can rebuild from the same generator, with tests on the grain, without standing up a server. The public MAUDE path is Neon and must stay a read of that table.

## Decision

`python -m invalid_agent.warehouse.export` writes `dbt/seeds/runs.csv` from the `bad_lot` generator. `dbt build` in `dbt/` builds a local DuckDB file. CI runs that build on Python 3.12. On week 4, `read_latest_week` in `src/invalid_agent/warehouse/read.py` reads `out/warehouse.duckdb` when the file exists. A missing file, which is the Community Cloud case, leaves the in-app rates in place. Weeks 1 to 3 do not show the mart. Practice rows have no device manufacturer, so the manufacturer mart groups the customer. Code rates use each code's invalids over all runs. The Neon read path is unchanged.

## Consequences

- The mart is a practice file. It is not the MAUDE table and not a clinical rate.
- The DuckDB file is generated and gitignored. The seed is generated too. CI rebuilds both.
- A blank lot fails the relationship test on purpose. Staging maps a blank to `UNREPORTED`, which is not a seed lot.

## Alternatives

- Compute only in the page. That was the previous behavior, and it is still the fallback. The mart exists so the same rates can be tested outside Streamlit.
- A hosted warehouse. Rejected for this file. It would be a second database next to Neon, and the practice rows do not need one.
