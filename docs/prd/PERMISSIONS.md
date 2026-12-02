# API and permissions

This is the rule the guided page enforces. It is not a Jira permission scheme exported from the live site. The live scheme was not read.

## Visitors

A public reader can open the guided case, the charts, the plan downloads, and the burndown. When the three Jira secrets are set, they can also file, comment, and sync. Those issues are labeled `inv-visitor` and cleared weekly. The investigation graph uses the read-only client and does not file these tickets. See `_jira_write_allowed` in `app/streamlit_app.py` and `make_client` in `src/invalid_agent/integrations/jira.py`.

## Owner

Writes need `JIRA_SITE` (or `JIRA_BASE_URL`), `JIRA_EMAIL`, and `JIRA_API_TOKEN`. `JIRA_OWNER_PASSCODE` is optional. The guided page does not ask for it, and every browser session files as a visitor. The seed CLI and Sunday cleanup still compare it with SHA-256 and `hmac.compare_digest` in `owner_passcode_matches`. A match there marks the owner, so those tickets are not cleared. A miss leaves that caller a visitor. The comparison does not log the token or the passcode.

The API token is an Atlassian token for that user. This app does not request an OAuth scope list. Whatever that user can do in Jira, the token can do. The page then caps visitor writes and cleans visitor issues weekly.

## What a write may do

An explicit button may create, comment, transition, set points, and assign a sprint. Nothing is posted on page load. Week 4 also closes the remaining plan tasks. The epic stays open.

Caps of 25 creates per session and 150 manufacturer-complaint creates per UTC day, in `CREATE_LIMIT` and `DAILY_CREATE_LIMIT`, plus write-request caps of 120 per visitor session and 600 per UTC day. Creates and syncs cannot use the last 120 of that daily budget. Every visitor move to Done is outside that daily budget, including the In Progress hop Done sometimes needs, and the session cap of 120 still applies to it. Weekly cleanup is not blocked by the daily budget either. The owner bypasses the write-request caps. Search does not count. A visitor can change only an issue that already carries `inv-visitor` and that session's label.

- Session cap: creates in this Streamlit session, including a new epic and a new sprint.
- Daily cap: `manufacturer-complaint` issues created in the last day, counted with JQL. Reuse does not count.

A repeat click looks for `[inv-sync:<ticket>:<step>]` and does not comment or transition again. A plan task that is already Done is not moved back to In Progress.

Status is read only after a plan sync or when the owner clicks Refresh from Jira. A rerun with no click does not GET status.

## What stays unread

Switching cases clears the plan keys and the cached statuses. A visitor never sees another case's ticket status from that cache.
