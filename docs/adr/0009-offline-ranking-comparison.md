# ADR 0009: Compare two rankers offline

## Status

Accepted. The ramp in the protocol has not been run.

## Context

The page ships `rank_hypotheses`. A keyword baseline exists in the eval harness. Those are two policies on the same seeded files, not two models. The evidence top-1 floor was already a CI gate at 22/22 before this comparison was written. Eighteen of the 22 files are the seen set. Four files are the holdout.

## Decision

`evals/ab/PROTOCOL.md` is the protocol. `evals/ab/run_ab.py` scores both policies, writes `evals/reports/ab_2026-11-29.md`, and `--check` fails if the committed report differs. `tests/test_ab.py` runs that check once per Python version. The primary call is week 4. On that report, evidence is 22/22 and keyword is 9/22. The exact McNemar p-value on 13 discordant pairs, all evidence-only, is 0.000244141. The holdout is 4/4 against 1/4. The protocol states that 4 against 0 has p-value 0.125, so the holdout cannot reject the null on its own. The decision uses all 22 and does not change the ranker the page ships. The comparison is protocol-first and not pre-registered. It is not a model comparison. Llama was not contacted.

## Consequences

- The report can be quoted only with those limits. It is agreement with designed labels on synthetic files.
- A later change to either ranker fails CI until the report is regenerated on purpose.
- The column is "Correct at week 4". An earlier week that matched and a later week that missed is not counted as a win.

## Alternatives

- A model bake-off. Deferred in the protocol. It needs a local model this CI does not run, and the published report would then be a different claim.
- Call the holdout a confirmed win. Rejected. Four files cannot reject the null, and the protocol says so.
