# ADR 0008: Jira writes on a capped sandbox

## Status

Accepted. The live sprint and the Story Points field on the Task screen have not been checked with the owner's token. This record replaces the earlier owner-only gate.

## Context

The guided page files manufacturer-complaint tickets and syncs the investigation plan. A public reader should be able to try that on a sandbox, and the sandbox has to stay small. The investigation graph is a different client and still must not create issues. ADR 0001 records that read path.

## Decision

`make_client` returns `ReadOnlyJira` or the dry run. It searches and links. It does not create. The guided page uses `TicketBoard` when the site, the email, and the API token are set. `JIRA_OWNER_PASSCODE` is optional. The guided page no longer asks for it: every browser session files as a visitor. The seed CLI and Sunday cleanup do not compare that passcode. Sunday cleanup builds `TicketBoard` with `owner=True`. The seed command uses `LiveJira` and does not read the passcode. A visitor issue is created with the label `inv-visitor`. A comment from a visitor adds a marker and does not add that label to an existing owner issue. Creates stay capped at 25 per session and 150 `manufacturer-complaint` creates in a UTC day. A visitor also stops after 120 write requests in the session. The sandbox stops creates and syncs 120 writes before the daily total of 600. Every visitor move to Done is outside that daily budget, not only the Resolve close. The In Progress hop that Done sometimes needs is part of that move. Creates, comments, labels, and any other status still count. The session cap of 120 still applies to a Done move. Weekly cleanup does not use the daily budget either. The owner bypasses those write caps. A visitor can comment, transition, label, link, or delete only an issue that carries `inv-visitor` and that session's label. An empty session id is replaced with a fresh token, so two visitors never share `inv-session-session`. An owner search excludes `inv-visitor` and does not reuse a visitor ticket. `delete_issue` refuses INV-1 through INV-39 for every caller. Each visitor gets a separate epic. That epic is not cached across sessions. The visitor epic stays open: it is a container, not a work ticket, so Resolve does not move it to Done. Cleanup that stops, including the 200-delete bound, exits with status 1. Cleanup deletes issues matching `project = INV AND labels = "inv-visitor" AND labels not in ("inv-cleaned") AND created <= -7d`, checks the label again, skips INV-1 through INV-39, and aborts above 200 deletes. A Sunday Action runs that command. The page does not. A repeat click skips a comment that already ends with `[inv-sync:<ticket>:<step>]`. Plan sync lives in `src/invalid_agent/integrations/agile.py`. It does not move a ticket to a lower status. Week 4 then marks the remaining plan tasks Done, posts the recommendation, and closes the epic. A sprint is created only when `_sprint_probe` finds a board. This change did not call the live site.

## Consequences

- Visitors with the three secrets can file. Their tickets are cleared weekly. Owner tickets are not.
- A plan sync stores the status from the transition. Status is read from Jira when someone clicks Refresh. A rerun with no click does not GET status. A visitor close reads labels first and moves only issues that carry `inv-visitor` and that session's label.
- Whether project INV already has an active sprint, and whether Story Points is on the screen, is still unknown. A missing field falls back to the issue property `inv-points` and the label `points-N`.

## Alternatives

- Keep writes behind the passcode. Rejected for this page. A recruiter could not see the Jira loop without the owner's secret.
- No Jira at all. Rejected. The board is how the weekly loop is visible outside the page.
