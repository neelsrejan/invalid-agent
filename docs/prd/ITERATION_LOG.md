# Iteration log

Pull requests 20 through 28, merged on 2026-11-29 UTC. The reason is why that change exists, not a slogan. Earlier pull requests framed the page. This log starts where the stack audit's shipped slice starts.

| PR | Merge commit | Why |
|---|---|---|
| 20 | `e449c99` at 04:10 | The guided week needed Pareto codes, a ticket the reader can open, and week-1 action items after the company table is done. |
| 21 | `d71422b` at 05:31 | Those tickets had to move in Jira as the week moved, and a public reader had to be unable to press the button. The owner passcode, the markers, and the caps are that gate. |
| 22 | `a3841ea` at 05:52 | Close-out had the numbers and not the charts a reviewer expects: a practice rate chart with rule-1 marks, and a Gantt of the plan. A file of problem reports still does not draw an invalid-rate chart. |
| 23 | `6198d56` at 06:06 | A short eval smoke could stay green while the full 22-case set slipped. CI now runs the gate and fails under the floors pinned that day. |
| 24 | `039e23e` at 06:26 | The spike of lab invalids above the promised count was easy to misread as an external cost. It is internal failure, and the slide states the spike cost next to the cost of stopping the leading group. |
| 25 | `30f180f` at 07:11 | The practice rates needed a warehouse a reviewer can rebuild. dbt builds DuckDB marts in CI. The page reads the latest week when the file is there and keeps the in-app rates when it is not. |
| 26 | `6533ec2` at 07:48 | Two ranking policies needed a paired comparison that does not pretend to be a model bake-off or a pre-registered trial. The report is offline, and the holdout is too small to reject the null on its own. |
| 27 | `55f24b6` at 08:31 | The Gantt dates and a critical path that dropped the waiting time disagreed. The path now keeps the lag, the burn uses synthetic rates, and the MSPDI was parsed rather than opened in ProjectLibre. |
| 28 | `3d6998b` at 09:11 | The plan tasks needed points, acceptance lines, and a burndown that says whether the numbers came from the plan or from Jira. Writes stay on the owner button. A live sprint was not verified. |

The discovery sessions are not in this table. They have not been run.
