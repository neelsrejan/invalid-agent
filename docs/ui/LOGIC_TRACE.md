# Guided page logic trace

The page is one script. It walks Week 1, then Week 2, then Week 3, then Week 4. Each week is one page: companies over 1% (`eda`), cause sets (`pareto`), simulated responses (`responses`), and the close-out (`closeout`). The JJE file is not sliced by week. Next stays off until that week's judge and guard both pass, or the reader presses Show me and the page logs the real sentence from `part_fact`. A question is answered and does not unlock Next. Python computes every count. Each week makes one Groq call. The model writes the reply and `meets_goal`. Python guards the entities and the numbers. The design is `docs/WEEK_DESIGN.md`.

There is no week switcher. The hosted picker lists JJE only.

## main

`main` (`app/streamlit_app.py:1438`) loads dotenv and Streamlit secrets, then `load_settings`. The banner is `PUBLIC_BANNER` or `PRACTICE_BANNER`. `_scenarios` (`app/streamlit_app.py:131`) lists cases. On the hosted app that returns only `cases/openfda_jje.yaml`. A local run appends that file after every `scenarios/*.yaml` file.

`ensure_checkout` (`src/invalid_agent/fresh.py:135`) drops stale `invalid_agent` modules. `note_imports` is `src/invalid_agent/fresh.py:164`. `main` calls `_init_state` and `_render_guided`. `main()` runs at import so `streamlit run` and AppTest both enter here.

## _init_state

`_init_state` (`app/streamlit_app.py:140`). Keys in `_KEPT_KEYS` are re-assigned when already present. `story_week` cannot rise above `unlocked_week`, and `unlocked_week` cannot rise above 4. Changing `scenario_id` clears the story and locks the walk back to week 1. On a fresh session, if `scenario_id` is not already set, `?case=` selects the case when that id is in the list; otherwise the first listed case is used.

## _render_guided

`_render_guided` (`app/streamlit_app.py:1395`) loads one week view through `_week_view` (`app/streamlit_app.py:249`), which calls `build_week_view` (`src/invalid_agent/ui/story.py:59`). A load failure logs the exception type and shows one fixed sentence. Every week shows the case title as plain text. There is no case selectbox, and the view is not loaded a second time.

The title comes from `progress_label` (`src/invalid_agent/ui/guide.py:61`) and `GUIDE_STEPS` (`src/invalid_agent/ui/guide.py:26`). The four ids are `eda`, `pareto`, `responses`, `closeout`.

`_scroll_to_week` (`app/streamlit_app.py:1376`) runs a `components.html` script once when `story_week` changes. A later rerun on the same week does not emit the script, so Show me, talk, and opening a ticket do not jump the page. A case change clears the remembered week so the next case opens at the top.

`_render_audit` (`app/streamlit_app.py:1204`) draws that week's table, chart, and note. Every chart and table gets a stable key from the week, the step, and the company or code, so two fishbone diagrams on the same branch do not share a Streamlit element id. Week 2 draws one Pareto chart per flagged company (bars plus a cumulative line). Week 4 close-out calls `_render_closeout_charts` (`app/streamlit_app.py:1145`). When the file counts test runs (`estimable`), that draws `p_chart_figure` with rule-1 points marked and a caption for the limit formula (center plus or minus 3 times the spread), and, when a what-if series exists, `before_after_figure`. The figure does not mark the other zone rules. A file that counts problem reports, including the public JJE case, does not draw an invalid-rate chart. Both kinds of file draw `gantt_figure` (`src/invalid_agent/artifacts/gantt.py:47`) from `build_plan`. The T5 bar uses `cause_plain` for the label. The owner still comes from the cause id. The deck still writes its own matplotlib PNG. `_render_talk` (`app/streamlit_app.py:1019`) is on every week. `_nav` (`app/streamlit_app.py:1343`) draws Back, Show me, and Next. Next is disabled until the week is done. Leaving week 1 logs the data-request tickets. Leaving week 2 logs the statement-and-triage tickets. Those messages are shown in the app and are not sent.

The week view cache key is `_VIEW_SCHEMA` (`app/streamlit_app.py:245`). Press Reboot app once after a deploy that changes the view.

## Tickets and Action Items

Ticket IDs stay `W{week}-{company-slug}` on week 1 and `W{week}-{company-slug}-{code}` on week 2 (`_ticket_id`, `app/streamlit_app.py:399`). The visible title is `W<n> (Independent review to <Company>): <plain title>` (`_review_title`, `app/streamlit_app.py:406`). Week 1's plain title is `Data alert: field validity issue above 1%`. A coded issue uses `Data alert:` plus `code_phrase` (`src/invalid_agent/ui/plain.py:322`), so `INV-MECH` reads as a mechanical problem. The same string is the Action Item button, the draft heading, the week-3 issue heading, the carried ticket, and the ticket page subheader. The id stays on the ticket page as **Id.**

`_render_action_items` (`app/streamlit_app.py:965`) draws the Week 1 "Action Items" heading only after the `eda` part is done (`meets_goal` or Show me), one complaint-detail ticket per flagged company, before the week-1 Next button. `_ensure_tickets` skips an id that is already in `open_items`, so a rerun does not duplicate tickets.

A ticket is opened in the same Streamlit session by a button that sets `st.query_params` to `case=<scenario_id>` and `ticket=<id>`. That updates the URL without starting a new session, so `story_week`, `done_parts`, `open_items`, and chat stay put. A cold visit (fresh session or shared URL) is read in `_init_state`: if `scenario_id` is not already set, `?case=` selects the case, then `_ticket_record` looks in `open_items` and otherwise rebuilds the row from that case's week-1 view (`_case_view`, `_complaint_ticket_rows`, `_issue_ticket_rows`). Evidence is left off a complaint ticket when the company total is 0. A missing id shows "That ticket is not open in this session." Back clears the ticket query param and returns to the current week.

## Jira integration

Jira Cloud is the system of record for the manufacturer-complaint tickets. The page is the front end. `TicketBoard` (`src/invalid_agent/integrations/jira.py`) is the client behind create, search, comment, transition, and link. `make_client` is still the read-only client for the investigation graph. The week page does not use it to file these tickets.

REST v3, basic auth. The site is `JIRA_BASE_URL`, or `JIRA_SITE` when that is the name in the secrets. `JIRA_EMAIL` and `JIRA_API_TOKEN` (or `JIRA_TOKEN`) complete the triple. `JIRA_PROJECT_KEY` defaults to `INV`. Nothing is read from a committed file. With any of the three missing, `jira_enabled` is false. Write buttons also stay hidden until the owner sets `JIRA_OWNER_PASSCODE` and unlocks the session (`_unlock_jira_writes`, `app/streamlit_app.py:615`, compared with `owner_passcode_matches`, `src/invalid_agent/integrations/jira.py:236`). `_jira_write_allowed` (`app/streamlit_app.py:603`) and `_jira_configured` (`:611`) are that write gate. With the three secrets but no passcode, the caption says Jira is read-only on the public demo and the tickets stay in the app.

Nothing is filed on page load. After an unlock, Week 1 Action Items have "File in Jira" and "File all in Jira" (`_file_tickets`, `app/streamlit_app.py:695`). Week 2 "Sync drafts to Jira" (`_sync_drafts`, `:793`) comments the draft and moves the company issue to In Progress, then creates each cause ticket and links it with the site's relates type (`link`, `jira.py:351`). Week 3 "Sync findings to Jira" comments the fishbone branch and the response evidence and adds a `root-cause-<CODE>` label. Week 4 "Resolve in Jira" comments the close-out and moves the issue to Done. The week buttons are `_jira_sync_button` (`app/streamlit_app.py:923`). Transition ids come from `GET /rest/api/3/issue/{key}/transitions` (`_transition`, `jira.py:323`), matched on the destination status name or the transition name. Epic Name and Epic Link are discovered from `GET /rest/api/3/field`. A team-managed site with no Epic Link field uses `parent` instead. The epic summary is `Manufacturer complaint tickets (independent review)`, found by search before it is created.

`TicketBoard` (`src/invalid_agent/integrations/jira.py:267`) is the write client. Idempotency: each task is labeled `manufacturer-complaint` and `inv-ticket-<id>-<case>` (`ticket_label`, `:223`). A later click searches that label (`file_ticket`, `:391`) and reuses the key. Each comment ends with `[inv-sync:<ticket>:<step>]` (`review_marker`, `:218`). `_comment_texts` (`:616`) reads the issue comments; if that marker is already on the issue, `sync_step` (`:414`) skips the comment, the label update, and the transition. A status that is already the target does not post a transition. Creates are capped at 25 per session and at 25 `manufacturer-complaint` issues created in the last day (`_created_today`, `:524`). Reuse does not count. A transport error (`_failure`, `:635`) is returned to the page and does not include the token.

The session keeps `jira_keys`, `jira_creates`, and `jira_activity`. `_record_jira` (`app/streamlit_app.py:664`) and `_render_jira_activity` (`:937`) list the key, the action, and the browse link for what this session pushed. A click also shows `Jira updated: INV-123 commented and moved to In Progress` with that link.

## audit.py

`company_table` (`src/invalid_agent/ui/audit.py:44`) is one row per company. Share is invalid rows divided by total rows. A company with fewer than 100 reports is too few to judge. `cause_set_for` (`src/invalid_agent/ui/audit.py:143`) is the smallest top-of-Pareto set that brings the company to 1% or under. When the last slot is a tie, the set records every code at that count. `show_me_fact` (`src/invalid_agent/ui/audit.py:332`) is the sentence Show me logs. `hints_for` (`src/invalid_agent/ui/audit.py:366`) returns no lines.

## Week 1 judge

`judge_week1` (`src/invalid_agent/ui/week1.py:36`) makes one Groq call. The call carries the compact company table, the week rubric, and the user text, at temperature 0, with a 15 second timeout. The fallback model gets the same limit, so the two calls together stay near 30 seconds. The model writes the reply and a `meets_goal` JSON object.

`_guard` (`src/invalid_agent/ui/week1.py:326`) keeps `meets_goal` only when it is true and `_name_gap` (`src/invalid_agent/ui/week1.py:313`) finds every flagged company named in its own segment without a negation. An extra company blocks Next only when that same segment claims it is over the line. A segment that says under, below, not, no, neither, nor, less than, fine, or ok does not. Matching is case-insensitive and uses the company aliases (`abbott` is Abbott Labs). This is a name check, not a required phrase. When that check overrides a true `meets_goal`, the reply is one neutral line and does not name the missing or wrong company. Percents in the reply have to be on the table (`prose_numbers_match`, `src/invalid_agent/ui/week1.py:91`). An N-of-M pair is checked when its total is at least 100, or when that total belongs to a company named in the same sentence. A bare pair such as `2 of 3` is left alone. A failed call, an unparsed reply, or an invented number is replaced by `python_sentence` (`src/invalid_agent/ui/week1.py:77`). Week 1 does not run `reword_reply` (`src/invalid_agent/ui/talkback.py:265`). The decision is `docs/adr/0002-week1-model-judges.md`.

## talk-back

`example_prompts` (`src/invalid_agent/ui/talkback.py:146`) fills the prompt buttons. `respond` (`src/invalid_agent/ui/talkback.py:196`) sends every audit week through `_respond_audit` (`src/invalid_agent/ui/talkback.py:231`). Week 1 calls `judge_week1`. Weeks 2-4 call `judge_week` (`src/invalid_agent/ui/weeks.py:66`). `_guard` (`src/invalid_agent/ui/weeks.py:355`) keeps `meets_goal` only when the required entities are named in their own run and an extra entity is not claimed there. A negated required entity counts as missing. A later segment that does not name that entity does not clear the negation. The override line does not name the entity. The audit weeks do not run `reword_reply` (`src/invalid_agent/ui/talkback.py:265`). `part_fact` (`src/invalid_agent/ui/talkback.py:557`) is the Show me sentence. Questions never confirm. The six-part grader below `AUDIT_WEEKS` remains for the synthetic practice cases.

`explore_facts` (`src/invalid_agent/ui/explore.py:81`) attaches the audit table. `_audit_for_week` (`src/invalid_agent/ui/explore.py:126`) hides cause sets until week 2, company notes until week 3, and close-outs until week 4. The rows themselves stay the whole file.
