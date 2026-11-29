"""Plan points, Gherkin, sprint probe, and burndown. The site is in memory."""

from invalid_agent.integrations.agile import (
    SPRINT_NAME,
    burndown_csv,
    burndown_from_statuses,
    burndown_png,
    burndown_rows,
    burndown_title,
    gherkin_for_task,
    overlay_jira,
    story_points,
    sync_plan,
    visible_statuses,
    week_notes,
)
from invalid_agent.integrations.jira import clear_board_caches, review_marker
from invalid_agent.nodes.planner import build_plan, build_risks
from invalid_agent.sim.generate import load_scenario
from test_jira_board import MemorySite, _board

ROOT_SCENARIO = load_scenario(__import__("pathlib").Path(__file__).resolve().parents[1] / "scenarios" / "bad_lot.yaml")


class AgileSite(MemorySite):
    def __init__(self, *, story_field: bool = False, board: bool = False, refuse: bool = False) -> None:
        super().__init__()
        self.story_field = story_field
        self.board = board
        self.refuse = refuse
        self.properties: dict[str, dict] = {}
        self.sprints: list[dict] = []
        self.sprint_issues: dict[int, list[str]] = {}
        self.points: dict[str, int] = {}
        self._sprint_n = 0

    def request(self, method, path, body=None):
        if self.refuse and path.startswith("/rest/agile/"):
            self.calls.append((method, path, body))
            raise RuntimeError("404 no agile board")
        if path == "/rest/api/3/field":
            self.calls.append((method, path, body))
            rows = [
                {"id": "customfield_10011", "name": "Epic Name"},
                {"id": "customfield_10014", "name": "Epic Link"},
            ]
            if self.story_field:
                rows.append({"id": "customfield_10016", "name": "Story Points"})
            return rows
        if path.startswith("/rest/agile/"):
            return self._agile(method, path, body)
        if "/properties/" in path:
            return self._property(method, path, body)
        if method == "GET" and "fields=customfield_" in path:
            self.calls.append((method, path, body))
            key = path.split("/")[5].split("?")[0]
            field = path.split("fields=", 1)[1]
            return {"key": key, "fields": {field: self.points.get(key)}}
        if method == "PUT" and isinstance(body, dict) and "fields" in body:
            self.calls.append((method, path, body))
            key = path.split("/")[5].split("?")[0]
            for _field, value in body["fields"].items():
                self.points[key] = int(value)
            return {}
        return super().request(method, path, body)

    def _property(self, method, path, body):
        self.calls.append((method, path, body))
        key = path.split("/")[5]
        if method == "GET":
            if key not in self.properties:
                raise RuntimeError("404 missing property")
            return {"key": "inv-points", "value": self.properties[key]}
        self.properties[key] = body or {}
        return {}

    def _agile(self, method, path, body):
        self.calls.append((method, path, body))
        if path.startswith("/rest/agile/1.0/board?"):
            if not self.board:
                return {"values": []}
            return {"values": [{"id": 7, "name": "INV board"}]}
        if path.split("?")[0] == "/rest/agile/1.0/board/7/sprint" and method == "GET":
            return {"values": list(self.sprints)}
        if path == "/rest/agile/1.0/sprint" and method == "POST":
            self._sprint_n += 1
            sprint = {"id": self._sprint_n, "name": (body or {}).get("name"), "state": "future"}
            self.sprints.append(sprint)
            self.sprint_issues[self._sprint_n] = []
            return sprint
        if path.startswith("/rest/agile/1.0/sprint/") and path.endswith("/issue") and method == "GET":
            sprint_id = int(path.split("/")[5])
            return {"issues": [{"key": key} for key in self.sprint_issues.get(sprint_id, [])]}
        if path.startswith("/rest/agile/1.0/sprint/") and path.endswith("/issue") and method == "POST":
            sprint_id = int(path.split("/")[5])
            self.sprint_issues.setdefault(sprint_id, []).extend((body or {}).get("issues") or [])
            return {}
        raise AssertionError(f"unexpected agile {method} {path}")


def _bad_lot(week: int):
    top = {"cause": "bad_reagent_lot", "level": "L-4419"}
    return build_plan(ROOT_SCENARIO, top, week=week), build_risks(top, week)


def _history(through: int):
    return [(week, _bad_lot(week)[0]) for week in range(0, through + 1)]


def test_burndown_matches_the_hand_checked_plan_points():
    rows = burndown_rows(_history(4))
    by_week = {row["week"]: row for row in rows}
    assert by_week[0]["total_points"] == 36
    assert by_week[0]["remaining_points"] == 36
    assert by_week[0]["source"] == "plan"
    assert by_week[1]["remaining_points"] == 26
    assert by_week[1]["total_points"] == 36
    assert by_week[4]["total_points"] == 41
    assert by_week[4]["remaining_points"] == 2
    assert [by_week[week]["completed_points"] for week in range(5)] == [0, 10, 8, 9, 12]
    assert [by_week[week]["ideal_points"] for week in range(5)] == [36, 27, 18, 9, 0]
    text = burndown_csv(rows)
    assert "source" in text.splitlines()[0]
    assert "plan" in text
    assert burndown_png(rows).startswith(b"\x89PNG")
    early, _risks = _bad_lot(1)
    assert "T12" not in week_notes(early, _risks, 1)["review"]
    assert "T12" not in week_notes(early, _risks, 1)["retro"]
    assert "R5" not in week_notes(early, _risks, 1)["retro"]
    assert "Action: finish T4 before the next week." in week_notes(early, _risks, 1)["review"]
    first_task = next(task for task in early["tasks"] if task["id"] == "T1")
    assert gherkin_for_task(first_task, early["tasks"]) == (
        "Given no earlier task is Done\n"
        "When QA completes Confirm rate, interval, and strata\n"
        "Then T1 is Done and T2, T3, T4, T9 are unblocked\n"
    )
    assert burndown_title(rows) == "plan"
    later, later_risks = _bad_lot(4)
    statuses = {task["id"]: "Done" for task in later["tasks"]}
    statuses["T10"] = "In Progress"
    jira_row = burndown_from_statuses(later, statuses, 4)
    assert jira_row["source"] == "jira"
    assert jira_row["remaining_points"] == story_points(next(task for task in later["tasks"] if task["id"] == "T10"))
    mixed = overlay_jira(rows, jira_row)
    assert mixed[-1]["source"] == "jira"
    assert mixed[-1]["completed_points"] == 12
    assert burndown_title(mixed) == "plan; week 4 from Jira"
    assert burndown_png(mixed).startswith(b"\x89PNG")
    assert burndown_from_statuses(later, {"T1": "Done"}, 4) is None


def test_points_fall_back_to_a_property_and_a_second_sync_is_quiet(monkeypatch):
    site = AgileSite()
    board, _site = _board(monkeypatch, site)
    plan, risks = _bad_lot(1)
    notes = week_notes(plan, risks, 1)
    first = sync_plan(
        board,
        case_id="bad_lot",
        tasks=plan["tasks"],
        week=1,
        review=notes["review"],
        retro=notes["retro"],
        creates_used=0,
    )
    assert all(result.get("ok") for result in first)
    summaries = [issue["summary"] for issue in site.issues]
    assert not any("T12" in summary for summary in summaries)
    assert any(summary.startswith("T1 ") for summary in summaries)
    task_issue = next(issue for issue in site.issues if issue["summary"].startswith("T1 "))
    assert site.properties[task_issue["key"]] == {"points": 3}
    assert "points-3" in task_issue["labels"]
    comments = "\n".join(site.comments[task_issue["key"]])
    for line in (
        "Given no earlier task is Done",
        "When QA completes Confirm rate, interval, and strata",
        "Then T1 is Done and T2, T3, T4, T9 are unblocked",
    ):
        assert line in comments
    assert review_marker("plan-T1", "gherkin") in comments
    epic = next(issue for issue in site.issues if issue["type"] == "Epic")
    epic_comments = "\n".join(site.comments[epic["key"]])
    assert review_marker("plan-week-1", "review-w1") in epic_comments
    assert review_marker("plan-week-1", "retro-w1") in epic_comments
    assert "Action: finish T4 before the next week." in epic_comments
    assert "Action: re-read R1 before adding a task." in epic_comments
    assert review_marker("plan-week-1", "review-w1") not in comments
    assert not any(call[1] == "/rest/agile/1.0/sprint" for call in site.calls)
    creates = len(site.posts("/rest/api/3/issue"))
    comments_before = sum(len(rows) for rows in site.comments.values())
    transitions_before = len(site.posts_ending("/transitions"))
    second = sync_plan(
        board,
        case_id="bad_lot",
        tasks=plan["tasks"],
        week=1,
        review=notes["review"],
        retro=notes["retro"],
        creates_used=0,
    )
    assert all(result.get("ok") for result in second)
    assert len(site.posts("/rest/api/3/issue")) == creates
    assert sum(len(rows) for rows in site.comments.values()) == comments_before
    assert len(site.posts_ending("/transitions")) == transitions_before
    assert sum(int(result.get("creates") or 0) for result in second) == 0
    by_id = {issue["summary"].split(" ", 1)[0]: issue for issue in site.issues if issue["type"] != "Epic"}
    assert by_id["T1"]["status"] == "Done"
    assert by_id["T4"]["status"] == "In Progress"
    assert by_id["T6"]["status"] == "To Do"
    later_plan, later_risks = _bad_lot(2)
    later_notes = week_notes(later_plan, later_risks, 2)
    moved = len(site.posts_ending("/transitions"))
    sync_plan(
        board,
        case_id="bad_lot",
        tasks=later_plan["tasks"],
        week=2,
        review=later_notes["review"],
        retro=later_notes["retro"],
        creates_used=0,
    )
    assert by_id["T4"]["status"] == "Done"
    assert len(site.posts_ending("/transitions")) > moved
    held = len(site.posts_ending("/transitions"))
    sync_plan(
        board,
        case_id="bad_lot",
        tasks=later_plan["tasks"],
        week=2,
        review=later_notes["review"],
        retro=later_notes["retro"],
        creates_used=0,
    )
    assert len(site.posts_ending("/transitions")) == held


def test_story_points_field_is_used_when_the_site_has_it(monkeypatch):
    clear_board_caches()
    site = AgileSite(story_field=True)
    board, _site = _board(monkeypatch, site)
    task = {
        "id": "T1",
        "name": "Confirm the rate",
        "owner": "QA",
        "start": "2025-01-01",
        "end": "2025-01-04",
        "depends_on": [],
        "sim_week": 0,
        "status": "To Do",
    }
    sync_plan(
        board,
        case_id="case",
        tasks=[task],
        week=1,
        review="review",
        retro="retro",
        creates_used=0,
    )
    task_issue = next(issue for issue in site.issues if issue["summary"].startswith("T1 "))
    assert site.points[task_issue["key"]] == 3
    assert "points-3" not in task_issue["labels"]
    assert not any("/properties/" in call[1] for call in site.calls)
    board.ensure_points(task_issue["key"], 3)
    site.points[task_issue["key"]] = 3.0
    board.ensure_points(task_issue["key"], 3)
    assert sum(1 for call in site.calls if call[0] == "PUT" and call[1] == f"/rest/api/3/issue/{task_issue['key']}") == 1
    assert visible_statuses({"T1": "To Do", "T12": "To Do"}, {"T1": 0, "T12": 3}, 1) == {"T1": "To Do"}


def test_a_field_the_screen_rejects_falls_back_to_the_property(monkeypatch):
    class RefuseField(AgileSite):
        def request(self, method, path, body=None):
            if method == "PUT" and isinstance(body, dict) and "fields" in body:
                self.calls.append((method, path, body))
                raise RuntimeError("field not on screen")
            return super().request(method, path, body)

    clear_board_caches()
    site = RefuseField(story_field=True)
    board, _site = _board(monkeypatch, site)
    task = {
        "id": "T1",
        "name": "Confirm the rate",
        "owner": "QA",
        "start": "2025-01-01",
        "end": "2025-01-04",
        "depends_on": [],
        "sim_week": 0,
        "status": "To Do",
    }
    sync_plan(board, case_id="case", tasks=[task], week=1, review="r", retro="r", creates_used=0)
    task_issue = next(issue for issue in site.issues if issue["summary"].startswith("T1 "))
    assert site.properties[task_issue["key"]] == {"points": 3}
    assert "points-3" in task_issue["labels"]


def test_a_closed_sprint_is_not_reused(monkeypatch):
    clear_board_caches()
    site = AgileSite(board=True)
    site.sprints.append({"id": 9, "name": SPRINT_NAME, "state": "closed"})
    board, _site = _board(monkeypatch, site)
    task = {
        "id": "T1",
        "name": "Confirm the rate",
        "owner": "QA",
        "start": "2025-01-01",
        "end": "2025-01-04",
        "depends_on": [],
        "sim_week": 0,
        "status": "To Do",
    }
    result = sync_plan(board, case_id="case", tasks=[task], week=1, review="r", retro="r", creates_used=0)
    assert result[-1]["sprint_id"] != 9
    assert site.sprints[-1]["state"] == "future"


def test_stale_points_labels_are_removed(monkeypatch):
    clear_board_caches()
    site = AgileSite()
    board, _site = _board(monkeypatch, site)
    task = {
        "id": "T1",
        "name": "Confirm the rate",
        "owner": "QA",
        "start": "2025-01-01",
        "end": "2025-01-04",
        "depends_on": [],
        "sim_week": 0,
        "status": "To Do",
    }
    sync_plan(board, case_id="case", tasks=[task], week=1, review="r", retro="r", creates_used=0)
    task_issue = next(issue for issue in site.issues if issue["summary"].startswith("T1 "))
    task_issue["labels"].append("points-9")
    puts = sum(1 for call in site.calls if call[0] == "PUT" and call[1] == f"/rest/api/3/issue/{task_issue['key']}")
    board.ensure_points(task_issue["key"], 3)
    assert "points-9" not in task_issue["labels"]
    assert "points-3" in task_issue["labels"]
    board.ensure_points(task_issue["key"], 3)
    later = sum(1 for call in site.calls if call[0] == "PUT" and call[1] == f"/rest/api/3/issue/{task_issue['key']}")
    assert later == puts + 1


def test_sync_does_not_move_a_done_ticket_backward(monkeypatch):
    clear_board_caches()
    site = AgileSite()
    board, _site = _board(monkeypatch, site)
    task = {
        "id": "T4",
        "name": "Review the branches",
        "owner": "PM",
        "start": "2025-01-01",
        "end": "2025-01-04",
        "depends_on": [],
        "sim_week": 1,
        "status": "In Progress",
    }
    def status_gets() -> list[tuple]:
        return [call for call in site.calls if call[0] == "GET" and "fields=status" in str(call[1])]

    sync_plan(board, case_id="case", tasks=[task], week=1, review="r", retro="r", creates_used=0)
    issue = next(item for item in site.issues if item["summary"].startswith("T4 "))
    assert issue["status"] == "In Progress"
    assert len(status_gets()) == 1
    issue["status"] = "Done"
    posts = len(site.posts_ending("/transitions"))
    seen = len(status_gets())
    sync_plan(board, case_id="case", tasks=[task], week=1, review="r", retro="r", creates_used=0)
    assert issue["status"] == "Done"
    assert len(site.posts_ending("/transitions")) == posts
    assert len(status_gets()) == seen + 1


def test_importing_the_jira_client_does_not_load_matplotlib():
    import subprocess
    import sys

    probe = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys\nimport invalid_agent.integrations.jira\nraise SystemExit(0 if 'matplotlib' not in sys.modules else 1)\n",
        ],
        capture_output=True,
        text=True,
    )
    assert probe.returncode == 0, probe.stderr


def test_sprint_assign_is_once_and_a_missing_board_stays_on_the_plan(monkeypatch):
    clear_board_caches()
    site = AgileSite(board=True)
    board, _site = _board(monkeypatch, site)
    task = {
        "id": "T9",
        "name": "Size the cost",
        "owner": "PM",
        "start": "2025-01-01",
        "end": "2025-01-04",
        "depends_on": [],
        "sim_week": 3,
        "status": "To Do",
    }
    notes = gherkin_for_task(task)
    first = sync_plan(board, case_id="case", tasks=[task], week=3, review=notes, retro=notes, creates_used=0)
    sprint = first[-1]
    assert sprint["supported"] is True
    assert sprint["sprint_name"] == SPRINT_NAME
    assert site.sprint_issues[1]
    posts = [call for call in site.calls if call[0] == "POST" and call[1].endswith("/issue") and "agile" in call[1]]
    assert len(posts) == 1
    sync_plan(board, case_id="case", tasks=[task], week=3, review=notes, retro=notes, creates_used=0)
    posts_after = [call for call in site.calls if call[0] == "POST" and "agile" in call[1]]
    assert len(posts_after) == 2

    refused = AgileSite(refuse=True)
    other, _site = _board(monkeypatch, refused)
    result = other.ensure_sprint(["INV-1"], creates_used=0)
    assert result["supported"] is False
    assert not any(call[1] == "/rest/agile/1.0/sprint" for call in refused.calls)


def test_create_cap_stops_the_plan_sync(monkeypatch):
    site = AgileSite()
    board, _site = _board(monkeypatch, site, limit=2)
    tasks = [
        {
            "id": f"T{index}",
            "name": f"Task {index}",
            "owner": "QA",
            "start": "2025-01-01",
            "end": "2025-01-02",
            "depends_on": [],
            "sim_week": 1,
            "status": "To Do",
        }
        for index in (1, 2, 3)
    ]
    results = sync_plan(board, case_id="case", tasks=tasks, week=1, review="r", retro="r", creates_used=0)
    assert any(result.get("action") == "rate-limited" for result in results)
    assert len(site.posts("/rest/api/3/issue")) == 2


def test_status_read_hides_the_token(monkeypatch):
    site = AgileSite()
    board, _site = _board(monkeypatch, site)
    site.fail = True
    result = board.issue_status("INV-1")
    assert result["ok"] is False
    assert "super-secret-token" not in str(result)
