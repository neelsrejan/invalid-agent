"""Project controls read from one plan dict.

A task's duration is its end date minus its start date, in days. The plan
treats that end date as the day the next task may start, so the successor's
early start is the predecessor's early finish. Slack is late start minus
early start. A task is critical when slack is 0. One day is 8 hours in the
task list and in the project file.
"""

from __future__ import annotations

import csv
import io
import xml.etree.ElementTree as ET
from datetime import date
from typing import Any

from invalid_agent.artifacts.risk_register import render_risk_register
from invalid_agent.ui.plain import cause_plain

HOURS_PER_DAY = 8
_NS = "http://schemas.microsoft.com/project"
_ROLE_ORDER = "RACI"


def task_duration_days(task: dict[str, Any]) -> int:
    start = str(task["start"])
    end = str(task["end"])
    days = (date.fromisoformat(end) - date.fromisoformat(start)).days
    if days < 0:
        raise ValueError(f"{task.get('id')} ends before it starts")
    return days


def cpm(tasks: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Forward and backward pass. Keys are task ids, in schedule order."""
    if not tasks:
        return {}
    nodes: dict[str, dict[str, Any]] = {}
    for task in tasks:
        tid = str(task["id"])
        if tid in nodes:
            raise ValueError(f"duplicate task {tid}")
        nodes[tid] = {
            "duration": int(task["duration"]),
            "depends_on": tuple(str(pred) for pred in (task.get("depends_on") or [])),
        }
    for tid, node in nodes.items():
        for pred in node["depends_on"]:
            if pred not in nodes:
                raise ValueError(f"{tid} depends on missing {pred}")
    successors: dict[str, list[str]] = {tid: [] for tid in nodes}
    indegree = {tid: 0 for tid in nodes}
    for tid, node in nodes.items():
        for pred in node["depends_on"]:
            successors[pred].append(tid)
            indegree[tid] += 1
    ready = sorted(tid for tid, count in indegree.items() if count == 0)
    order: list[str] = []
    while ready:
        tid = ready.pop(0)
        order.append(tid)
        for kid in successors[tid]:
            indegree[kid] -= 1
            if indegree[kid] == 0:
                ready.append(kid)
        ready.sort()
    if len(order) != len(nodes):
        raise ValueError("cycle in depends_on")

    early_start: dict[str, int] = {}
    early_finish: dict[str, int] = {}
    for tid in order:
        preds = nodes[tid]["depends_on"]
        start = 0 if not preds else max(early_finish[pred] for pred in preds)
        early_start[tid] = start
        early_finish[tid] = start + nodes[tid]["duration"]
    project_finish = max(early_finish.values()) if early_finish else 0

    late_start: dict[str, int] = {}
    late_finish: dict[str, int] = {}
    for tid in reversed(order):
        kids = successors[tid]
        finish = project_finish if not kids else min(late_start[kid] for kid in kids)
        late_finish[tid] = finish
        late_start[tid] = finish - nodes[tid]["duration"]

    schedule: dict[str, dict[str, Any]] = {}
    for tid in order:
        slack = late_start[tid] - early_start[tid]
        schedule[tid] = {
            "duration": nodes[tid]["duration"],
            "depends_on": list(nodes[tid]["depends_on"]),
            "early_start": early_start[tid],
            "early_finish": early_finish[tid],
            "late_start": late_start[tid],
            "late_finish": late_finish[tid],
            "slack": slack,
            "critical": slack == 0,
        }
    return schedule


def schedule(plan: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows = [
        {
            "id": task["id"],
            "duration": task_duration_days(task),
            "depends_on": list(task.get("depends_on") or []),
        }
        for task in plan["tasks"]
    ]
    return cpm(rows)


def critical_path(sched: dict[str, dict[str, Any]]) -> list[str]:
    """One longest chain of zero-slack tasks, earliest finish first."""
    critical = [tid for tid, row in sched.items() if row["critical"]]
    if not critical:
        return []
    critical_set = set(critical)
    preds = {
        tid: [pred for pred in sched[tid]["depends_on"] if pred in critical_set]
        for tid in critical
    }
    succs: dict[str, list[str]] = {tid: [] for tid in critical}
    for tid, earlier in preds.items():
        for pred in earlier:
            succs[pred].append(tid)
    starts = sorted(tid for tid in critical if not preds[tid])
    path: list[str] = []
    current = starts[0]
    seen: set[str] = set()
    while current and current not in seen:
        path.append(current)
        seen.add(current)
        kids = succs[current]
        if not kids:
            break
        current = sorted(kids, key=lambda tid: (-sched[tid]["early_finish"], tid))[0]
    return path


def go_no_go(plan: dict[str, Any], week: int) -> str:
    ids = {str(task["id"]) for task in plan["tasks"]}
    if int(week) >= 4 and "T10" in ids:
        return "Go. The recommendation task is in this week."
    return "No-go. The recommendation task is still ahead of this week."


def charter_markdown(plan: dict[str, Any], week: int) -> str:
    cause = cause_plain(str(plan.get("top_cause") or "no_single_cause"))
    level = str(plan.get("top_level") or "the leading group")
    lines = [
        "# Investigation charter",
        "",
        str(plan.get("disclaimer") or "Simulation. Synthetic data. Not for clinical use."),
        "",
        f"Case: {plan.get('scenario_id')}",
        f"Plan version: {plan.get('version')}",
        f"As of story week: {int(week)}",
        f"Start: {plan.get('start')}",
        f"Horizon: {int(plan.get('horizon_days') or 0)} days",
        f"Leading cause: {cause}",
        f"Group: {level}",
        f"Backend: {plan.get('data_backend')}",
        f"Denominator: {plan.get('denominator')}",
        "",
        "This charter is the plan the investigation already uses. It does not add tasks.",
        "",
    ]
    return "\n".join(lines)


def wbs_csv(plan: dict[str, Any], sched: dict[str, dict[str, Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "id",
            "name",
            "owner",
            "sim_week",
            "status",
            "start",
            "end",
            "duration_days",
            "effort_hours",
            "depends_on",
            "early_start",
            "early_finish",
            "late_start",
            "late_finish",
            "slack",
            "critical",
        ]
    )
    for task in plan["tasks"]:
        tid = str(task["id"])
        row = sched[tid]
        writer.writerow(
            [
                tid,
                task["name"],
                task["owner"],
                task["sim_week"],
                task["status"],
                task["start"],
                task["end"],
                row["duration"],
                row["duration"] * HOURS_PER_DAY,
                ";".join(row["depends_on"]),
                row["early_start"],
                row["early_finish"],
                row["late_start"],
                row["late_finish"],
                row["slack"],
                "yes" if row["critical"] else "no",
            ]
        )
    return buffer.getvalue()


def raid_markdown(plan: dict[str, Any], risks: list[dict[str, Any]], week: int) -> str:
    lines = [
        "# RAID log",
        "",
        "Risks, assumptions, issues, and dependencies from the same plan.",
        "",
        render_risk_register(risks, week).rstrip(),
        "",
        "## Assumptions",
        "",
        str(plan.get("disclaimer") or "Simulation. Synthetic data. Not for clinical use."),
        f"The plan horizon is {int(plan.get('horizon_days') or 0)} days from {plan.get('start')}.",
        f"The data backend is {plan.get('data_backend')}.",
        f"The denominator is {plan.get('denominator')}.",
        "",
        "## Issues",
        "",
    ]
    issues = [task for task in plan["tasks"] if task.get("status") == "In Progress"]
    if not issues:
        lines.append("No task is in progress.")
    else:
        for task in issues:
            lines.append(f"{task['id']} is in progress. Owner: {task['owner']}.")
    lines.extend(["", "## Dependencies", ""])
    for task in plan["tasks"]:
        for pred in task.get("depends_on") or []:
            lines.append(f"{task['id']} waits on {pred}.")
    lines.append("")
    return "\n".join(lines)


def change_log_markdown(plan: dict[str, Any], week: int) -> str:
    ids = {str(task["id"]) for task in plan["tasks"]}
    story_week = int(week)
    lines = [
        "# Change control",
        "",
        "Simulation. Synthetic data. Not for clinical use.",
        "",
        f"As of story week {story_week}.",
        "",
        "Week 0. Baseline. Tasks T1 through T10.",
    ]
    if story_week >= 2 and "T11" in ids:
        lines.append("Week 2. Added T11 and risk R4. Plan version 2.")
    if story_week >= 3 and "T12" in ids:
        lines.append("Week 3. Added T12 and risks R5 and R6.")
    if story_week >= 4 and "T10" in ids:
        lines.append("Week 4. No new task. The recommendation task is due.")
    lines.extend(["", go_no_go(plan, story_week), ""])
    return "\n".join(lines)


def _uid(task_id: str) -> int:
    tail = task_id[1:]
    if task_id.startswith("T") and tail.isdigit():
        return int(tail)
    raise ValueError(f"task id {task_id} has no numeric UID")


def mspdi_xml(plan: dict[str, Any], sched: dict[str, dict[str, Any]]) -> str:
    """MSPDI-shaped project XML. One day is 8 hours, so duration is PT{hours}H0M0S."""
    ET.register_namespace("", _NS)

    def el(parent: ET.Element, tag: str, text: str | None = None) -> ET.Element:
        node = ET.SubElement(parent, f"{{{_NS}}}{tag}")
        if text is not None:
            node.text = text
        return node

    project = ET.Element(f"{{{_NS}}}Project")
    el(project, "Name", str(plan.get("scenario_id") or "investigation"))
    el(project, "Title", f"{plan.get('scenario_id')} investigation plan")
    el(project, "CalendarUID", "1")
    el(project, "MinutesPerDay", str(HOURS_PER_DAY * 60))
    el(project, "StartDate", f"{plan.get('start')}T08:00:00")
    ends = [str(task["end"]) for task in plan["tasks"]]
    el(project, "FinishDate", f"{max(ends) if ends else plan.get('start')}T08:00:00")

    tasks_node = el(project, "Tasks")
    summary = el(tasks_node, "Task")
    el(summary, "UID", "0")
    el(summary, "ID", "0")
    el(summary, "Name", str(plan.get("scenario_id") or "investigation"))
    el(summary, "OutlineLevel", "0")
    el(summary, "Summary", "1")

    owners: list[str] = []
    for task in plan["tasks"]:
        owner = str(task["owner"])
        if owner not in owners:
            owners.append(owner)
        uid = _uid(str(task["id"]))
        row = sched[str(task["id"])]
        node = el(tasks_node, "Task")
        el(node, "UID", str(uid))
        el(node, "ID", str(uid))
        el(node, "Name", str(task["name"]))
        el(node, "OutlineLevel", "1")
        el(node, "Start", f"{task['start']}T08:00:00")
        el(node, "Finish", f"{task['end']}T08:00:00")
        hours = int(row["duration"]) * HOURS_PER_DAY
        el(node, "Duration", f"PT{hours}H0M0S")
        el(node, "Critical", "1" if row["critical"] else "0")
        el(node, "Summary", "0")
        for pred in row["depends_on"]:
            link = el(node, "PredecessorLink")
            el(link, "PredecessorUID", str(_uid(str(pred))))
            el(link, "Type", "1")

    resources = el(project, "Resources")
    unassigned = el(resources, "Resource")
    el(unassigned, "UID", "0")
    el(unassigned, "ID", "0")
    el(unassigned, "Name", "Unassigned")
    owner_uid = {name: index for index, name in enumerate(owners, start=1)}
    for name, uid in owner_uid.items():
        resource = el(resources, "Resource")
        el(resource, "UID", str(uid))
        el(resource, "ID", str(uid))
        el(resource, "Name", name)

    assignments = el(project, "Assignments")
    for index, task in enumerate(plan["tasks"], start=1):
        assignment = el(assignments, "Assignment")
        el(assignment, "UID", str(index))
        el(assignment, "TaskUID", str(_uid(str(task["id"]))))
        el(assignment, "ResourceUID", str(owner_uid[str(task["owner"])]))
    return ET.tostring(project, encoding="unicode", xml_declaration=True)


def raci(plan: dict[str, Any], week: int) -> dict[int, dict[str, str]]:
    """Owners by plan week, through the story week. One letter set per cell."""
    visible = [task for task in plan["tasks"] if int(task["sim_week"]) <= int(week)]
    owners = sorted({str(task["owner"]) for task in visible})
    by_id = {str(task["id"]): task for task in visible}
    weeks = sorted({int(task["sim_week"]) for task in visible})
    grid: dict[int, dict[str, str]] = {}
    for slot in weeks:
        letters = {owner: set() for owner in owners}
        for task in visible:
            if int(task["sim_week"]) != slot:
                continue
            owner = str(task["owner"])
            letters[owner].add("R")
            if "PM" in letters:
                letters["PM"].add("A")
            for pred_id in task.get("depends_on") or []:
                pred = by_id.get(str(pred_id))
                if pred is None or str(pred["owner"]) == owner:
                    continue
                letters[str(pred["owner"])].add("C")
        for owner in owners:
            if not letters[owner]:
                letters[owner].add("I")
        grid[slot] = {
            owner: "/".join(sorted(letters[owner], key=_ROLE_ORDER.index)) for owner in owners
        }
    return grid


def _slug(owner: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in owner)


def swimlane_markdown(plan: dict[str, Any], week: int) -> str:
    grid = raci(plan, week)
    if not grid:
        return "No tasks are on the plan for this week.\n"
    weeks = list(grid)
    owners = list(next(iter(grid.values())))
    header = "| Owner | " + " | ".join(f"Week {slot}" for slot in weeks) + " |"
    rule = "| --- | " + " | ".join("---" for _ in weeks) + " |"
    rows = [
        "| " + owner + " | " + " | ".join(grid[slot][owner] for slot in weeks) + " |"
        for owner in owners
    ]
    lines = ["flowchart TB"]
    for slot, roles in grid.items():
        lines.append(f"  subgraph W{slot}[Week {slot}]")
        for owner, role in roles.items():
            lines.append(f'    {_slug(owner)}_W{slot}["{owner} {role}"]')
        lines.append("  end")
    mermaid = "\n".join(lines)
    return "\n".join([header, rule, *rows, "", "```mermaid", mermaid, "```", ""])


def downloads(
    plan: dict[str, Any],
    risks: list[dict[str, Any]],
    week: int,
) -> list[tuple[str, str, str, bytes]]:
    sched = schedule(plan)
    rows = [
        ("Download the charter", "charter.md", "text/markdown", charter_markdown(plan, week)),
        ("Download the task list", "wbs.csv", "text/csv", wbs_csv(plan, sched)),
        ("Download the risk log", "raid.md", "text/markdown", raid_markdown(plan, risks, week)),
        ("Download the change log", "change_log.md", "text/markdown", change_log_markdown(plan, week)),
        ("Download the project file", "plan.xml", "application/xml", mspdi_xml(plan, sched)),
    ]
    return [(label, name, mime, text.encode("utf-8")) for label, name, mime, text in rows]
