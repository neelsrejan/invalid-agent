# ADR 0004: One LangGraph for the case

## Status

Accepted.

## Context

A field investigation walks the same stages every week: triage, a plan, a quality record, a status note, then the next week. Week 4 continues into close-out. The dataframe is large and must not sit on the graph state. A second agent crew was already a non-goal in `PRD.md`.

## Decision

`build_graph` in `src/invalid_agent/graph.py` compiles one `StateGraph`. Triage runs once. Plan, RCA, and status repeat until the requested week. `route_after_status` either advances, stops, or enters close-out. The compiled graph is the case runner. Synthetic cases rebuild the frame from the scenario seed outside that state.

## Consequences

- One graph is easy to test and easy to narrate. There is no router that picks a specialist model.
- The page does not invoke this graph for the guided walk. The page calls `build_week_view` in `src/invalid_agent/ui/story.py`. The graph remains the batch runner.
- Adding a node means editing this file and the tests that run a case, not a new service.

## Alternatives

- A script that calls the same functions in order. Rejected because the week loop and the close-out branch are the graph's job, and the repo already depends on LangGraph for that loop.
- A multi-agent crew with separate models per stage. Rejected in the PRD. It would add calls the numeric guard would still have to distrust.
