# Protocol-first offline paired comparison

This file is the protocol for a paired comparison of two ranking policies. It names the policies, the metrics, the holdout, the decision rule, and the power limit. The report is a later file.

The arms are the evidence ranker and the keyword baseline. Both are code. Neither calls a paid model, and neither is a prompt. This is a protocol-first offline comparison, not a pre-registered experiment whose outcome was unknown.

## What was already known

The evidence ranker's top-1 floor is pinned at 22/22 by the CI eval gate (`evals/run_eval.py:111` `GATE_N = 22`, `:112` `FLOOR_TOP1 = 22`). That floor has been enforced since commit `6198d56` (2026-11-28 22:06 -0800). The keyword ranker's week-0 cell, 3/22, was already published in `evals/reports/2026-10-20.md`. Eighteen of the 22 files are the seen set the evidence gates were tuned against. Only the four holdout files are out of sample for those gates. The protocol commit `12b8f15` is 07:15:46 UTC. The readout commit `0162ec8` is 07:21:14 UTC, about six minutes later, in the same pull request. The week-4 keyword count and the McNemar result were not in the earlier report. The evidence 22/22 was already a CI gate.

## Policies

Evidence. `rank_hypotheses` in `src/invalid_agent/metrics/hypotheses.py`. It reads the table in hand and never reads the notes. The call is the cause at index 0, which may be `no_single_cause`.

Keyword baseline. `keyword_cause` in `evals/run_eval.py`. It reads notes whose `week` is at or before the story week, and it never reads the table. The first matching word in the fixed list wins. If none match, the call is `no_single_cause`.

## What each week sees

Story weeks are 1, 2, 3, and 4, the same cuts as `slice_through_story_week`. Week 4 is the whole file. Evidence sees the rows through that week. Keyword sees injections with `week` less than or equal to that story week, including week 0.

The primary call is week 4. That is not the week-0 keyword cell in `evals/reports/2026-10-20.md`. That older cell used the opening note only.

## Hypothesis

On these seeded files, the evidence call at week 4 matches the YAML label more often than the keyword call at week 4. The label is `eval.expect_cause`. The rankers do not read that field.

This is agreement with labels written when the files were built. It is not a clinical accuracy claim, and it is not a sample from a lab population.

## Primary metric

Top-1 hit rate at week 4. A hit is an exact match to `eval.expect_cause`. The comparison is paired. Each file contributes one evidence hit and one keyword hit.

The test is McNemar's exact test. Count the discordant files. `b` is evidence hit and keyword miss. `c` is evidence miss and keyword hit. With `b + c` greater than 0, the p-value is the two-sided exact binomial test of `b` successes in `b + c` trials at probability 0.5 (`scipy.stats.binomtest`). Alpha is 0.05. There is no continuity correction. When `b + c` is 0, the test has nothing to say.

## Secondary metric

Time to a correct call, in story weeks. For each policy and file, it is the first week in 1, 2, 3, 4 whose top-1 matches the label. A file that never matches is not reached. The report gives the count at each week, the count that stayed correct through week 4, and the count not reached. Among files that reached a correct call, the median is the middle week when the count is odd, and the two central weeks when the count is even and those weeks differ. No significance test is applied to this metric.

A first-match week can be earlier than the week-4 call. The stayed-correct column is the week-4 hit count.

## Holdout

Four files were marked `eval.holdout: true` when the evidence gates were chosen. They stay the holdout.

- `bad_lot_noisy`
- `drift_late`
- `flat_border`
- `temp_mild`

The other 18 files are the seen set. The decision uses all 22. The holdout is reported and is not a second chance to pick a winner. The gates were not refit for this protocol. The 4-file split cannot reject the null on its own.

## Decision rule

Apply this rule to the 22 week-4 pairs and do nothing else with it.

- If the p-value is below 0.05 and evidence has more hits, the report says the evidence policy wins this comparison on this synthetic set.
- If the p-value is below 0.05 and keyword has more hits, the report says the keyword policy wins this comparison on this synthetic set.
- Otherwise the report says the test does not separate the two policies.

The result does not change the ranker the page ships. The page keeps `rank_hypotheses`.

## Power

n is 22 paired files. The exact test looks only at discordant files, and only a one-sided sweep of those files can reject at 0.05.

`binomtest(6, 6, 0.5)` is 0.03125, which is below 0.05. `binomtest(5, 5, 0.5)` is 0.0625, which is not. Six discordant files, all favoring one policy, are the smallest result this test can call. Five or fewer cannot, even when every one of them favors the same policy. A split such as 5 and 1 cannot either (`binomtest(5, 6, 0.5)` is 0.21875).

Six files out of 22 is a 27 percentage-point gap when the other policy never wins a file the first one loses. A gap of about 10 points is two files. This test cannot detect it. The holdout has 4 files. Even 4 against 0 has p-value 0.125, so the holdout cannot reject the null on its own.

The generator is seeded. A second run of the same code and the same YAML returns the same calls. There is no sampling spread. The count moves only when the code or a file changes. The test suite renders the report and fails if it differs from the committed file. That check runs once per Python version.

The number is agreement with designed labels. It is not a clinical effect, and it is not a model comparison.

## Ramp plan (not run)

This comparison is an offline readout on 22 seeded files. It is not a production ramp. If a later session ships an alternate policy on the page, the planned ramp is:

1. Shadow. Score the alternate policy on every case and do not change the page's ranker.
2. 10 percent of new practice cases, then 50 percent, then 100 percent, only if the guardrails hold.
3. Guardrails. Holdout top-1 must stay at 4/4 for the shipped policy. Numeric fidelity and escalation must stay at 22/22 on the eval gate.
4. Rollback trigger. Any drop in holdout top-1, or any eval-gate floor miss, returns the page to `rank_hypotheses` only.

This ramp has not been run.

## Agent-version arms (deferred)

Prompt version 1 versus prompt version 2, or a local 7B model versus a 1.5B model, needs Ollama or another local model. Those arms cannot run in this CI, so they are deferred. This readout compares the evidence ranker to the keyword baseline. Both are deterministic code. It is not an agent-version result and it is not a model comparison.
