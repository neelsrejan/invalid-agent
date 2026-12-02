# invalid-agent

Field-quality investigation for a program manager's portfolio. Invalid Triage Bot audits the invalid share of field problem reports for the JJE product code in four guided weeks: company table, causes, simulated company responses, and close-out. Numbers come from Python, not from a model.

The public demo reads a hosted Postgres table of openFDA device-event (MAUDE) reports for two IVD product codes. Synthetic scenarios remain the CI fallback. They are not the public demo.

**Not for clinical use. Not a medical device.** MAUDE is unvalidated public data. The 2% cap is the stated run-level promise and is **not estimable** from MAUDE.

The language model does not calculate. Rates, Wilson intervals, control limits, hypothesis scores, costs, and the projection are Python. For questions over the table, the model may only choose a vetted read-only SQL template. Python executes it and computes. The model narrates. A numeric-fidelity check rejects a draft that introduces a number the facts do not contain, and the template replaces that draft.

## Denominator

openFDA device events are reports of problems. There is no count of successful runs. Each stored row is one report.

- **Numerator:** the report's `product_problems` include at least one label in `INVALID_LABELS` (`src/invalid_agent/data/mapping.py`).
- **Denominator:** every extracted report in the same product-code window, including reports that are only wrong-result labels.
- **Figure:** invalid-type share of reported events. Outputs say this in words. `exceeds_spec` stays false on these cases, because a share above 2% is not a broken clinical invalid rate.
- **Escalate** when a stratum clears the existing evidence bar (minimum n, lift, excess invalids, chi-square), not when the share exceeds 2%.

Wrong-result labels stay in the denominator and out of the numerator. That includes false positive, false negative, high test results, low test results, incorrect measurement, non-reproducible results, and "Output Problem" (FDA uses that term for any output deviation).

## Product codes and invalid types

Counted from public openFDA `count=` queries on 2026-11-18. Those calls chose the windows. They are not the row extract.

| Case | Code | Window | What the counts showed |
|---|---|---|---|
| `openfda_jje` | JJE | 2024-01-01 to 2024-12-31 | 4,221 reports. Clinical chemistry analyzers. Dominant labels were high and low test results, which are not invalids. |

Invalid types, in priority order when one report has several:

| Code | Meaning | Example labels |
|---|---|---|
| INV-NOR | No usable result | Unable to Obtain Readings, Failure to Obtain Sample, Failure to Run, No Device Output |
| INV-SW | Software abort | Computer Software Problem, Program or Algorithm Execution Problem, Program or Algorithm Execution Failure |
| INV-CAL | Calibration | Calibration Problem, Failure to Calibrate |
| INV-MECH | Mechanical | Mechanical Problem |
| INV-USR | Use | Improper or Incorrect Procedure or Method, Human-Device Interface Problem |

A gitignored `.env.local` overrides `.env` for CLI and Streamlit commands. `neon deploy` writes that file. The process environment still wins. Pytest does not read either file.

Manufacturer names come straight from the public openFDA records. They are uppercased, parenthetical cities are dropped, and legal suffixes (`INC`, `LLC`, `CO`) are removed so punctuation does not split one firm. The public page shows those names. Set `MANUFACTURER_DISPLAY=anonymized` to print Manufacturer A/B/C instead. Blank lot, brand, and operator values are `UNREPORTED` and the ranker ignores that level.

## Call budget

Page size is 1,000, the openFDA maximum. The JJE window is about 5 pages. `MAX_API_CALLS` is 40. The run stops at the cap instead of paging into the thousands. Pages use `skip`, and a `Link` header with `search_after` is followed when openFDA sends one. Skip above 25,000 aborts with a message to narrow the window.

Each call is printed as `openFDA call N/40` without the key. The cache is `data/cache/openfda/` (gitignored). A complete cache makes the next run, the tests, and the dashboard use zero API calls. `--refresh` is the only flag that calls again. Narratives, patient blocks, and street addresses are dropped before the cache is written.

## Architecture

```mermaid
flowchart LR
  api[openFDA device event] --> cache[On-disk cache]
  cache --> pg[Neon Postgres]
  pg --> frame[Report frame]
  yaml[Synthetic YAML] --> gen[Seeded generator]
  gen --> frame
  frame --> metrics[Rates, SPC, Pareto]
  metrics --> rank[Evidence ranker]
  rank --> graph[LangGraph]
  graph --> notes[Memos, CAPA, deck]
  notes --> guard[Numeric-fidelity check]
  ask[Question] --> sql[Vetted SQL template]
  sql --> pg
  pg --> metrics
```

The graph is triage once, then plan, RCA, and status, repeating until the requested week. Week 4 adds close-out. The dataframe is not stored on the graph state. Synthetic nodes rebuild it from the scenario seed. MAUDE nodes read the hosted table. CI does not need a network, a key, or a database.

## Jira

Jira Cloud is the system of record for the manufacturer-complaint tickets. The guided page is the front end. The client is `TicketBoard` in `src/invalid_agent/integrations/jira.py`: create, search, comment, transition, and link over REST v3. The investigation graph still uses the read-only client and does not file these tickets.

- **Auth.** Basic auth from `JIRA_BASE_URL` (alias `JIRA_SITE` or `JIRA_URL`), `JIRA_EMAIL`, and `JIRA_API_TOKEN` (alias `JIRA_TOKEN`). `JIRA_PROJECT_KEY` defaults to `INV`. Create the token at https://id.atlassian.com/manage-profile/security/api-tokens. Put it in the environment, or in Streamlit Community Cloud under the app's Settings, Secrets. `.streamlit/secrets.toml` is gitignored. The example file has empty placeholders.
- **When it writes.** The three Jira secrets turn writes on for every session. The page does not ask for `JIRA_OWNER_PASSCODE` and does not mark a browser as the owner. Every page write is a visitor write. The passcode remains for the seed CLI and Sunday cleanup. The investigation graph still uses `ReadOnlyJira`, and `python -m invalid_agent.integrations.jira seed` remains the owner-run public-case seed. Week 1 files the Action Items. Week 2 comments the draft, moves the company issue to In Progress, and creates the linked cause tickets. Week 3 comments the finding. Week 4 comments the close-out, moves those tickets to Done, marks the remaining plan tasks Done, and posts a final recommendation on the epic. The epic stays open. Sync the plan files that week's plan tasks. Nothing is posted on page load. A visitor issue is labeled `inv-visitor`. Those issues older than 7 days are deleted weekly. Owner issues are not.
- **Plan sync.** Story points are the task's duration in days. The field id is whatever `GET /rest/api/3/field` names `Story Points` or `Story point estimate`. A fixed custom field id is not assumed. If that field is missing, or the site rejects the update, the count is the issue property `inv-points` and the label `points-N`. A Jira label cannot contain a colon, so the label is not `points:N`. A later sync removes a `points-N` label that is no longer the current count. Each plan task gets a Given/When/Then comment: the predecessors are Done, the owner completes the task, and the successors are unblocked. The marker is `[inv-sync:plan-<id>:gherkin]`. Tasks the plan marks Done move to Done, and the task in progress moves to In Progress. A repeat click does not transition again. The same click posts that week's review and retro on the epic, each with one action, marked `review-w<n>` and `retro-w<n>`. The page does not offer those notes as a download. New plan issues and a new sprint count toward the session cap of 25.
- **Sprints and the burndown.** Sync the plan calls `GET /rest/agile/1.0/board?projectKeyOrId=INV`, then lists active and future sprints only. A closed sprint named `INV investigation` is not reused. When a board comes back, it finds or creates that sprint and assigns the plan issues. When the call fails or the site has no board, nothing is created and the burndown stays on the plan. The week-4 close-out downloads a CSV and a PNG with remaining points, the scope line, the ideal line, and points finished that week. Each point is labeled `plan` or `jira`. The chart title is `plan`, or `plan; week N from Jira` when that week was read back. Status is not read on a rerun. The owner clicks Refresh from Jira, or a sync just finished, and a second read inside 60 seconds is skipped. Switching cases clears the plan status. This change did not call a live site. Whether the INV project has a board or a sprint still needs the owner's token. The page sends issue type name `Task`. The live INV project is a classic project. The setup step below still describes a new team-managed site, because that is how a free site is usually created.
- **Idempotency.** Each issue is found by the label `inv-ticket-<id>-<case>` before a create. Each comment carries `[inv-sync:<ticket>:<step>]`. A repeat click sees the marker and skips the comment and the transition. Transition ids are read from `GET /rest/api/3/issue/{key}/transitions`, not hard-coded. The epic `Manufacturer complaint tickets (independent review)` is searched by summary and created once.
- **Rate guard.** At most 25 creates per session, and at most 150 `manufacturer-complaint` creates in the last UTC day (JQL count). Reuse does not count. A visitor session also stops after 120 write requests (`POST`, `PUT`, `DELETE`; search does not count). The sandbox stops creates and syncs after 480 write requests in a UTC day, leaving 120 reserved, and the daily total is 600. Every visitor move to Done, including the hop it needs, and the weekly cleanup, do not draw on that daily budget. The session cap of 120 still applies to a Done move. The owner bypasses the write caps. The count for the day is `out/jira_write_ledger.json`, which is gitignored. An API error is shown as a short failure and does not include the token.
- **Weekly cleanup.** `python -m invalid_agent.integrations.jira cleanup` searches `project = INV AND labels = "inv-visitor" AND labels not in ("inv-cleaned") AND created <= -7d`, checks the label again, and deletes those issues. It never deletes INV-1 through INV-39. A run that would delete more than 200 issues aborts. If delete is forbidden, it moves the issue to Done and adds `inv-cleaned`. Issues without `inv-visitor` are not selected. The Sunday Action is the only cleanup. The page does not delete on load. The command exits 0 with a skip message when the three secrets are missing. `.github/workflows/jira-cleanup.yml` runs it on Sundays and on `workflow_dispatch`. The GitHub secrets are `JIRA_SITE`, `JIRA_EMAIL`, `JIRA_API_TOKEN`, and optional `JIRA_PROJECT_KEY`. This change did not call the live site.

## Jira setup

Create the API token at https://id.atlassian.com/manage-profile/security/api-tokens. Paste these four values into Streamlit Community Cloud → the app → Settings → Secrets. The placeholders below are empty on purpose. `.streamlit/secrets.toml.example` has the same names.

```toml
JIRA_SITE = "https://<site>.atlassian.net"
JIRA_EMAIL = "you@example.com"
JIRA_API_TOKEN = ""
JIRA_OWNER_PASSCODE = ""
```

`JIRA_BASE_URL` is accepted in place of `JIRA_SITE`. `JIRA_PROJECT_KEY` defaults to `INV`. The three secrets turn on sandbox writes. The page ignores `JIRA_OWNER_PASSCODE`. The weekly cleanup Action needs the same names as repository secrets, with no passcode. The investigation client still does not create issues.

## Quickstart for CI

```bash
python -m pip install -e ".[dev]"
python -m pytest
python -m invalid_agent.graph --scenario bad_lot --week 4
```

Week 4 writes `out/exec_deck.pptx` and `out/closeout.md`. With no secrets, `streamlit run streamlit_app.py` is the CI fallback and says so on the banner. The public demo is the hosted app after the owner checklist below.

The guided page is the JJE chemistry-analyzer audit. The whole 2024 file is in hand from week 1. There is no weekly drip and no parts. Week 1 is the company table and the 1% line. Week 2 is the biggest problems first and the smallest cause set that gets each flagged company under 1%. Week 3 is a simulated company note and a cause diagram. Week 4 is the simulated close-out and the projected share. That close-out shows a charter, a task list, a RAID log, a change log, an MS Project XML file, and a burndown CSV on the page, and writes an owners-by-week swimlane next to the plan bars. The burndown draws remaining points, scope, and an ideal line. Each week also downloads a review and a retro for that week. The XML was not opened in ProjectLibre. The burndown was not checked against a live Jira sprint. Next stays off until that week's judge and guard both pass, or the reader presses Show me. A question is answered and does not unlock Next. Python computes every number. One Groq call writes the reply. The design is `docs/WEEK_DESIGN.md`. The call chain is `docs/ui/LOGIC_TRACE.md`.

```bash
python evals/run_eval.py --backend deterministic
```

That command rewrites `evals/reports/<date>.md`. CI also runs `--limit 5 --smoke` as the fast check. The gate is `python evals/run_eval.py --backend deterministic --gate`. It scores all 22 files and fails the pull request when top-1, top-3, numeric fidelity, citations, or escalation drops below the floors pinned on 2026-11-29 (22, 22, 22, 22, and 22). The gate writes `out/eval_gate.md`. The workflow uploads that file as an Actions artifact named with the pull request head SHA, or the commit SHA when the run is not a pull request. The count is agreement with the designed labels. It is not a clinical accuracy claim. Failure names are `docs/evals/TAXONOMY.md`. The label rules are `scenarios/LABELING.md`.

## Models

`LLM_BACKEND` selects the narrator. `LLM_MODEL` is the local Ollama tag. `GROQ_MODEL` is the hosted tag.

| Where | Backend | Model | Notes |
|---|---|---|---|
| Public Streamlit | `groq` | `qwen/qwen3.8-27b` | Free Groq tier, no credit card. A saved `llama-3.1-8b-instant` id is rewritten to this model. |
| Laptop | `ollama` | `llama3.1:8b` | `ollama pull llama3.1:8b`, then `LLM_BACKEND=ollama`. |
| Smaller laptop tag | `ollama` | `llama3.2:1b` | `LLM_MODEL=llama3.2:1b`. |
| CI | `deterministic` | none | Templates only. No socket. |

`gemma3` and `phi4` are the other documented Ollama tags. `LLAMACPP_MODEL_PATH` is an optional local GGUF, not the public path.

## Host

**Neon** (https://neon.tech) is the database. The free plan is Postgres with a connection string and SSL, which is the whole integration. Railway's standing free plan is gone, so it is not a zero-spend host. Supabase's free Postgres also works if the URL is a normal Postgres connection string with `sslmode=require`; the loader does not use any Supabase API.

The loader creates a login role `invalid_demo_ro` with `default_transaction_read_only=on` and `SELECT` on the three tables. The public app must use that URL (`DATABASE_URL_READONLY`). The admin URL is only for the load.

The public narrator is **Groq's free tier** (https://console.groq.com). The local narrator is Ollama. Jira is **Jira Cloud Free** with a team-managed project so the issue types Epic and Task exist by name. The dashboard is **Streamlit Community Cloud**.

## Owner checklist

Do these in order. The agent cannot create the accounts. Nothing below is a paid tier.

1. **openFDA key (blocks the extract).** Create a free key at https://open.fda.gov/apis/authentication/. Export `OPENFDA_API_KEY`. Do not put this key in Streamlit secrets. The public app does not call openFDA.
2. **Neon.** Sign up at https://neon.tech on the free plan (no credit card for the free plan). Create a project. Copy the connection string, including `sslmode=require`, into `DATABASE_URL`.
3. **Read-only password.** Generate a long random value and export `DEMO_READONLY_PASSWORD`. At least 32 characters:

   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```
4. **Load, one command.** From the repo, with those three variables set:

   ```bash
   python -m pip install -e ".[dev]"
   python -m invalid_agent.data.pipeline
   ```

   The first run calls openFDA (about 7 calls, cap 40), writes `data/cache/openfda/`, loads Postgres, creates `invalid_demo_ro`, and prints `DATABASE_URL_READONLY=...`. A second run uses the cache and makes zero API calls. `python -m invalid_agent.data.doctor` prints which variables are still empty and does not call openFDA.
5. **Groq.** Create a free key at https://console.groq.com/keys (free plan, no credit card). That value is `GROQ_API_KEY`. Leave `GROQ_MODEL=qwen/qwen3.8-27b` unless Groq renames the free production model. A retired id such as `llama-3.1-8b-instant` is rewritten to that default.
6. **Jira Cloud Free.** Create a site at https://www.atlassian.com/software/jira/free. Make a **team-managed** software project with key `INV`. Create an API token at https://id.atlassian.com/manage-profile/security/api-tokens. Set `JIRA_BASE_URL` (https://&lt;site&gt;.atlassian.net), `JIRA_EMAIL`, and `JIRA_API_TOKEN`. Check with `python -m invalid_agent.integrations.jira`. It must report Epic and Task. Seed once, from your machine, after the credentials are set:

   ```bash
   python -m invalid_agent.integrations.jira seed
   ```

   That command searches first and creates issues only when the case label is absent. A second run does not post. Issues are labeled `openfda` or `simulation`. The investigation loop only reads those issues. The guided page is read-only for visitors: the three Jira secrets do not show File or Sync buttons. To file tickets from the page, the owner also sets `JIRA_OWNER_PASSCODE` and enters it once per session. Invite the reader to the free site (the free plan is not a public anonymous board). `JIRA_SITE` is accepted as an alias of `JIRA_BASE_URL`.
7. **Streamlit Community Cloud.** Sign in at https://share.streamlit.io with GitHub. Deploy this repo. Main file: `streamlit_app.py`. Paste `.streamlit/secrets.toml.example` into the secrets editor with the real values: `DATA_BACKEND=openfda`, `LLM_BACKEND=groq`, `GROQ_API_KEY`, `GROQ_MODEL`, `DATABASE_URL_READONLY`, and the three Jira secrets. Leave `JIRA_OWNER_PASSCODE` empty on the public demo so visitors cannot write. Set it only if you want to unlock button-press writes yourself. Do not paste `OPENFDA_API_KEY` or the admin `DATABASE_URL`. Leave `MANUFACTURER_DISPLAY=real` so the page shows the firm names from the public reports. Set it to `anonymized` only to print Manufacturer A/B/C.
8. **Confirm.** Open the public URL. Press Reboot app once. Stay on the JJE chemistry-analyzer case. Week 1 should show 4,221 reports. Roche, Abbott Labs, and Siemens are over 1%. Ortho and The Binding Site are too few reports to judge. Ask `which companies are over 1%` and `how many complaints are in the dataset` with no question mark. Next stays off. Then type `Roche, Abbott Labs, and Siemens are over 1%.` Next turns on.

Local Ollama, after `ollama pull llama3.1:8b`:

```bash
LLM_BACKEND=ollama python -m invalid_agent.graph --scenario bad_lot --week 0
```

MAUDE cases, after step 4, from a laptop that has `DATABASE_URL` or `DATABASE_URL_READONLY`:

```bash
python -m invalid_agent.graph --scenario openfda_ooi --week 4
python -m invalid_agent.graph --scenario openfda_jje --week 4
```

## Limits

```bash
python evals/run_eval.py --backend deterministic
```

That command rewrites `evals/reports/<date>.md`. CI also runs `--limit 5 --smoke` as the fast check. The gate is `python evals/run_eval.py --backend deterministic --gate`. It scores all 22 files and fails the pull request when top-1, top-3, numeric fidelity, citations, or escalation drops below the floors pinned on 2026-11-29 (22, 22, 22, 22, and 22). The gate writes `out/eval_gate.md`. The workflow uploads that file as an Actions artifact named with the pull request head SHA, or the commit SHA when the run is not a pull request. The count is agreement with the designed labels. It is not a clinical accuracy claim. Failure names are `docs/evals/TAXONOMY.md`. The label rules are `scenarios/LABELING.md`.

## Models

`LLM_MODEL` is the only model setting.

| Where | Model | Notes |
|---|---|---|
| Local Ollama (default) | `llama3.1:8b` (Meta Llama 3.1 8B) | `ollama pull llama3.1:8b`, then `LLM_BACKEND=ollama` |
| Hosted Streamlit | Rules-only (deterministic) | Streamlit Community Cloud has no Ollama, so the hosted page does not run a model. `llama3.2:1b` is the suggested small tag for local or self-hosted Ollama (`LLM_MODEL=llama3.2:1b`). |
| Alternatives | Gemma 3 (`gemma3`), Phi-4 (`phi4`) | Set `LLM_MODEL` to that Ollama tag. Same code path. |

`LLM_BACKEND=deterministic` is the default and the CI path. `LLAMACPP_MODEL_PATH` is a file path for an optional Llama 3.2 1B GGUF, not a second model name. Leave the backend on `deterministic` when the file is absent.

## Eval

From `evals/reports/2026-10-20.md`. n = 22 synthetic scenarios, 4 held out. Gates were the Session 3 constants. They were not refit. Prompts were not edited against either split.

| Split | n | Evidence top-1 | Evidence top-3 | Keyword top-1 |
|---|---:|---:|---:|---:|
| All | 22 | 22/22 | 22/22 | 3/22 |
| Not held out | 18 | 18/18 | 18/18 | 2/18 |
| Holdout | 4 | 4/4 | 4/4 | 1/4 |

Week-0 graph on the same 22: numeric fidelity 22/22, 5 Whys citations 22/22, escalation matched the spec comparison 22/22. Mean latency 0.55s on the deterministic backend.

Failure notes that have to travel with the 22/22 cell:

- The keyword ranker, which only reads the week-0 note, matched 3/22. Those three are the flat files. On the three red herrings it repeated the note. On `weak_lot` it named the lot; the evidence ranker correctly stayed at `no_single_cause`.
- On four drift scenarios a reagent-lot stratum also cleared the bar. Top-1 stayed on the instrument.
- Llama 3.1 8B and Llama 3.2 1B were not installed for that run. The table is two ranking policies, not two models. Do not quote it as a model-accuracy number.

`evals/ab/PROTOCOL.md` is a protocol-first offline paired comparison of the same two ranking policies, the evidence ranker and the keyword baseline. The counts are `evals/reports/ab_2026-11-29.md`. The evidence 22/22 was already the CI floor. The week-0 keyword 3/22 is the table above. The new counts are the week-4 keyword calls and the story-week timing. Prompt versions and local 7B versus 1.5B arms need Ollama and are deferred.

## Charts

Built Plotly charts on the close-out (a weekly rate chart with rule-1 points marked, a before/after series, and a Pareto of invalid codes) and a Gantt of the investigation plan. The numbers are computed in code. The weekly rate chart is the practice file. The public MAUDE close-out does not draw an invalid-rate chart.

## Quality cost

The week-4 close-out and one exec-deck slide price a quality-cost case on the practice file. Prevention is $2 on each run. Appraisal is $4 on each run. Internal failure uses the file's planning cost on each lab invalid. That is the repeat test, the reagent, and tech time. The spike, the lab invalids above the promised count, is part of that internal cost. External failure is not priced. It would cover delayed results, repeat patient draws, and complaints, and this file does not count those. Stopping the leading group is $40 on each run in that group. The dollars are synthetic planning costs. They are not an invoice and not a company valuation. The recommendation still comes from the counts. A file of problem reports does not get those dollars.

## Warehouse

`python -m invalid_agent.warehouse.export` writes `dbt/seeds/runs.csv` from the `bad_lot` generator. `dbt build --project-dir dbt --profiles-dir dbt` builds DuckDB marts for the invalid rate by week, lot, and manufacturer, and by code as each code's invalids over all runs. Practice rows have no device manufacturer, so that mart groups the customer. CI runs that build. On week 4 the page reads the latest week from `out/warehouse.duckdb` when the file is present. A week shorter than 7 days shows its day count. Weeks 1 to 3 do not show it. If the file is missing, as on Streamlit Community Cloud, the page keeps the rates computed in the app. The Neon read path is unchanged. The lot relationship test points at `ref('runs')`, so a blank lot fails by design. Staging turns a blank into UNREPORTED, which is not a seed lot.

## Limits

- Synthetic scenarios (`scenarios/*.yaml`) are the CI fallback. The public cases (`cases/openfda_ooi.yaml`, `cases/openfda_jje.yaml`) read hosted MAUDE rows and do not fall back to synthetic rows when the database is missing.
- The MAUDE share is not a clinical invalid rate. The 2% cap stays visible and is labeled not estimable.
- The projection clears the leading stratum on the same file. It is not observed follow-up. `bad_lot` never turns Green, because the file is not rewritten.
- Laptop snapshot folders under `C:\Users\neels\Grok_Bot\Project_Agent\` are not created here. Annotated tags `session-1` through `session-9` are the snapshots. Check out the tag and copy the tree.
- Narrated MP4s are the academy on GitHub Pages, not files in `main`. Each session is two short clips pinned at tag `academy-v2` (`d057d3e`), not a line-by-line reading of every file. `academy/narration/` is that script. The logic traces under `docs/sessions/` remain the build diary.
- No agent swarm and no fine-tune.

## Layout

Session notes: `docs/sessions/session-N/LOGIC_TRACE.md` and `QUIZ.md`. Résumé lines copied from the eval report: `RESUME_BULLETS.md`. Product framing: `PRD.md`. The close-out of that PRD is `docs/prd/ROADMAP.md`, `docs/prd/PERMISSIONS.md`, and `docs/prd/ITERATION_LOG.md`. Discovery notes, all planned and none conducted: `docs/discovery/`. Decision records: `docs/adr/`. Disclaimer: `SIMULATION_DISCLAIMER.md`. Guided page notes: `docs/UI_AUDIT.md`. Call chain: `docs/ui/LOGIC_TRACE.md`.

## Academy

`academy/` is the static course: two short clips a session, an architecture note, a session summary, and an 8-question quiz on the boundaries. The clips and the line links are pinned at tag `academy-v2` (`d057d3e`) so a later edit to main cannot move them. Pass at 80% to open the next session. Videos are published on the `gh-pages` branch so a clone of `main` stays light. See `academy/README.md`.
