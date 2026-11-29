# Roadmap v1

Dates are the merge times from git, in UTC, for pull requests 20 through 28 on `main`. This is what shipped. It is not a forecast of unbuilt work.

## Now

Shipped. A reader can run the guided page, the eval gate, and the owner-gated Jira buttons described below.

| PR | Merged | What landed |
|---|---|---|
| 20 | 2026-11-29 | Pareto codes, ticket links, and week-1 action items |
| 21 | 2026-11-29 | Jira updates as the week tickets move, behind the owner passcode |
| 22 | 2026-11-29 | Practice rate chart and the investigation Gantt on close-out |
| 23 | 2026-11-29 | CI fails if the 22-case eval drops below the pinned floors |
| 24 | 2026-11-29 | Quality-cost case, with the spike priced as internal failure |
| 25 | 2026-11-29 | dbt and DuckDB marts, read on week 4 when the file is present |
| 26 | 2026-11-29 | Protocol-first offline comparison of two ranking policies |
| 27 | 2026-11-29 | Project controls: critical path with lag, synthetic burn, RAID, MSPDI |
| 28 | 2026-11-29 | Owner-gated plan sync, points, Gherkin, and a labeled burndown |

## Next

Not started. These are the honest gaps, not a promise of a date.

- Conduct the five interviews and the usability test in `docs/discovery/`. Today they are planned only.
- With the owner's Jira token, check whether project INV has a board and whether the Story Points field is on the Task screen. PR 28 did not call the live site.
- Open the MSPDI file from PR 27 in ProjectLibre. The repo only parsed it.

## Later

Already refused in `PRD.md`, and still refused.

- Clinical decision support, real complaints, and a second integration beyond Jira.
- A paid host, a fine-tune, or a vector database.
- A model-versus-model accuracy number. Llama was not run for the published comparison.
