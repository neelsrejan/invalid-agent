"""Visitor caps, weekly cleanup scope, and a four-week Jira walk. The site is in memory."""

from invalid_agent.artifacts.controls import go_no_go
from invalid_agent.integrations.agile import close_remaining, sync_plan, week_notes
import pytest

from invalid_agent.integrations.jira import (
    CLOSE_RESERVE,
    DAILY_CREATE_LIMIT,
    DAILY_WRITE_LIMIT,
    SESSION_WRITE_LIMIT,
    DailyWriteLedger,
    TicketBoard,
    cleanup_visitor_issues,
    main,
    session_label,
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
        session_id=kwargs.pop("session_id", "abc123"),
        **kwargs,
    )
    return board


_CLEANUP_JQL = (
    'project = INV AND labels = "inv-visitor" '
    'AND labels not in ("inv-cleaned") AND created <= -7d'
)


def test_cleanup_jql_is_scoped_to_old_visitor_issues():
    assert visitor_cleanup_jql("INV") == _CLEANUP_JQL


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
    assert report["jql"] == _CLEANUP_JQL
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


def _plant(site, key, labels, status="To Do"):
    site.issues.append(
        {
            "key": key,
            "summary": key,
            "labels": list(labels),
            "status": status,
            "type": "Task",
            "age_days": 9,
            "fields": {"labels": list(labels), "summary": key},
        }
    )


def test_a_full_daily_ledger_still_closes_this_session(monkeypatch):
    assert DAILY_WRITE_LIMIT == 600
    assert DAILY_CREATE_LIMIT == 150
    assert CLOSE_RESERVE == 120
    site = MemorySite()
    ledger = DailyWriteLedger(None, "2026-11-30", DAILY_WRITE_LIMIT)
    ledger.count = DAILY_WRITE_LIMIT
    assert ledger.allow() is False
    board = _visitor_board(monkeypatch, site, ledger=ledger, session_id="walk3")
    label = session_label(board.session_id)
    _plant(site, "INV-92", ["inv-visitor", label])
    _plant(site, "INV-93", ["inv-visitor", label])
    _plant(site, "INV-91", ["inv-visitor", "inv-session-someoneelse"])
    _plant(site, "INV-10", ["manufacturer-complaint"])
    closed = board.close_session_issues()
    assert {row["key"] for row in closed} == {"INV-92", "INV-93"}
    assert site._by_key("INV-92")["status"] == "Done"
    assert site._by_key("INV-93")["status"] == "Done"
    assert site._by_key("INV-91")["status"] == "To Do"
    assert site._by_key("INV-10")["status"] == "To Do"
    blocked = board.file_ticket(
        ticket_id="extra",
        case_id="openfda_jje",
        summary="extra",
        description="extra",
        creates_used=0,
    )
    assert blocked["action"] == "rate-limited"
    assert blocked["scope"] == "daily-writes"
    assert site._by_key("INV-91")["status"] == "To Do"
    _plant(site, "INV-94", ["inv-visitor", label])
    capped = _visitor_board(
        monkeypatch,
        site,
        ledger=ledger,
        session_id="walk3",
        session_writes=SESSION_WRITE_LIMIT,
    )
    held = capped.transition("INV-94", "Done")
    assert held["action"] == "rate-limited"
    assert held["scope"] == "session-writes"
    assert site._by_key("INV-94")["status"] == "To Do"


def test_close_session_closes_a_session_labeled_protected_issue(monkeypatch):
    site = MemorySite()
    board = _visitor_board(monkeypatch, site, session_id="seeded")
    label = session_label(board.session_id)
    _plant(site, "INV-7", ["inv-visitor", label])
    _plant(site, "INV-8", ["manufacturer-complaint"])
    closed = board.close_session_issues()
    assert [row["key"] for row in closed] == ["INV-7"]
    assert site._by_key("INV-7")["status"] == "Done"
    assert site._by_key("INV-8")["status"] == "To Do"
    refused = board.delete_issue("INV-7")
    assert refused["ok"] is False
    assert refused["error"] == "protected"
    assert any(issue["key"] == "INV-7" for issue in site.issues)


def test_a_delete_uses_the_close_reserve_and_the_session_cap_still_holds(monkeypatch):
    site = MemorySite()
    ledger = DailyWriteLedger(None, "2026-11-30", DAILY_WRITE_LIMIT)
    ledger.count = DAILY_WRITE_LIMIT - CLOSE_RESERVE
    assert ledger.allow() is False
    board = _visitor_board(monkeypatch, site, ledger=ledger, session_id="walk3")
    label = session_label(board.session_id)
    _plant(site, "INV-80", ["inv-visitor", label])
    removed = board.delete_issue("INV-80")
    assert removed["ok"] is True
    assert removed["action"] == "deleted"
    assert ledger.count == DAILY_WRITE_LIMIT - CLOSE_RESERVE
    assert all(issue["key"] != "INV-80" for issue in site.issues)
    blocked = board.file_ticket(
        ticket_id="extra",
        case_id="openfda_jje",
        summary="extra",
        description="extra",
        creates_used=0,
    )
    assert blocked["action"] == "rate-limited"
    assert blocked["scope"] == "daily-writes"
    held_board = _visitor_board(
        monkeypatch,
        site,
        ledger=ledger,
        session_id="walk3",
        session_writes=SESSION_WRITE_LIMIT,
    )
    _plant(site, "INV-81", ["inv-visitor", label])
    held = held_board.delete_issue("INV-81")
    assert held["action"] == "rate-limited"
    assert held["scope"] == "session-writes"
    assert any(issue["key"] == "INV-81" for issue in site.issues)


def test_cleanup_is_not_blocked_by_a_full_daily_ledger(monkeypatch):
    site = MemorySite()
    ledger = DailyWriteLedger(None, "2026-11-30", DAILY_WRITE_LIMIT)
    ledger.count = DAILY_WRITE_LIMIT
    board = _visitor_board(monkeypatch, site, ledger=ledger, session_id="sunday")
    label = session_label(board.session_id)
    _plant(site, "INV-80", ["inv-visitor", label])
    _plant(site, "INV-4", ["inv-visitor", label])
    report = cleanup_visitor_issues(board)
    assert report["ok"] is True
    assert report["deleted"] == ["INV-80"]
    assert "INV-4" in report["skipped"]
    assert any(issue["key"] == "INV-4" for issue in site.issues)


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


def test_a_visitor_cannot_comment_or_transition_an_owner_or_unlabeled_issue(monkeypatch):
    site = MemorySite()
    owner = _visitor_board(monkeypatch, site, owner=True)
    filed = owner.file_ticket(ticket_id="A", case_id="bad_lot", summary="A", description="A", creates_used=0)
    key = filed["key"]
    site.issues.append(
        {"key": "INV-99", "summary": "legacy", "labels": [], "status": "To Do", "type": "Task", "age_days": 40, "fields": {}}
    )
    visitor = _visitor_board(monkeypatch, site, session_writes=0)
    reused = visitor.file_ticket(ticket_id="A", case_id="bad_lot", summary="A", description="A", creates_used=0)
    assert reused["action"] == "created"
    assert reused["key"] != key
    posted = visitor.sync_step(ticket_id="A", key=key, step="note", body="Visitor note", status="Done")
    assert posted["ok"] is False
    assert posted["error"] == "visitor-scope"
    assert "inv-visitor" not in site._by_key(key)["labels"]
    assert key not in site.comments
    assert site._by_key(key)["status"] != "Done"
    moved = visitor.transition("INV-99", "Done")
    assert moved["ok"] is False
    assert site._by_key("INV-99")["status"] == "To Do"
    visitor.comment("INV-99", "hello")
    assert "INV-99" not in site.comments
    labeled = visitor.add_labels("INV-99", ["inv-visitor"])
    assert labeled["ok"] is False
    assert "inv-visitor" not in site._by_key("INV-99")["labels"]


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
    assert site._by_key(epic)["status"] != "Done"
    assert any("final-recommendation" in text for text in site.comments.get(epic, []))
    added = len(site.posts_ending("/transitions")) - before
    assert added == 1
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


def test_cleanup_keeps_seeded_keys_and_stops_when_the_bound_is_passed(monkeypatch):
    board, site = _board(monkeypatch)
    site.issues.append(
        {
            "key": "INV-7",
            "summary": "seeded",
            "labels": ["inv-visitor"],
            "status": "To Do",
            "type": "Task",
            "age_days": 30,
            "fields": {},
        }
    )
    site.issues.append(
        {
            "key": "INV-100",
            "summary": "cleaned",
            "labels": ["inv-visitor", "inv-cleaned"],
            "status": "Done",
            "type": "Task",
            "age_days": 30,
            "fields": {},
        }
    )
    for number in range(200, 203):
        site.issues.append(
            {
                "key": f"INV-{number}",
                "summary": "old visitor",
                "labels": ["inv-visitor"],
                "status": "To Do",
                "type": "Task",
                "age_days": 9,
                "fields": {},
            }
        )
    report = cleanup_visitor_issues(board, max_delete=2)
    assert report["ok"] is False
    assert report["error"] == "delete-bound"
    assert report["deleted"] == []
    assert "INV-7" not in report["matched"]
    assert "INV-100" not in report["matched"]
    assert {issue["key"] for issue in site.issues} >= {"INV-7", "INV-100", "INV-200", "INV-201", "INV-202"}


def test_search_follows_the_next_page(monkeypatch):
    class Paged(MemorySite):
        def request(self, method, path, body=None):
            if path == "/rest/api/3/search/jql":
                self.calls.append((method, path, body))
                if (body or {}).get("nextPageToken"):
                    return {"issues": [{"key": "INV-101", "fields": {"labels": ["inv-visitor"], "summary": "b"}}]}
                return {
                    "issues": [{"key": "INV-100", "fields": {"labels": ["inv-visitor"], "summary": "a"}}],
                    "nextPageToken": "p2",
                }
            return super().request(method, path, body)

    board, _site = _board(monkeypatch, Paged())
    keys = [issue["key"] for issue in board.search("project = INV")]
    assert keys == ["INV-100", "INV-101"]


def _walk_weeks(board, weeks=(1, 2, 3, 4)):
    keys: dict[str, str] = {}
    epic = ""
    results = []
    for week in weeks:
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
    return keys, epic, results


def test_two_visitors_each_finish_their_own_four_week_walk(monkeypatch):
    site = AgileSite(board=True)
    first = _visitor_board(monkeypatch, site, session_id="aaa", daily_limit=100, create_limit=50)
    second = _visitor_board(monkeypatch, site, session_id="bbb", daily_limit=100, create_limit=50)
    keys_a, epic_a, _rows = _walk_weeks(first)
    assert epic_a
    plan = build_plan(ROOT, TOP, 4)
    recommendation = (
        "Final recommendation. This is a practice investigation, not a medical decision.\n"
        + go_no_go(plan, build_risks(TOP, 4), 4)
    )
    closed_a = close_remaining(
        first,
        tasks=list(plan["tasks"]),
        keys_by_id=keys_a,
        epic_key=epic_a,
        recommendation=recommendation,
        week=4,
    )
    assert all(row.get("ok") for row in closed_a)
    for number in range(1, 11):
        assert site._by_key(keys_a[f"T{number}"])["status"] == "Done"
    assert site._by_key(epic_a)["status"] != "Done"

    keys_b, epic_b, _rows = _walk_weeks(second)
    assert epic_b
    assert epic_a != epic_b
    assert set(keys_a.values()).isdisjoint(set(keys_b.values()))
    assert site._by_key(keys_b["T10"])["status"] == "In Progress"
    assert site._by_key(epic_b)["status"] != "Done"
    site._by_key(keys_b["T1"])["status"] = "Done"
    closed_b = close_remaining(
        second,
        tasks=list(plan["tasks"]),
        keys_by_id=keys_b,
        epic_key=epic_b,
        recommendation=recommendation,
        week=4,
    )
    assert all(row.get("ok") for row in closed_b)
    for number in range(1, 11):
        assert site._by_key(keys_b[f"T{number}"])["status"] == "Done"
        assert site._by_key(keys_a[f"T{number}"])["status"] == "Done"
    assert site._by_key(epic_b)["status"] != "Done"
    assert site._by_key(epic_a)["status"] != "Done"
    assert first.session_writes < SESSION_WRITE_LIMIT
    assert second.session_writes < SESSION_WRITE_LIMIT
    assert "inv-visitor" in site._by_key(epic_a)["labels"]
    assert "inv-session-aaa" in site._by_key(epic_a)["labels"]
    assert "inv-session-bbb" in site._by_key(epic_b)["labels"]
    assert any("final-recommendation" in text for text in site.comments.get(epic_a, []))
    assert any("final-recommendation" in text for text in site.comments.get(epic_b, []))


def test_the_owner_does_not_reuse_a_visitor_ticket(monkeypatch):
    site = MemorySite()
    visitor = _visitor_board(monkeypatch, site, session_id="aaaa1111")
    theirs = visitor.file_ticket(ticket_id="W1-roche", case_id="openfda_jje", summary="s", description="d", creates_used=0)
    owner = _visitor_board(monkeypatch, site, owner=True)
    mine = owner.file_ticket(ticket_id="W1-roche", case_id="openfda_jje", summary="s", description="d", creates_used=0)
    assert mine["action"] == "created"
    assert mine["key"] != theirs["key"]
    assert "inv-visitor" not in site._by_key(mine["key"])["labels"]
    again = owner.file_ticket(ticket_id="W1-roche", case_id="openfda_jje", summary="s", description="d", creates_used=0)
    assert again["action"] == "reused"
    assert again["key"] == mine["key"]


def test_aborted_cleanup_exits_with_status_1(monkeypatch, capsys):
    monkeypatch.setattr(
        "invalid_agent.integrations.jira.cleanup_visitor_issues",
        lambda _board: {"ok": False, "error": "delete-bound", "action": "aborted"},
    )
    monkeypatch.setattr("invalid_agent.config.load_settings", lambda: _settings(monkeypatch))
    with pytest.raises(SystemExit) as raised:
        main(["cleanup"])
    assert raised.value.code == 1
    assert "delete-bound" in capsys.readouterr().out


def test_an_empty_session_id_is_not_a_shared_label(monkeypatch):
    site = MemorySite()
    first = _visitor_board(monkeypatch, site, session_id="")
    second = _visitor_board(monkeypatch, site, session_id="")
    assert session_label("") == ""
    assert first.session_id and second.session_id
    assert first.session_id != second.session_id
    assert session_label(first.session_id) != "inv-session-session"
    filed = first.file_ticket(ticket_id="W1-roche", case_id="openfda_jje", summary="s", description="d", creates_used=0)
    labels = site._by_key(filed["key"])["labels"]
    assert "inv-visitor" in labels
    assert session_label(first.session_id) in labels
    assert "inv-session-session" not in labels


def test_resolve_closes_a_session_issue_that_is_not_on_the_plan(monkeypatch):
    site = MemorySite()
    board = _visitor_board(monkeypatch, site, session_id="cccc2222")
    board.file_ticket(ticket_id="W3-extra", case_id="openfda_jje", summary="s", description="d", creates_used=0)
    label = session_label(board.session_id)
    site.issues.append(
        {
            "key": "INV-55",
            "summary": "side effect",
            "labels": ["inv-visitor", label],
            "status": "To Do",
            "type": "Task",
            "fields": {"labels": ["inv-visitor", label], "summary": "side effect"},
        }
    )
    closed = board.close_session_issues()
    moved = [row for row in closed if row.get("key") == "INV-55"]
    assert len(moved) == 1
    assert moved[0].get("url", "").endswith("/browse/INV-55")
    assert "ticket_id" not in moved[0]
    assert site._by_key("INV-55")["status"] == "Done"
    again = board.close_session_issues()
    assert all(row.get("key") != "INV-55" for row in again)


def test_plan_sync_labels_the_session_and_resolve_closes_those_issues(monkeypatch):
    """A visitor plan task carries the session label, and resolve moves it to Done."""
    from test_agile import AgileSite

    class HighSite(AgileSite):
        def __init__(self) -> None:
            super().__init__()
            self._n = 79

    site = HighSite()
    board = _visitor_board(monkeypatch, site, session_id="plan80")
    plan = build_plan(ROOT, TOP, 3)
    tasks = [task for task in plan["tasks"] if task["id"] in {"T9", "T10"}]
    assert tasks[0]["status"] == "In Progress"
    assert tasks[1]["status"] == "To Do"
    sync_plan(
        board,
        case_id="openfda_jje",
        tasks=tasks,
        week=3,
        review="review",
        retro="retro",
        creates_used=0,
    )
    label = session_label(board.session_id)
    created = [issue for issue in site.issues if issue["key"] not in {f"INV-{n}" for n in range(1, 40)}]
    assert created
    assert all(int(issue["key"].split("-")[1]) >= 80 for issue in created)
    for issue in created:
        assert "inv-visitor" in issue["labels"], issue["key"]
        assert label in issue["labels"], issue["key"]
    in_progress = [issue for issue in created if issue["status"] == "In Progress"]
    assert in_progress, "the week-3 plan task should be transitioned before resolve"
    closed = board.close_session_issues()
    closed_keys = {str(row.get("key") or "") for row in closed}
    tasks = [issue for issue in created if issue.get("type") != "Epic"]
    epics = [issue for issue in created if issue.get("type") == "Epic"]
    assert tasks and epics
    for issue in tasks:
        assert site._by_key(issue["key"])["status"] == "Done"
        assert issue["key"] in closed_keys
    for issue in epics:
        assert site._by_key(issue["key"])["status"] != "Done"
        assert issue["key"] not in closed_keys


def test_a_done_transition_retries_after_the_in_progress_hop(monkeypatch):
    class HideDoneOnce(MemorySite):
        def __init__(self) -> None:
            super().__init__()
            self.strict_done = True
            self._hide = 0

        def request(self, method, path, body=None):
            response = super().request(method, path, body)
            if method == "POST" and str(path).endswith("/transitions"):
                key = self._key(path)
                if self._by_key(key)["status"] == "In Progress":
                    self._hide = 1
            return response

        def _transitions(self, key):
            options = super()._transitions(key)
            if self._hide and self._by_key(key)["status"] == "In Progress":
                self._hide = 0
                return [option for option in options if option["to"]["name"] != "Done"]
            return options

    site = HideDoneOnce()
    board = _visitor_board(monkeypatch, site, session_id="hop80")
    label = session_label(board.session_id)
    site.issues.append(
        {
            "key": "INV-80",
            "summary": "plan task",
            "labels": ["inv-visitor", label, "inv-plan"],
            "status": "To Do",
            "type": "Task",
            "fields": {"labels": ["inv-visitor", label]},
        }
    )
    moved = board.transition("INV-80", "Done")
    assert moved.get("action") == "transitioned"
    assert moved.get("to") == "Done"
    assert site._by_key("INV-80")["status"] == "Done"


def test_resolve_closes_this_sessions_keys_and_leaves_a_foreign_key(monkeypatch):
    site = MemorySite()
    board = _visitor_board(monkeypatch, site, session_id="walk4")
    label = session_label(board.session_id)
    _plant(site, "INV-112", ["inv-visitor", "inv-session-older", "inv-ticket-plan-T1-openfda_jje"])
    _plant(site, "INV-122", ["inv-visitor"])
    _plant(site, "INV-127", ["inv-visitor", label])
    _plant(site, "INV-128", ["inv-visitor", label])
    _plant(site, "INV-129", ["inv-visitor", label])
    real_search = board.search

    def search(jql):
        rows = real_search(jql)
        rows.append({"key": "INV-112", "fields": {}})
        rows.append({"key": "INV-122", "fields": {"labels": ["inv-visitor"]}})
        return rows

    board.search = search
    real_transition = board.transition

    def transition(key, status):
        if key == "INV-129":
            return {"ok": False, "action": "error", "key": key, "error": "down"}
        return real_transition(key, status)

    board.transition = transition
    closed = board.close_session_issues(also_keys=["INV-127", "INV-128", "INV-129", "INV-112"])
    done = {row["key"] for row in closed if row.get("action") == "transitioned"}
    still = {row["key"] for row in closed if row.get("action") == "still-open"}
    assert done == {"INV-127", "INV-128"}
    assert still == {"INV-129"}
    assert site._by_key("INV-112")["status"] == "To Do"
    assert site._by_key("INV-122")["status"] == "To Do"
    assert site._by_key("INV-127")["status"] == "Done"
    assert site._by_key("INV-128")["status"] == "Done"
    assert site._by_key("INV-129")["status"] == "To Do"


def test_resolve_does_not_close_an_epic_that_was_only_commented(monkeypatch):
    """The epic is created with the first ticket and then only commented on."""
    site = MemorySite()
    board = _visitor_board(monkeypatch, site, session_id="epic4")
    filed = board.file_ticket(
        ticket_id="W1-roche",
        case_id="openfda_jje",
        summary="Roche",
        description="d",
        creates_used=0,
    )
    epic = next(issue for issue in site.issues if issue["type"] == "Epic")
    task = str(filed["key"])
    assert epic["key"] != task
    noted = board.sync_step(
        ticket_id="plan-week-4",
        key=epic["key"],
        step="final-recommendation",
        body="Recommendation",
        status="",
    )
    assert str(noted.get("action") or "").startswith("commented")
    closed = board.close_session_issues(also_keys=[task, epic["key"]])
    closed_keys = {str(row.get("key") or "") for row in closed if row.get("ok")}
    assert task in closed_keys
    assert epic["key"] not in closed_keys
    assert site._by_key(task)["status"] == "Done"
    assert site._by_key(epic["key"])["status"] != "Done"


def test_a_second_plan_sync_does_not_count_tickets_already_done(monkeypatch):
    from app.streamlit_app import _notice_from_results

    site = MemorySite()
    board = _visitor_board(monkeypatch, site, session_id="twice")
    first = build_plan(ROOT, TOP, 1)
    sync_plan(
        board,
        case_id="bad_lot",
        tasks=list(first["tasks"]),
        week=1,
        review="review",
        retro="retro",
        creates_used=0,
    )
    later = build_plan(ROOT, TOP, 4)
    notes = week_notes(later, build_risks(TOP, 4), 4)
    results = sync_plan(
        board,
        case_id="bad_lot",
        tasks=list(later["tasks"]),
        week=4,
        review=notes["review"],
        retro=notes["retro"],
        creates_used=0,
    )
    early = {
        str(row.get("key") or "")
        for row in results
        if str(row.get("ticket_id") or "") in {"plan-T1", "plan-T2", "plan-T3"} and row.get("to") == "Done"
    }
    assert early == set()
    notice, _links = _notice_from_results(results, purpose="plan")
    t1 = next(issue["key"] for issue in site.issues if str(issue["summary"]).startswith("T1 "))
    if notice.startswith("Moved"):
        assert t1 not in notice.split(".", 1)[0]


def test_a_skipped_plan_move_keeps_the_previous_status():
    from app.streamlit_app import _plan_statuses_from_results

    statuses = _plan_statuses_from_results(
        [
            {"ok": True, "action": "reused", "ticket_id": "plan-T1", "key": "INV-1"},
            {"ok": True, "action": "skipped", "ticket_id": "plan-T1", "key": "INV-1"},
        ],
        {"T1": "Done"},
        {"T1": "Done"},
    )
    assert statuses["T1"] == "Done"


def test_plan_sync_records_to_do_for_tasks_that_were_not_moved(monkeypatch):
    """A task left To Do still has a status, so the burndown can use Jira."""
    from app.streamlit_app import _plan_statuses_from_results
    from invalid_agent.integrations.agile import burndown_from_statuses, burndown_rows, burndown_title, overlay_jira

    site = MemorySite()
    board = _visitor_board(monkeypatch, site, session_id="burndown2")
    plan = build_plan(ROOT, TOP, 2)
    notes = week_notes(plan, build_risks(TOP, 2), 2)
    results = sync_plan(
        board,
        case_id="bad_lot",
        tasks=list(plan["tasks"]),
        week=2,
        review=notes["review"],
        retro=notes["retro"],
        creates_used=0,
    )
    planned = {str(task["id"]): str(task["status"]) for task in plan["tasks"]}
    statuses = _plan_statuses_from_results(results, planned)
    assert statuses["T8"] == "To Do"
    assert statuses["T9"] == "To Do"
    assert statuses["T10"] == "To Do"
    assert statuses["T6"] == "In Progress"
    assert statuses["T1"] == "Done"
    row = burndown_from_statuses(plan, statuses, 2)
    assert row is not None
    assert row["source"] == "jira"
    titled = burndown_title(overlay_jira(burndown_rows([(2, plan)]), row))
    assert titled == "plan; week 2 from Jira"
    # The old loop, which kept only a returned target status, drops T8-T10.
    moved_only = {
        str(result.get("ticket_id") or "").removeprefix("plan-"): str(result.get("to") or "")
        for result in results
        if str(result.get("ticket_id") or "").count("-") == 1 and result.get("to")
    }
    assert burndown_from_statuses(plan, moved_only, 2) is None


def test_a_capped_resolve_keeps_the_session_cap_on_keys_still_open(monkeypatch):
    from app.streamlit_app import _notice_from_results

    site = MemorySite()
    board = _visitor_board(monkeypatch, site, session_id="cap4")
    label = session_label(board.session_id)
    _plant(site, "INV-201", ["inv-visitor", label])
    _plant(site, "INV-202", ["inv-visitor", label])

    def capped(key, status):
        del status
        return {
            "ok": False,
            "action": "rate-limited",
            "key": key,
            "scope": "session-writes",
            "limit": 120,
            "error": "RateLimit",
        }

    board.transition = capped
    closed = board.close_session_issues(also_keys=["INV-201", "INV-202"])
    assert {row["key"] for row in closed} == {"INV-201", "INV-202"}
    assert all(row["action"] == "still-open" for row in closed)
    assert all(row["scope"] == "session-writes" and row["limit"] == 120 for row in closed)
    notice, _links = _notice_from_results(closed)
    assert "2 still open" in notice
    assert "reached its Jira updates" in notice
    assert "Jira was not updated" not in notice

    mixed = MemorySite()
    board = _visitor_board(monkeypatch, mixed, session_id="cap4b")
    label = session_label(board.session_id)
    _plant(mixed, "INV-201", ["inv-visitor", label])
    _plant(mixed, "INV-202", ["inv-visitor", label])
    real = board.transition

    def one_capped(key, status):
        if key == "INV-202":
            return capped(key, status)
        return real(key, status)

    board.transition = one_capped
    closed = board.close_session_issues(also_keys=["INV-201", "INV-202"])
    notice, _links = _notice_from_results(closed)
    assert notice.startswith("1 ticket is Done: INV-201.")
    assert "1 still open" in notice
    assert "reached its Jira updates" in notice
    held = next(row for row in closed if row["key"] == "INV-202")
    assert held["action"] == "still-open"
    assert held["scope"] == "session-writes"
    assert held["limit"] == 120
    assert mixed._by_key("INV-201")["status"] == "Done"
    assert mixed._by_key("INV-202")["status"] == "To Do"


def test_plan_sync_does_not_close_an_open_plan_item(monkeypatch):
    from app.streamlit_app import _notice_from_results

    site = MemorySite()
    board = _visitor_board(monkeypatch, site, session_id="planopen")
    plan = build_plan(ROOT, TOP, 2)
    notes = week_notes(plan, build_risks(TOP, 2), 2)
    results = sync_plan(
        board,
        case_id="bad_lot",
        tasks=list(plan["tasks"]),
        week=2,
        review=notes["review"],
        retro=notes["retro"],
        creates_used=0,
    )
    by_task = {}
    for result in results:
        ticket_id = str(result.get("ticket_id") or "")
        if ticket_id.startswith("plan-") and ticket_id.count("-") == 1 and result.get("key"):
            by_task[ticket_id.removeprefix("plan-")] = result
    for task in plan["tasks"]:
        filed = by_task[task["id"]]
        status = site._by_key(filed["key"])["status"]
        if task["status"] == "Done":
            assert status == "Done"
        else:
            assert status != "Done"
    notice, _links = _notice_from_results(results, ["This Jira site has no sprint, so the chart stays on the plan."], purpose="plan")
    assert notice.startswith("5 plan tasks are Done because the story had already finished them.")
    assert "Closed " not in notice
    assert ". This Jira site has no sprint" in notice


def test_a_prior_session_ticket_is_not_reused(monkeypatch):
    site = MemorySite()
    older = _visitor_board(monkeypatch, site, session_id="older1")
    filed = older.file_ticket(ticket_id="plan-T1", case_id="bad_lot", summary="T1", description="d", creates_used=0)
    assert filed["action"] == "created"
    newer = _visitor_board(monkeypatch, site, session_id="newer2")
    again = newer.file_ticket(ticket_id="plan-T1", case_id="bad_lot", summary="T1", description="d", creates_used=0)
    assert again["action"] == "created"
    assert again["key"] != filed["key"]
    closed = newer.close_session_issues()
    closed_keys = {row["key"] for row in closed}
    assert filed["key"] not in closed_keys
    assert site._by_key(filed["key"])["status"] != "Done"
    assert site._by_key(again["key"])["status"] == "Done"
