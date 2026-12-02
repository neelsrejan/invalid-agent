"""Week-ticket Jira lifecycle against an in-memory site. No socket."""

import json

from invalid_agent.config import load_settings
from invalid_agent.integrations.jira import (
    CREATE_LIMIT,
    DAILY_CREATE_LIMIT,
    EPIC_SUMMARY,
    TicketBoard,
    clear_board_caches,
    owner_passcode_matches,
    review_marker,
    ticket_label,
)


def _settings(monkeypatch):
    monkeypatch.delenv("JIRA_BASE_URL", raising=False)
    monkeypatch.setenv("JIRA_SITE", "https://example.atlassian.net")
    monkeypatch.setenv("JIRA_EMAIL", "pm@example.com")
    monkeypatch.setenv("JIRA_API_TOKEN", "super-secret-token")
    monkeypatch.setenv("JIRA_PROJECT_KEY", "INV")
    return load_settings()


class MemorySite:
    def __init__(self, link_name: str = "Relates to", transition_id: str = "91") -> None:
        self.calls: list[tuple] = []
        self.issues: list[dict] = []
        self.comments: dict[str, list[str]] = {}
        self.links: list[dict] = []
        self.link_name = link_name
        self.transition_id = transition_id
        self.fail = False
        self.strict_done = False
        self._n = 0

    def request(self, method, path, body=None):
        self.calls.append((method, path, body))
        if self.fail:
            raise RuntimeError("401 super-secret-token from the fake site")
        if path == "/rest/api/3/field":
            return [
                {"id": "customfield_10011", "name": "Epic Name"},
                {"id": "customfield_10014", "name": "Epic Link"},
            ]
        if path == "/rest/api/3/issueLinkType":
            return {"issueLinkTypes": [{"name": self.link_name}, {"name": "Blocks"}]}
        if path == "/rest/api/3/search/jql":
            return {"issues": self._match(str((body or {}).get("jql") or ""))}
        if method == "POST" and path == "/rest/api/3/issue":
            return self._create((body or {}).get("fields") or {})
        if method == "POST" and path == "/rest/api/3/issueLink":
            self.links.append(body or {})
            return {}
        key = self._key(path)
        if method == "POST" and path.endswith("/comment"):
            text = ""
            node = (body or {}).get("body") or {}
            for block in node.get("content") or []:
                for part in block.get("content") or []:
                    text += str(part.get("text") or "")
            self.comments.setdefault(key, []).append(text)
            return {}
        if method == "GET" and "/comment" in path:
            rows = []
            for text in self.comments.get(key, []):
                rows.append({"body": {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}]}})
            return {"comments": rows}
        if method == "GET" and path.endswith("/transitions"):
            return {"transitions": self._transitions(key)}
        if method == "POST" and path.endswith("/transitions"):
            issue = self._by_key(key)
            chosen = str((body or {}).get("transition", {}).get("id") or "")
            for option in self._transitions(key):
                if option["id"] == chosen:
                    issue["status"] = option["to"]["name"]
            return {}
        if method == "PUT" and path.startswith("/rest/api/3/issue/"):
            issue = self._by_key(key)
            for change in (body or {}).get("update", {}).get("labels", []):
                added = change.get("add")
                if added and added not in issue["labels"]:
                    issue["labels"].append(added)
                removed = change.get("remove")
                if removed and removed in issue["labels"]:
                    issue["labels"].remove(removed)
            return {}
        if method == "DELETE" and path.startswith("/rest/api/3/issue/"):
            key = self._key(path)
            if getattr(self, "deny_delete", False):
                raise RuntimeError("403 delete")
            if getattr(self, "delete_error", ""):
                raise RuntimeError(str(self.delete_error))
            if not any(issue["key"] == key for issue in self.issues):
                self._missing(key)
            self.issues = [issue for issue in self.issues if issue["key"] != key]
            return {}
        if method == "GET" and path.startswith("/rest/api/3/issue/"):
            issue = self._by_key(key)
            links = []
            for row in self.links:
                left = row["inwardIssue"]["key"]
                right = row["outwardIssue"]["key"]
                if left == key:
                    links.append({"outwardIssue": {"key": right}})
                elif right == key:
                    links.append({"inwardIssue": {"key": left}})
            return {
                "key": key,
                "fields": {
                    "summary": issue["summary"],
                    "labels": list(issue["labels"]),
                    "status": {"name": issue["status"]},
                    "issuetype": {"name": issue.get("type") or "Task"},
                    "issuelinks": links,
                },
            }
        raise AssertionError(f"unexpected {method} {path}")

    def _key(self, path: str) -> str:
        parts = path.split("/")
        return parts[5].split("?")[0]

    def _missing(self, key: str) -> None:
        err = RuntimeError(f"404 Not Found: {key}")
        err.response = type("Response", (), {"status_code": 404})()
        raise err

    def _by_key(self, key: str) -> dict:
        for issue in self.issues:
            if issue["key"] == key:
                return issue
        self._missing(key)

    def _create(self, fields: dict) -> dict:
        self._n += 1
        key = f"INV-{self._n}"
        self.issues.append(
            {
                "key": key,
                "summary": fields.get("summary") or "",
                "labels": list(fields.get("labels") or []),
                "status": "To Do",
                "type": (fields.get("issuetype") or {}).get("name") or "Task",
                "fields": fields,
            }
        )
        return {"id": str(self._n), "key": key}

    def _match(self, jql: str) -> list[dict]:
        import re

        wanted = [
            match.group(1) or match.group(2)
            for match in re.finditer(r'labels\s*=\s*(?:"([^"]+)"|([A-Za-z0-9][A-Za-z0-9_-]*))', jql)
        ]
        excluded = re.findall(r'labels\s+not\s+in\s*\(\s*"?([A-Za-z0-9_-]+)"?\s*\)', jql)
        old = "created <= -7d" in jql
        matched = []
        for issue in self.issues:
            if any(label not in issue["labels"] for label in wanted):
                continue
            if any(label in issue["labels"] for label in excluded):
                continue
            if old and int(issue.get("age_days") or 0) < 7:
                continue
            if "issuetype = Epic" in jql and issue["type"] != "Epic":
                continue
            if "Manufacturer complaint tickets" in jql and "Manufacturer complaint tickets" not in issue["summary"]:
                continue
            matched.append(
                {
                    "key": issue["key"],
                    "fields": {"summary": issue["summary"], "labels": list(issue["labels"])},
                }
            )
        return matched

    def _transitions(self, key: str) -> list[dict]:
        status = self._by_key(key)["status"]
        options = []
        if status != "In Progress" and status != "Done":
            options.append({"id": self.transition_id, "name": "Start Progress", "to": {"name": "In Progress"}})
        if status != "Done" and not (self.strict_done and status == "To Do"):
            options.append({"id": "99", "name": "Resolve", "to": {"name": "Done"}})
        return options

    def posts(self, path: str) -> list[tuple]:
        return [call for call in self.calls if call[0] == "POST" and call[1] == path]

    def posts_ending(self, suffix: str) -> list[tuple]:
        return [call for call in self.calls if call[0] == "POST" and str(call[1]).endswith(suffix)]


def _board(
    monkeypatch,
    site: MemorySite | None = None,
    limit: int = CREATE_LIMIT,
    daily_limit: int = DAILY_CREATE_LIMIT,
) -> tuple[TicketBoard, MemorySite]:
    site = site or MemorySite()
    clear_board_caches()
    board = TicketBoard(_settings(monkeypatch), transport=site, create_limit=limit, daily_limit=daily_limit)
    assert "super-secret-token" not in repr(board)
    return board, site


def test_file_creates_epic_once_and_reuses_the_task(monkeypatch):
    board, site = _board(monkeypatch)
    summary = "W1 (Independent review to Roche): Data alert: field validity issue above 1%"
    first = board.file_ticket(
        ticket_id="W1-roche",
        case_id="openfda_jje",
        summary=summary,
        description="Case: openfda_jje\nEvidence: 3.60% (81 of 2249)",
        creates_used=0,
    )
    assert first["ok"] is True
    assert first["action"] == "created"
    assert first["creates"] == 2
    assert first["url"] == "https://example.atlassian.net/browse/INV-2"
    epic = site.issues[0]
    task = site.issues[1]
    assert epic["summary"] == EPIC_SUMMARY
    assert epic["fields"]["customfield_10011"] == EPIC_SUMMARY
    assert task["fields"]["customfield_10014"] == epic["key"]
    assert "manufacturer-complaint" in task["labels"]
    assert ticket_label("W1-roche", "openfda_jje") in task["labels"]
    second = board.file_ticket(
        ticket_id="W1-roche",
        case_id="openfda_jje",
        summary=summary,
        description="again",
        creates_used=first["creates"],
    )
    assert second["action"] == "reused"
    assert second["key"] == first["key"]
    assert second["creates"] == 0
    assert len(site.posts("/rest/api/3/issue")) == 2


def test_existing_label_is_reused_without_a_create(monkeypatch):
    site = MemorySite()
    label = ticket_label("W1-roche", "openfda_jje")
    site.issues.append(
        {
            "key": "INV-9",
            "summary": "already there",
            "labels": ["manufacturer-complaint", label],
            "status": "To Do",
            "type": "Task",
            "fields": {},
        }
    )
    board, site = _board(monkeypatch, site)
    result = board.file_ticket(
        ticket_id="W1-roche",
        case_id="openfda_jje",
        summary="W1 (Independent review to Roche): Data alert: field validity issue above 1%",
        description="evidence",
        creates_used=0,
    )
    assert result["action"] == "reused"
    assert result["key"] == "INV-9"
    assert result["creates"] == 0
    assert site.posts("/rest/api/3/issue") == []


def test_draft_sync_comments_and_transitions_once(monkeypatch):
    board, site = _board(monkeypatch)
    filed = board.file_ticket(
        ticket_id="W1-roche",
        case_id="openfda_jje",
        summary="W1 (Independent review to Roche): Data alert: field validity issue above 1%",
        description="draft me",
        creates_used=0,
    )
    draft = "Please send the complaint detail for the elevated invalid share."
    first = board.sync_step(
        ticket_id="W1-roche",
        key=filed["key"],
        step="week2",
        body=draft,
        status="In Progress",
    )
    assert first["action"] == "commented and moved to In Progress"
    transition_posts = [call for call in site.calls if call[0] == "POST" and call[1].endswith("/transitions")]
    assert transition_posts[0][2]["transition"]["id"] == "91"
    assert site._by_key(filed["key"])["status"] == "In Progress"
    comment = site.comments[filed["key"]][0]
    assert draft in comment
    assert review_marker("W1-roche", "week2") in comment
    before = len(site.calls)
    second = board.sync_step(
        ticket_id="W1-roche",
        key=filed["key"],
        step="week2",
        body=draft,
        status="In Progress",
    )
    assert second["action"] == "skipped"
    assert not any(call[0] == "POST" for call in site.calls[before:])


def test_marker_skips_the_transition_even_when_the_status_is_still_to_do(monkeypatch):
    board, site = _board(monkeypatch)
    filed = board.file_ticket(
        ticket_id="W1-abbott-labs",
        case_id="openfda_jje",
        summary="W1 (Independent review to Abbott Labs): Data alert: field validity issue above 1%",
        description="evidence",
        creates_used=0,
    )
    site.comments[filed["key"]] = [review_marker("W1-abbott-labs", "week2")]
    before = len(site.calls)
    result = board.sync_step(
        ticket_id="W1-abbott-labs",
        key=filed["key"],
        step="week2",
        body="draft",
        status="In Progress",
    )
    assert result["action"] == "skipped"
    assert site._by_key(filed["key"])["status"] == "To Do"
    assert not any(call[0] == "POST" for call in site.calls[before:])


def test_spawned_ticket_is_linked_once_with_the_discovered_type(monkeypatch):
    board, site = _board(monkeypatch)
    parent = board.file_ticket(
        ticket_id="W1-roche",
        case_id="openfda_jje",
        summary="W1 (Independent review to Roche): Data alert: field validity issue above 1%",
        description="parent",
        creates_used=0,
    )
    child = board.file_ticket(
        ticket_id="W2-roche-inv-mech",
        case_id="openfda_jje",
        summary="W2 (Independent review to Roche): Data alert: a mechanical problem",
        description="cause",
        creates_used=parent["creates"],
    )
    first = board.link(parent["key"], child["key"])
    assert first["action"] == "linked"
    assert site.links[0]["type"]["name"] == "Relates to"
    second = board.link(parent["key"], child["key"])
    assert second["action"] == "skipped"
    assert len(site.links) == 1


def test_finding_adds_a_root_cause_label_once(monkeypatch):
    board, site = _board(monkeypatch)
    filed = board.file_ticket(
        ticket_id="W2-roche-inv-mech",
        case_id="openfda_jje",
        summary="W2 (Independent review to Roche): Data alert: a mechanical problem",
        description="cause",
        creates_used=0,
    )
    body = "Root cause: a mechanical problem. Fishbone branch: Machine."
    first = board.sync_step(
        ticket_id="W2-roche-inv-mech",
        key=filed["key"],
        step="week3",
        body=body,
        status="In Progress",
        labels=["root-cause-INV-MECH"],
    )
    assert first["ok"] is True
    assert "root-cause-INV-MECH" in site._by_key(filed["key"])["labels"]
    assert review_marker("W2-roche-inv-mech", "week3") in site.comments[filed["key"]][0]
    puts = [call for call in site.calls if call[0] == "PUT"]
    assert len(puts) == 1
    second = board.sync_step(
        ticket_id="W2-roche-inv-mech",
        key=filed["key"],
        step="week3",
        body=body,
        status="In Progress",
        labels=["root-cause-INV-MECH"],
    )
    assert second["action"] == "skipped"
    assert len([call for call in site.calls if call[0] == "PUT"]) == 1


def test_resolution_moves_to_done_once(monkeypatch):
    board, site = _board(monkeypatch)
    filed = board.file_ticket(
        ticket_id="W1-siemens",
        case_id="openfda_jje",
        summary="W1 (Independent review to Siemens): Data alert: field validity issue above 1%",
        description="close",
        creates_used=0,
    )
    statement = "Simulated close-out for Siemens."
    first = board.sync_step(
        ticket_id="W1-siemens",
        key=filed["key"],
        step="week4",
        body=statement,
        status="Done",
    )
    assert first["action"] == "commented and moved to Done"
    assert site._by_key(filed["key"])["status"] == "Done"
    done_posts = [
        call
        for call in site.calls
        if call[0] == "POST" and str(call[1]).endswith("/transitions") and call[2]["transition"]["id"] == "99"
    ]
    assert len(done_posts) == 1
    assert statement in site.comments[filed["key"]][0]
    second = board.sync_step(
        ticket_id="W1-siemens",
        key=filed["key"],
        step="week4",
        body=statement,
        status="Done",
    )
    assert second["action"] == "skipped"
    assert len([call for call in site.calls if call[0] == "POST" and str(call[1]).endswith("/transitions")]) == 1


def test_done_hops_through_in_progress_when_that_is_the_only_transition(monkeypatch):
    site = MemorySite()
    site.strict_done = True
    board, site = _board(monkeypatch, site)
    filed = board.file_ticket(
        ticket_id="W1-roche",
        case_id="openfda_jje",
        summary="W1 (Independent review to Roche): Data alert: field validity issue above 1%",
        description="close",
        creates_used=0,
    )
    result = board.sync_step(
        ticket_id="W1-roche",
        key=filed["key"],
        step="week4",
        body="Resolved.",
        status="Done",
    )
    assert result["action"] == "commented and moved to Done"
    assert site._by_key(filed["key"])["status"] == "Done"
    ids = [
        call[2]["transition"]["id"]
        for call in site.calls
        if call[0] == "POST" and str(call[1]).endswith("/transitions")
    ]
    assert ids == ["91", "99"]


def test_create_limit_blocks_the_next_issue(monkeypatch):
    board, site = _board(monkeypatch, limit=2)
    first = board.file_ticket(
        ticket_id="W1-roche",
        case_id="bad_lot",
        summary="W1 (Independent review to Roche): Data alert: field validity issue above 1%",
        description="one",
        creates_used=0,
    )
    assert first["creates"] == 2
    second = board.file_ticket(
        ticket_id="W1-abbott-labs",
        case_id="bad_lot",
        summary="W1 (Independent review to Abbott Labs): Data alert: field validity issue above 1%",
        description="two",
        creates_used=first["creates"],
    )
    assert second["action"] == "rate-limited"
    assert second["ok"] is False
    assert len(site.issues) == 2


def test_api_error_is_returned_and_hides_the_token(monkeypatch):
    site = MemorySite()
    site.fail = True
    board, _site = _board(monkeypatch, site)
    result = board.file_ticket(
        ticket_id="W1-roche",
        case_id="openfda_jje",
        summary="W1 (Independent review to Roche): Data alert: field validity issue above 1%",
        description="evidence",
        creates_used=0,
    )
    assert result["ok"] is False
    assert result["error"] == "RuntimeError"
    assert "super-secret-token" not in json.dumps(result)


def test_missing_secrets_stay_disabled(monkeypatch):
    for key in ("JIRA_BASE_URL", "JIRA_SITE", "JIRA_URL", "JIRA_EMAIL", "JIRA_API_TOKEN", "JIRA_TOKEN", "JIRA_OWNER_PASSCODE"):
        monkeypatch.delenv(key, raising=False)
    settings = load_settings()
    assert settings.jira_enabled is False


def test_owner_passcode_compare_is_length_safe():
    assert owner_passcode_matches("owner-pass", "owner-pass") is True
    assert owner_passcode_matches("owner-pas", "owner-pass") is False
    assert owner_passcode_matches("owner-pass", "") is False
    assert owner_passcode_matches("", "owner-pass") is False


def test_create_without_a_key_is_a_failure(monkeypatch):
    site = MemorySite()
    real_create = site._create

    def empty(_fields):
        real_create(_fields)
        return {"id": "1", "key": ""}

    site._create = empty
    board, _site = _board(monkeypatch, site)
    result = board.file_ticket(
        ticket_id="W1-roche",
        case_id="openfda_jje",
        summary="W1 (Independent review to Roche): Data alert: field validity issue above 1%",
        description="evidence",
        creates_used=0,
    )
    assert result["ok"] is False
    assert result["error"] == "RuntimeError"
    assert "no issue key" in result["detail"]
    assert result["creates"] == 0


def test_daily_create_limit_blocks_after_today_s_issues(monkeypatch):
    board, site = _board(monkeypatch, daily_limit=2)
    first = board.file_ticket(
        ticket_id="W1-roche",
        case_id="openfda_jje",
        summary="W1 (Independent review to Roche): Data alert: field validity issue above 1%",
        description="one",
        creates_used=0,
    )
    assert first["creates"] == 2
    second = board.file_ticket(
        ticket_id="W1-abbott-labs",
        case_id="openfda_jje",
        summary="W1 (Independent review to Abbott Labs): Data alert: field validity issue above 1%",
        description="two",
        creates_used=0,
    )
    assert second["action"] == "rate-limited"
    assert second["scope"] == "daily"
    assert second["limit"] == 2
    assert len(site.issues) == 2


def test_link_error_is_returned_and_does_not_raise(monkeypatch):
    board, site = _board(monkeypatch)
    parent = board.file_ticket(
        ticket_id="W1-roche",
        case_id="openfda_jje",
        summary="W1 (Independent review to Roche): Data alert: field validity issue above 1%",
        description="parent",
        creates_used=0,
    )
    child = board.file_ticket(
        ticket_id="W2-roche-inv-mech",
        case_id="openfda_jje",
        summary="W2 (Independent review to Roche): Data alert: a mechanical problem",
        description="cause",
        creates_used=parent["creates"],
    )
    site.fail = True
    result = board.link(parent["key"], child["key"])
    assert result["ok"] is False
    assert result["error"] == "RuntimeError"
    assert "super-secret-token" not in (result.get("detail") or "")


def test_a_real_404_is_gone_and_a_permission_error_is_not():
    from invalid_agent.integrations.jira import _exception_is_gone

    missing = RuntimeError("nope")
    missing.response = type("Response", (), {"status_code": 404})()
    assert _exception_is_gone(missing) is True
    assert _exception_is_gone(RuntimeError("HTTP 404 Not Found")) is True
    assert _exception_is_gone(KeyError("fields")) is True
    assert _exception_is_gone(RuntimeError("You are missing permission to delete this issue")) is False
    assert _exception_is_gone(RuntimeError("required field is missing from the request")) is False
    assert _exception_is_gone(RuntimeError("403 delete")) is False


def test_delete_issue_refuses_inv_1_through_39(monkeypatch):
    board, site = _board(monkeypatch)
    result = board.delete_issue("INV-7")
    assert result["ok"] is False
    assert result["error"] == "protected"
    assert result["action"] == "skipped"
    assert not any(call[0] == "DELETE" for call in site.calls)
    site.issues.append(
        {
            "key": "INV-7",
            "summary": "seeded",
            "labels": ["inv-visitor"],
            "status": "To Do",
            "fields": {"labels": ["inv-visitor"], "summary": "seeded"},
            "age_days": 30,
        }
    )
    again = board.delete_issue("INV-7")
    assert again["error"] == "protected"
    assert site._by_key("INV-7")["status"] != "Gone"
