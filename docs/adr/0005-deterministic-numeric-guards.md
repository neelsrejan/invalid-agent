# ADR 0005: Python owns the numbers

## Status

Accepted.

## Context

A narrator will invent a rate, an interval, or a count if it is allowed to. The résumé and the page both quote numbers a reviewer can recompute. The eval gate fails a case whose memo disagrees with the facts.

## Decision

Rates, intervals, and hypothesis scores are computed in Python. `check_narrative` in `src/invalid_agent/guards/numeric_fidelity.py` rejects a draft that states a number not already in the facts, and the caller substitutes the template. `narrate` in `src/invalid_agent/llm.py` records that rejection. The week-1 and later judges in `src/invalid_agent/ui/week1.py` and `src/invalid_agent/ui/weeks.py` replace a model sentence whose numbers do not match the Python facts. CI runs `--backend deterministic`, which does not call a model.

## Consequences

- A green eval means the template and the facts agree. It does not mean a model was accurate. The 2026-10-20 report states fidelity 22/22 on the deterministic backend.
- A hosted draft can still be shown when the guard accepts it. A rejected draft never reaches the memo.
- The guard does not check clinical truth. It checks that the prose did not add a number.

## Alternatives

- Trust the model and show its numbers. Rejected. One invented rate would make the rest of the page unusable as evidence.
- Hide every model draft and always show the template. Not chosen for the hosted narrator. The guard is the gate, and the template is the fallback.
