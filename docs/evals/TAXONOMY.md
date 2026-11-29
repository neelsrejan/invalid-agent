# Eval failure modes

The CI gate scores 22 seeded synthetic scenarios. A miss is agreement with the designed label failing, not a clinical error. Names below are the ones `evals/run_eval.py` uses when it prints a miss.

| Mode | What it means | Where the gate sees it |
|---|---|---|
| Wrong cause | Evidence top-1 is not `eval.expect_cause`. | Top-1 floor. The miss line says `wrong cause`. |
| Overconfidence on a red herring | A `herring_*` file, and the evidence call copies the week-0 note (the keyword ranker) instead of the true cause. | Top-1 floor. The miss line says `overconfidence on a red herring`. |
| Invented number | Narrative text contains a number that is not in the computed facts. | Numeric-fidelity floor. The guard is `check_narrative`. Its `unknown` list is the invented number. |
| Numeric mismatch | A rate or count in the narrative does not match the Python fact it claims to restate. | Same fidelity floor. The guard rejects the draft and the template replaces it. A failed check still counts as a miss. |
| Bad citation | A 5 Whys step cites an id that is not in the evidence catalog, or cites nothing. | Citation floor. `citations_ok` is false. The gap line starts with `citations`. |
| Format or guardrail | The memo's escalate flag does not match the spec comparison, or the run does not return the fidelity record. | Escalation floor. `escalate_ok` is false. The gap line starts with `escalation`. |

Top-3 is `expect_cause` inside the first three evidence ranks. The floor is 22 of 22, same as top-1, citations, and escalation, because that is what the 2026-11-29 deterministic run scored.

The keyword ranker is not a gate. It is the comparison that shows the note alone is a weak policy. Its misses stay in the report on purpose.
