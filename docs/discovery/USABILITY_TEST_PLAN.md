# Usability test plan

Status: **PLANNED, NOT CONDUCTED.**

No participant has used the page for this test. There is no success rate, no time-on-task, and no quote.

## Setup

One reader at a time, on the public Streamlit demo, signed out of any owner passcode. The practice file `bad_lot` is the local fallback if the hosted table is down. Tell them the banner: simulation, not for clinical use.

Five sessions are planned. The same five roles as `INTERVIEW_PROTOCOL.md` are the intended readers. They have not been scheduled.

## Tasks

| Task | Ask | Done when |
|---|---|---|
| T1 | Find which companies are over 1% on week 1 | They can point at the table without asking where the rate is computed |
| T2 | Move to week 2 only after the page allows Next | They notice Next stays off until the week's check passes |
| T3 | Open one ticket and come back | The week they were on is still the week on screen |
| T4 | On week 4, find the plan bars and the longest chain | They can say the chain is a plan, not a clinical timeline |
| T5 | Look for a way to file a Jira issue | They find File or Sync, and the page says visitor tickets are cleared weekly |

## What we would record

For each task: finished or not, where they hesitated, and one sentence in their words. Those sentences do not exist yet.

## What would count as a problem

- A reader thinks a chart is a clinical invalid rate on a file of problem reports.
- A reader cannot tell that a filed ticket is a visitor ticket that will be cleared.
- A reader sees a later week's task, such as T12, while they are still on week 1.

## Out of this test

Owner unlock, live sprint creation, and the Groq judge. Those need the owner's token or key and are not part of a visitor session.
