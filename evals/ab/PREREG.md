# Pre-registration: two deterministic ranking policies

This file is the protocol. It names the comparison, the metrics, the holdout, the decision rule, and the power limit. It does not contain this run's hit counts. The report is a later file.

Both policies are code. Neither calls a paid model, and neither is a prompt. A model-versus-model claim is out of scope.

## Policies

Evidence. `rank_hypotheses` in `src/invalid_agent/metrics/hypotheses.py`. It reads the table in hand and never reads the notes. The call is the cause at index 0, which may be `no_single_cause`.

Keyword. `keyword_cause` in `evals/run_eval.py`. It reads notes whose `week` is at or before the story week, and it never reads the table. The first matching word in the fixed list wins. If none match, the call is `no_single_cause`.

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

Time to a correct call, in story weeks. For each policy and file, it is the first week in 1, 2, 3, 4 whose top-1 matches the label. A file that never matches is not reached. The report gives the count at each week and the count not reached. Among files that reached a correct call, the median is the middle week when the count is odd, and the two central weeks when the count is even and those weeks differ. No significance test is applied to this metric.

## Holdout

Four files were marked `eval.holdout: true` when the evidence gates were chosen. They stay the holdout.

- `bad_lot_noisy`
- `drift_late`
- `flat_border`
- `temp_mild`

The other 18 files are the seen set. The decision uses all 22. The holdout is reported and is not a second chance to pick a winner. The gates were not refit for this protocol.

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

The generator is seeded. A second run of the same code and the same YAML returns the same calls. There is no sampling spread. The count moves only when the code or a file changes. That is why CI checks the report against a fresh run.

The number is agreement with designed labels. It is not a clinical effect, and it is not a model comparison.
