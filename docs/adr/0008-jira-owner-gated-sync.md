# ADR 0008: Jira writes stay behind the owner

## Status

Accepted. The live sprint and the Story Points field on the Task screen have not been checked with the owner's token.

## Context

The guided page files manufacturer-complaint tickets and syncs the investigation plan. A public reader of the Streamlit demo must not be able to create or move those issues. The investigation graph is a different client and still must not create issues. ADR 0001 records that read path.

## Decision

`make_client` returns `ReadOnlyJira` or the dry run. It searches and links. It does not create. The guided page uses `TicketBoard` only after `_jira_write_allowed` in `app/streamlit_app.py` is true. That needs the site, the email, the API token, and a session unlock that matches `JIRA_OWNER_PASSCODE` via `owner_passcode_matches`. Creates are capped at 25 per session and 25 `manufacturer-complaint` creates in the last day (`CREATE_LIMIT`, `DAILY_CREATE_LIMIT`). A repeat click skips a comment that already ends with `[inv-sync:<ticket>:<step>]`. Plan sync lives in `src/invalid_agent/integrations/agile.py`. It does not move a ticket to a lower status. A sprint is created only when `_sprint_probe` finds a board. No board, or an error, writes nothing. This change did not call the live site.

## Consequences

- Visitors with the three secrets and no passcode see a read-only caption and no File or Sync button.
- Status is read after a sync or when the owner clicks Refresh. A rerun with no click does not GET status.
- Whether project INV already has an active sprint, and whether Story Points is on the screen, is still unknown. A missing field falls back to the issue property `inv-points` and the label `points-N`.

## Alternatives

- Write whenever the three secrets are present. Rejected. The public demo would file tickets for every visitor who can see the secrets in the hosted app.
- No Jira at all. Rejected for the owner. The build board and the investigation tickets are how the weekly loop is visible outside the page. Visitors still get the page without them.
