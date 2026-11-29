"""CPM, the week gate, and the project-file download, all from one plan."""

import csv
import io
import xml.etree.ElementTree as ET
from pathlib import Path

from invalid_agent.artifacts.controls import (
    change_log_markdown,
    charter_markdown,
    cpm,
    critical_path,
    go_no_go,
    mspdi_xml,
    raid_markdown,
    raci,
    schedule,
    swimlane_markdown,
    wbs_csv,
)
from invalid_agent.nodes.planner import build_plan, build_risks
from invalid_agent.sim.generate import load_scenario

ROOT = Path(__file__).resolve().parents[1]
NS = {"p": "http://schemas.microsoft.com/project"}


def _toy() -> list[dict]:
    return [
        {"id": "A", "duration": 3, "depends_on": []},
        {"id": "B", "duration": 4, "depends_on": ["A"]},
        {"id": "C", "duration": 2, "depends_on": ["A"]},
        {"id": "D", "duration": 2, "depends_on": ["B", "C"]},
    ]


def test_cpm_matches_a_hand_checked_network():
    sched = cpm(_toy())
    assert sched["A"] == {
        "duration": 3,
        "depends_on": [],
        "early_start": 0,
        "early_finish": 3,
        "late_start": 0,
        "late_finish": 3,
        "slack": 0,
        "critical": True,
    }
    assert sched["B"]["slack"] == 0
    assert sched["B"]["early_finish"] == 7
    assert sched["C"]["early_start"] == 3
    assert sched["C"]["early_finish"] == 5
    assert sched["C"]["late_start"] == 5
    assert sched["C"]["late_finish"] == 7
    assert sched["C"]["slack"] == 2
    assert sched["C"]["critical"] is False
    assert sched["D"]["early_start"] == 7
    assert sched["D"]["early_finish"] == 9
    assert sched["D"]["slack"] == 0
    assert critical_path(sched) == ["A", "B", "D"]


def test_cpm_rejects_a_cycle_and_a_missing_predecessor():
    try:
        cpm(
            [
                {"id": "A", "duration": 1, "depends_on": ["B"]},
                {"id": "B", "duration": 1, "depends_on": ["A"]},
            ]
        )
    except ValueError as exc:
        assert "cycle" in str(exc)
    else:
        raise AssertionError("cycle was accepted")
    try:
        cpm([{"id": "A", "duration": 1, "depends_on": ["Z"]}])
    except ValueError as exc:
        assert "missing" in str(exc)
    else:
        raise AssertionError("missing predecessor was accepted")


def _bad_lot(week: int):
    scenario = load_scenario(ROOT / "scenarios" / "bad_lot.yaml")
    top = {"cause": "bad_reagent_lot", "level": "L-4419"}
    plan = build_plan(scenario, top, week=week)
    risks = build_risks(top, week)
    return plan, risks


def test_the_investigation_plan_critical_path_is_the_hand_checked_chain():
    plan, _risks = _bad_lot(4)
    sched = schedule(plan)
    assert critical_path(sched) == ["T1", "T4", "T5", "T6", "T8", "T10"]
    assert sched["T1"]["duration"] == 3
    assert sched["T4"]["duration"] == 3
    assert sched["T5"]["duration"] == 5
    assert sched["T6"]["duration"] == 3
    assert sched["T8"]["duration"] == 6
    assert sched["T10"]["duration"] == 2
    assert sched["T10"]["early_finish"] == 22
    assert sched["T3"]["slack"] == 7
    assert sched["T7"]["slack"] == 12
    assert sched["T11"]["critical"] is False
    assert sched["T12"]["critical"] is False
    text = wbs_csv(plan, sched)
    rows = list(csv.DictReader(io.StringIO(text)))
    by_id = {row["id"]: row for row in rows}
    assert by_id["T1"]["owner"] == "QA"
    assert by_id["T1"]["effort_hours"] == "24"
    assert by_id["T8"]["depends_on"] == "T3;T6"
    assert by_id["T10"]["critical"] == "yes"
    assert by_id["T3"]["critical"] == "no"


def test_the_project_file_critical_set_matches_the_pass():
    plan, _risks = _bad_lot(4)
    sched = schedule(plan)
    root = ET.fromstring(mspdi_xml(plan, sched))
    tasks = root.findall("p:Tasks/p:Task", NS)
    assert tasks
    by_uid: dict[int, ET.Element] = {}
    critical_uids: set[int] = set()
    for task in tasks:
        uid = int(task.findtext("p:UID", default="", namespaces=NS))
        assert task.findtext("p:Name", default="", namespaces=NS)
        if uid == 0:
            assert task.findtext("p:Summary", default="", namespaces=NS) == "1"
            continue
        duration = task.findtext("p:Duration", default="", namespaces=NS)
        assert duration.startswith("PT") and duration.endswith("H0M0S")
        by_uid[uid] = task
        if task.findtext("p:Critical", default="", namespaces=NS) == "1":
            critical_uids.add(uid)
    expected = {int(tid[1:]) for tid, row in sched.items() if row["critical"]}
    assert critical_uids == expected
    assert by_uid[1].findtext("p:Duration", default="", namespaces=NS) == "PT24H0M0S"
    for task in plan["tasks"]:
        node = by_uid[int(task["id"][1:])]
        links = node.findall("p:PredecessorLink", NS)
        got = sorted(int(link.findtext("p:PredecessorUID", default="", namespaces=NS)) for link in links)
        assert got == sorted(int(pred[1:]) for pred in task["depends_on"])
        for link in links:
            assert link.findtext("p:Type", default="", namespaces=NS) == "1"
    resources = root.findall("p:Resources/p:Resource", NS)
    names = {node.findtext("p:Name", default="", namespaces=NS) for node in resources}
    assert "QA" in names and "Unassigned" in names
    assignments = root.findall("p:Assignments/p:Assignment", NS)
    assert len(assignments) == len(plan["tasks"])
    owner_of = {int(task["id"][1:]): task["owner"] for task in plan["tasks"]}
    resource_of = {
        int(node.findtext("p:UID", default="", namespaces=NS)): node.findtext("p:Name", default="", namespaces=NS)
        for node in resources
    }
    for assignment in assignments:
        task_uid = int(assignment.findtext("p:TaskUID", default="", namespaces=NS))
        resource_uid = int(assignment.findtext("p:ResourceUID", default="", namespaces=NS))
        assert resource_of[resource_uid] == owner_of[task_uid]


def test_change_log_and_go_line_stay_inside_the_story_week():
    early, early_risks = _bad_lot(1)
    log = change_log_markdown(early, 1)
    assert "T11" not in log
    assert "T12" not in log
    assert "R4" not in log
    assert "R5" not in log
    assert go_no_go(early, 1).startswith("No-go")
    assert "T12" not in go_no_go(early, 1)
    raid = raid_markdown(early, early_risks, 1)
    assert "R5" not in raid
    assert "R6" not in raid
    assert "T11" not in raid
    lane = swimlane_markdown(early, 1)
    assert "Week 0" in lane
    assert "Week 1" in lane
    assert "Week 2" not in lane
    assert "Week 4" not in lane
    assert "T12" not in lane
    early_xml = mspdi_xml(early, schedule(early))
    assert "T12" not in early_xml
    assert "T11" not in early_xml
    grid = raci(early, 1)
    assert grid[0]["QA"] == "R/C"
    assert grid[0]["PM"] == "A"
    assert "R&D" not in grid[0]

    mid, _mid_risks = _bad_lot(2)
    mid_log = change_log_markdown(mid, 2)
    assert "T11" in mid_log
    assert "R4" in mid_log
    assert "T12" not in mid_log
    assert "R5" not in mid_log
    assert go_no_go(mid, 2).startswith("No-go")

    later, later_risks = _bad_lot(3)
    later_log = change_log_markdown(later, 3)
    assert "T12" in later_log
    assert "R5" in later_log
    assert go_no_go(later, 3).startswith("No-go")
    later_lane = swimlane_markdown(later, 3)
    assert "Week 3" in later_lane
    assert "Week 4" not in later_lane
    assert "R5" in raid_markdown(later, later_risks, 3)

    done, _done_risks = _bad_lot(4)
    assert go_no_go(done, 4) == "Go. The recommendation task is in this week."
    charter = charter_markdown(done, 4)
    assert "a bad reagent lot" in charter
    assert "Not for clinical use" in charter
    assert "does not add tasks" in charter
