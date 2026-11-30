"""Visitor caps, weekly cleanup scope, and a four-week Jira walk. The site is in memory."""

from invalid_agent.artifacts.controls import go_no_go
from invalid_agent.integrations.agile import close_remaining, sync_plan, week_notes
from invalid_agent.integrations.jira import (
    TicketBoard,
    cleanup_visitor_issues,
    main,
    visitor_cleanup_jql,
)
from invalid_agent.nodes.planner import build_plan, build_risks
from invalid_agent.sim.generate import load_scenario
from test_agile import AgileSite
from test_jira_board import MemorySite, _board, _settings

ROOT = load_scenario(__import__("pathlib").Path(__file__).resolve().parents[1] / "scenarios" / "bad_lot.yaml")
TOP = {"cause": "no_single_cause", "level": "company"}


def _visitor_board(monkeypatch, site, **kwargs):
    clear = kwargs.pop("owner", False)
    board = TicketBoard(
        _settings(monkeypatch),
        transport=site,
        owner=clear,
        visitor=not clear,
        session_id="abc123",
        **kwargs,
    )
    return board


def test_cleanup_jql_is_scoped_to_old_visitor_issues():
    assert visitor_cleanup_jql("INV") == "project = INV AND labels = inv-visitor AND created <= -7d"


def test_cleanup_does_not_delete_an_owner_issue_or_a_young_visitor(monkeypatch):
    board, site = _board(monkeypatch)
    site.issues.extend(
        [
            {"key": "INV-OLD", "summary": "old visitor", "labels": ["inv-visitor"], "status": "To Do", "type": "Task", "age_days": 8, "fields": {}},
            {"key": "INV-NEW", "summary": "young visitor", "labels": ["inv-visitor"], "status": "To Do", "type": "Task", "age_days": 1, "fields": {}},
            {"key": "INV-OWN", "summary": "old owner", "labels": ["manufacturer-complaint"], "status": "Done", "type": "Task", "age_days": 30, "fields": {}},
        ]
    )
    report = cleanup_visitor_issues(board, dry_run=True)
    assert report["jql"] == "project = INV AND labels = inv-visitor AND created <= -7d"
    assert report["matched"] == ["INV-OLD"]
    assert "INV-OWN" not in report["matched"]
    assert "INV-NEW" not in report["matched"]
    assert {issue["key"] for issue in site.issues} >= {"INV-OLD", "INV-NEW", "INV-OWN"}


def test_a_leaked_non_visitor_is_not_deleted(monkeypatch):
    class Leaky(MemorySite):
        def request(self, method, path, body=None):
            if path == "/rest/api/3/search/jql":
                self.calls.append((method, path, body))
                return {
                    "issues": [
                        {"key": "INV-OLD", "fields": {"labels": ["inv-visitor"]}},
                        {"key": "INV-OWN", "fields": {"labels": ["manufacturer-complaint"]}},
                    ]
                }
            return super().request(method, path, body)

    site = Leaky()
    site.issues.extend(
        [
            {"key": "INV-OLD", "summary": "old", "labels": ["inv-visitor"], "status": "To Do", "type": "Task", "fields": {}},
            {"key": "INV-OWN", "summary": "owner", "labels": ["manufacturer-complaint"], "status": "To Do", "type": "Task", "fields": {}},
        ]
    )
    board, _site = _board(monkeypatch, site)
    report = cleanup_visitor_issues(board)
    assert report["deleted"] == ["INV-OLD"]
    assert "INV-OWN" not in report["deleted"]
    assert any(issue["key"] == "INV-OWN" for issue in site.issues)
    assert all(issue["key"] != "INV-OLD" for issue in site.issues)


def test_delete_denied_closes_the_visitor_issue_instead(monkeypatch):
    board, site = _board(monkeypatch)
    site.deny_delete = True
    site.issues.append(
        {"key": "INV-OLD", "summary": "old", "labels": ["inv-visitor"], "status": "To Do", "type": "Task", "age_days": 9, "fields": {}}
    )
    report = cleanup_visitor_issues(board)
    assert report["deleted"] == []
    assert report["closed"] == ["INV-OLD"]
    issue = site._by_key("INV-OLD")
    assert issue["status"] == "Done"
    assert "inv-cleaned" in issue["labels"]
    assert "inv-visitor" in issue["labels"]


def test_session_write_cap_stops_a_visitor_and_not_an_owner(monkeypatch):
    site = MemorySite()
    visitor = _visitor_board(monkeypatch, site, session_write_limit=2)
    first = visitor.file_ticket(ticket_id="A", case_id="bad_lot", summary="A", description="A", creates_used=0)
    assert first["ok"] is True
    second = visitor.file_ticket(ticket_id="B", case_id="bad_lot", summary="B", description="B", creates_used=0)
    assert second["action"] == "rate-limited"
    assert second["scope"] == "session-writes"
    owner = _visitor_board(monkeypatch, site, owner=True, session_write_limit=1)
    third = owner.file_ticket(ticket_id="C", case_id="bad_lot", summary="C", description="C", creates_used=0)
    assert third["ok"] is True
    assert third["action"] == "created"


def test_a_visitor_comment_does_not_label_an_owner_issue(monkeypatch):
    site = MemorySite()
    owner = _visitor_board(monkeypatch, site, owner=True)
    filed = owner.file_ticket(ticket_id="A", case_id="bad_lot", summary="A", description="A", creates_used=0)
    key = filed["key"]
    visitor = _visitor_board(monkeypatch, site, session_writes=0)
    posted = visitor.sync_step(ticket_id="A", key=key, step="note", body="Visitor note", status="")
    assert posted["ok"] is True
    assert "inv-visitor" not in site._by_key(key)["labels"]
    assert "[inv-visitor:inv-session-abc123]" in site.comments[key][-1]


def test_four_weeks_finish_the_plan_and_do_not_move_done_backward(monkeypatch):
    site = AgileSite(board=True)
    board, _site = _board(monkeypatch, site)
    board.owner = True
    keys: dict[str, str] = {}
    epic = ""
    for week in (1, 2, 3, 4):
        plan = build_plan(ROOT, TOP, week)
        risks = build_risks(TOP, week)
        notes = week_notes(plan, risks, week)
        results = sync_plan(
            board,
            case_id="bad_lot",
            tasks=list(plan["tasks"]),
            week=week,
            review=notes["review"],
            retro=notes["retro"],
            creates_used=0,
        )
        assert all(row.get("ok") for row in results), results
        for row in results:
            ticket_id = str(row.get("ticket_id") or "")
            if ticket_id.startswith("plan-") and ticket_id.count("-") == 1:
                keys[ticket_id.removeprefix("plan-")] = str(row["key"])
            epic = epic or str(row.get("epic_key") or "")
    assert epic
    plan = build_plan(ROOT, TOP, 4)
    t10 = site._by_key(keys["T10"])
    assert t10["status"] == "In Progress"
    t1 = site._by_key(keys["T1"])
    t1["status"] = "Done"
    before = len(site.posts_ending("/transitions"))
    recommendation = "Final recommendation. This is a practice investigation, not a medical decision.\n" + go_no_go(plan, build_risks(TOP, 4), 4)
    closed = close_remaining(
        board,
        tasks=list(plan["tasks"]),
        keys_by_id=keys,
        epic_key=epic,
        recommendation=recommendation,
        week=4,
    )
    assert all(row.get("ok") for row in closed)
    for number in range(1, 11):
        assert site._by_key(keys[f"T{number}"])["status"] == "Done"
    assert site._by_key(epic)["status"] == "Done"
    assert any("final-recommendation" in text for text in site.comments.get(epic, []))
    added = len(site.posts_ending("/transitions")) - before
    assert added == 2
    again = close_remaining(
        board,
        tasks=list(plan["tasks"]),
        keys_by_id=keys,
        epic_key=epic,
        recommendation=recommendation,
        week=4,
    )
    assert {row.get("action") for row in again} <= {"already", "skipped"}
    assert len(site.posts_ending("/transitions")) == before + added
    posts = len(site.posts_ending("/transitions"))
    refused = board.transition(keys["T1"], "To Do")
    assert refused["action"] == "skipped"
    assert site._by_key(keys["T1"])["status"] == "Done"
    assert len(site.posts_ending("/transitions")) == posts


def test_cleanup_command_skips_when_jira_is_off(monkeypatch, capsys):
    from types import SimpleNamespace

    monkeypatch.setattr(
        "invalid_agent.config.load_settings",
        lambda: SimpleNamespace(jira_enabled=False),
    )
    main(["cleanup"])
    assert "skipped" in capsys.readouterr().out
