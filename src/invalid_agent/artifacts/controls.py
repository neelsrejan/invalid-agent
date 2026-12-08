"""Project controls read from one plan dict.

A task's duration is its end date minus its start date, in days. A link also
carries the plan's wait, task start minus predecessor end. The successor's
early start is the predecessor's early finish plus that wait. Slack is late
start minus early start. A task is critical when slack is 0. One day is 8
hours. The hourly rates are synthetic planning numbers, not payroll.
"""

from __future__ import annotations

import csv
import io
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from typing import Any

from invalid_agent.artifacts.risk_register import render_risk_register
from invalid_agent.ui.plain import cause_plain

HOURS_PER_DAY = 8
# MSPDI stores lag in tenths of a minute. One 8-hour day is 4800.
TENTHS_PER_DAY = HOURS_PER_DAY * 60 * 10
_NS = "http://schemas.microsoft.com/project"
_ROLE_ORDER = "RACI"
SYNTHETIC_HOURLY_USD = {
    "QA": 80,
    "PM": 95,
    "R&D": 110,
    "Manufacturing": 75,
    "Customer Support": 55,
    "Regulatory": 90,
}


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
        lags = {str(pred): int(days) for pred, days in (task.get("lag") or {}).items()}
        for pred, lag_days in lags.items():
            if lag_days < 0:
                raise ValueError(f"{tid} has a negative wait after {pred}")
        nodes[tid] = {
            "duration": int(task["duration"]),
            "depends_on": tuple(str(pred) for pred in (task.get("depends_on") or [])),
            "lag": lags,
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
        start = 0 if not preds else max(
            early_finish[pred] + int(nodes[tid]["lag"].get(pred, 0)) for pred in preds
        )
        early_start[tid] = start
        early_finish[tid] = start + nodes[tid]["duration"]
    project_finish = max(early_finish.values()) if early_finish else 0

    late_start: dict[str, int] = {}
    late_finish: dict[str, int] = {}
    for tid in reversed(order):
        kids = successors[tid]
        finish = project_finish if not kids else min(
            late_start[kid] - int(nodes[kid]["lag"].get(tid, 0)) for kid in kids
        )
        late_finish[tid] = finish
        late_start[tid] = finish - nodes[tid]["duration"]

    schedule: dict[str, dict[str, Any]] = {}
    for tid in order:
        slack = late_start[tid] - early_start[tid]
        schedule[tid] = {
            "duration": nodes[tid]["duration"],
            "depends_on": list(nodes[tid]["depends_on"]),
            "lag": dict(nodes[tid]["lag"]),
            "early_start": early_start[tid],
            "early_finish": early_finish[tid],
            "late_start": late_start[tid],
            "late_finish": late_finish[tid],
            "slack": slack,
            "critical": slack == 0,
        }
    return schedule


def _plan_day(plan: dict[str, Any], iso_day: str) -> int:
    origin = date.fromisoformat(str(plan["start"]))
    return (date.fromisoformat(iso_day) - origin).days


def schedule(plan: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Forward and backward pass, with each link's wait taken from the plan dates."""
    ends = {
        str(task["id"]): _plan_day(plan, str(task["end"])) for task in plan["tasks"]
    }
    rows = []
    for task in plan["tasks"]:
        start_day = _plan_day(plan, str(task["start"]))
        lags = {
            str(pred): start_day - ends[str(pred)] for pred in (task.get("depends_on") or [])
        }
        rows.append(
            {
                "id": task["id"],
                "duration": task_duration_days(task),
                "depends_on": list(task.get("depends_on") or []),
                "lag": lags,
            }
        )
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


def go_no_go(plan: dict[str, Any], risks: list[dict[str, Any]], week: int) -> str:
    """Proceed only when this week's own tasks and risks clear three checks."""
    story_week = int(week)
    overdue = [
        str(task["id"])
        for task in plan["tasks"]
        if int(task["sim_week"]) < story_week and task.get("status") != "Done"
    ]
    if overdue:
        return f"Hold. {overdue[0]} was due before this week and is not done."
    rising = [str(risk["id"]) for risk in risks if str(risk.get("trend")) == "up"]
    if rising:
        return f"Hold. {rising[0]} is trending up."
    underway = [
        task
        for task in plan["tasks"]
        if int(task["sim_week"]) == story_week and task.get("status") in ("In Progress", "Done")
    ]
    if not underway:
        return "Hold. No task is underway this week."
    return "Proceed. Earlier tasks are done, and no risk is trending up."


def charter_rows(plan: dict[str, Any], week: int) -> list[dict[str, str]]:
    """Charter fields. The page shows this table, not the markdown paragraph."""
    cause = cause_plain(str(plan.get("top_cause") or "no_single_cause"))
    return [
        {"field": "Case", "value": str(plan.get("scenario_id") or "")},
        {"field": "Plan version", "value": str(plan.get("version") or "")},
        {"field": "Story week", "value": str(int(week))},
        {"field": "Start", "value": str(plan.get("start") or "")},
        {"field": "Horizon days", "value": str(int(plan.get("horizon_days") or 0))},
        {"field": "Leading cause", "value": cause},
        {"field": "Group", "value": str(plan.get("top_level") or "")},
    ]


def change_rows(history: list[tuple[int, dict[str, Any], list[dict[str, Any]]]]) -> list[dict[str, str]]:
    """One row per task the first time it appears. Columns are change, owner/ticket, status, date."""
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    for _story_week, plan, _risks in history:
        for task in plan.get("tasks") or []:
            task_id = str(task.get("id") or "")
            if not task_id or task_id in seen:
                continue
            seen.add(task_id)
            rows.append(
                {
                    "change": str(task.get("name") or task_id),
                    "owner/ticket": f"{task.get('owner') or ''} / {task_id}",
                    "status": str(task.get("status") or ""),
                    "date": str(task.get("start") or ""),
                }
            )
    return rows


def plan_table_rows(plan: dict[str, Any]) -> list[dict[str, str]]:
    """The plan as a table. This replaces the raw XML on the page."""
    rows = []
    for task in plan.get("tasks") or []:
        deps = [str(item) for item in (task.get("depends_on") or [])]
        rows.append(
            {
                "task": str(task.get("name") or task.get("id") or ""),
                "start": str(task.get("start") or ""),
                "end": str(task.get("end") or ""),
                "dependency": ", ".join(deps),
                "status": str(task.get("status") or ""),
            }
        )
    return rows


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


def _rate(owner: str) -> int:
    try:
        return int(SYNTHETIC_HOURLY_USD[owner])
    except KeyError as exc:
        raise ValueError(f"no synthetic rate for {owner}") from exc


def _iso_day(plan: dict[str, Any], day_number: int) -> str:
    origin = date.fromisoformat(str(plan["start"]))
    return (origin + timedelta(days=int(day_number))).isoformat()


def task_cost(task: dict[str, Any], sched: dict[str, dict[str, Any]]) -> int:
    row = sched[str(task["id"])]
    return int(row["duration"]) * HOURS_PER_DAY * _rate(str(task["owner"]))


def burn(plan: dict[str, Any], sched: dict[str, dict[str, Any]], week: int) -> dict[str, Any]:
    """Planned and earned value for tasks whose plan week is at or before this one.

    Earned value counts a task only when it is Done. The synthetic spend counts
    a task once it is Done or In Progress, at its planned cost. SPI is earned
    over planned. CPI is earned over that spend.
    """
    story_week = int(week)
    visible = [task for task in plan["tasks"] if int(task["sim_week"]) <= story_week]
    planned = sum(task_cost(task, sched) for task in visible)
    earned = sum(task_cost(task, sched) for task in visible if task.get("status") == "Done")
    spent = sum(
        task_cost(task, sched)
        for task in visible
        if task.get("status") in ("Done", "In Progress")
    )
    return {
        "planned_value": planned,
        "earned_value": earned,
        "spent": spent,
        "spi": (earned / planned) if planned else None,
        "cpi": (earned / spent) if spent else None,
    }


def burn_sentence(plan: dict[str, Any], sched: dict[str, dict[str, Any]], week: int) -> str:
    row = burn(plan, sched, week)
    spi = "not computed" if row["spi"] is None else f"{row['spi']:.2f}"
    cpi = "not computed" if row["cpi"] is None else f"{row['cpi']:.2f}"
    return (
        f"Synthetic rates. Planned value ${row['planned_value']}. "
        f"Earned value ${row['earned_value']}. "
        f"SPI {spi}. CPI {cpi}. "
        "SPI is earned value divided by planned value. "
        "CPI is earned value divided by the synthetic spend of started tasks."
    )


def wbs_csv(plan: dict[str, Any], sched: dict[str, dict[str, Any]], week: int) -> str:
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
            "hourly_rate_usd",
            "planned_usd",
            "earned_usd",
            "depends_on",
            "early_start",
            "early_finish",
            "late_start",
            "late_finish",
            "slack",
            "critical",
        ]
    )
    story_week = int(week)
    for task in plan["tasks"]:
        tid = str(task["id"])
        row = sched[tid]
        cost = task_cost(task, sched)
        earned = cost if task.get("status") == "Done" and int(task["sim_week"]) <= story_week else 0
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
                _rate(str(task["owner"])),
                cost,
                earned,
                ";".join(row["depends_on"]),
                _iso_day(plan, row["early_start"]),
                _iso_day(plan, row["early_finish"]),
                _iso_day(plan, row["late_start"]),
                _iso_day(plan, row["late_finish"]),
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
    issues = [risk for risk in risks if str(risk.get("trend")) in ("up", "new")]
    if not issues:
        lines.append("No risk is new or trending up.")
    else:
        for risk in issues:
            lines.append(f"{risk['id']} is {risk['trend']}.")
    lines.extend(["", "## Dependencies", ""])
    for task in plan["tasks"]:
        for pred in task.get("depends_on") or []:
            lines.append(f"{task['id']} waits on {pred}.")
    lines.append("")
    return "\n".join(lines)


def change_log_markdown(
    history: list[tuple[int, dict[str, Any], list[dict[str, Any]]]],
) -> str:
    """One line per week in the history. New ids are the set difference."""
    if not history:
        return "# Change control\n\nNo plan is in hand.\n"
    lines = [
        "# Change control",
        "",
        "Simulation. Synthetic data. Not for clinical use.",
        "",
        f"As of story week {int(history[-1][0])}.",
        "",
    ]
    seen_tasks: set[str] = set()
    seen_risks: set[str] = set()
    previous_version: object = None
    for story_week, plan, risks in history:
        task_ids = [str(task["id"]) for task in plan["tasks"]]
        risk_ids = [str(risk["id"]) for risk in risks]
        new_tasks = [task_id for task_id in task_ids if task_id not in seen_tasks]
        new_risks = [risk_id for risk_id in risk_ids if risk_id not in seen_risks]
        version = plan.get("version")
        if not seen_tasks:
            lines.append(f"Week {int(story_week)}. Baseline. Tasks {', '.join(task_ids)}.")
        else:
            parts: list[str] = []
            if new_tasks:
                parts.append("added " + ", ".join(new_tasks))
            if new_risks:
                parts.append("added " + ", ".join(new_risks))
            if version != previous_version:
                parts.append(f"plan version {version}")
            if not parts:
                parts.append("no new task or risk")
            lines.append(f"Week {int(story_week)}. " + ". ".join(parts) + ".")
        seen_tasks.update(task_ids)
        seen_risks.update(risk_ids)
        previous_version = version
    story_week, plan, risks = history[-1]
    lines.extend(["", go_no_go(plan, risks, story_week), ""])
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
    _add_calendar(project, el)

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
            el(link, "LinkLag", str(int(row["lag"].get(pred, 0)) * TENTHS_PER_DAY))
            el(link, "LagFormat", "7")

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


def _add_calendar(project: ET.Element, el) -> None:
    """Seven working days, 08:00 to 16:00, on calendar UID 1."""
    calendars = el(project, "Calendars")
    calendar = el(calendars, "Calendar")
    el(calendar, "UID", "1")
    el(calendar, "Name", "Seven day")
    el(calendar, "IsBaseCalendar", "1")
    weekdays = el(calendar, "WeekDays")
    for day_type in range(1, 8):
        day = el(weekdays, "WeekDay")
        el(day, "DayType", str(day_type))
        el(day, "DayWorking", "1")
        times = el(day, "WorkingTimes")
        slot = el(times, "WorkingTime")
        el(slot, "FromTime", "08:00:00")
        el(slot, "ToTime", "16:00:00")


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


def swimlane_markdown(plan: dict[str, Any], week: int, *, full_names: bool = False) -> str:
    grid = raci(plan, week)
    if not grid:
        return "No tasks are on the plan for this week.\n"
    weeks = list(grid)
    owners = list(next(iter(grid.values())))
    header = "| Owner | " + " | ".join(f"Week {slot}" for slot in weeks) + " |"
    rule = "| --- | " + " | ".join("---" for _ in weeks) + " |"
    rows = [
        "| " + owner + " | " + " | ".join(_role_cell(grid[slot][owner], full_names) for slot in weeks) + " |"
        for owner in owners
    ]
    return "\n".join([header, rule, *rows, ""])


def _role_cell(cell: str, full_names: bool) -> str:
    if not full_names:
        return cell
    words = {"R": "Responsible", "A": "Accountable", "C": "Consulted", "I": "Informed"}
    parts = str(cell).split("/")
    if parts and all(part in words for part in parts):
        return "/".join(words[part] for part in parts)
    return cell


def swimlane_mermaid(plan: dict[str, Any], week: int) -> str:
    grid = raci(plan, week)
    if not grid:
        return "flowchart TB\n  empty[No tasks]\n"
    lines = ["flowchart TB"]
    for slot, roles in grid.items():
        lines.append(f"  subgraph W{slot}[Week {slot}]")
        for owner, role in roles.items():
            lines.append(f'    {_slug(owner)}_W{slot}["{owner} {role}"]')
        lines.append("  end")
    return "\n".join(lines) + "\n"


def downloads(
    plan: dict[str, Any],
    risks: list[dict[str, Any]],
    week: int,
    history: list[tuple[int, dict[str, Any], list[dict[str, Any]]]],
) -> list[tuple[str, str, str, bytes]]:
    sched = schedule(plan)
    rows = [
        ("Download the charter", "charter.md", "text/markdown", charter_markdown(plan, week)),
        ("Download the task list", "wbs.csv", "text/csv", wbs_csv(plan, sched, week)),
        ("Download the change log", "change_log.md", "text/markdown", change_log_markdown(history)),
    ]
    return [(label, name, mime, text.encode("utf-8")) for label, name, mime, text in rows]


def swimlane_html(plan: dict[str, Any], week: int) -> str:
    """Owners by week, fitted to the page. Cells are R/A/C/I, not the long names."""
    import html

    grid = raci(plan, week)
    if not grid:
        return '<p style="text-align:center;">No tasks are on the plan for this week.</p>'
    weeks = list(grid)
    owners = list(next(iter(grid.values())))
    week_width = 78 / max(len(weeks), 1)
    header = (
        '<th style="width:22%;padding:8px 6px;text-align:center;color:#FFFFFF;'
        'font-weight:700;word-wrap:break-word;">Owner</th>'
        + "".join(
            '<th style="width:{width:.2f}%;padding:8px 4px;text-align:center;color:#FFFFFF;'
            'font-weight:700;">Week {slot}</th>'.format(width=week_width, slot=slot)
            for slot in weeks
        )
    )
    body = []
    for owner in owners:
        cells = "".join(
            '<td style="padding:8px 4px;text-align:center;vertical-align:middle;'
            'border-bottom:1px solid #E3E8EC;word-wrap:break-word;">{role}</td>'.format(
                role=html.escape(grid[slot][owner])
            )
            for slot in weeks
        )
        body.append(
            "<tr>"
            '<td style="padding:8px 6px;text-align:center;vertical-align:middle;'
            "border-bottom:1px solid #E3E8EC;word-wrap:break-word;overflow-wrap:anywhere;"
            'hyphens:auto;">{owner}</td>{cells}</tr>'.format(owner=html.escape(owner), cells=cells)
        )
    return (
        '<div style="width:100%;max-width:100%;margin:0 auto;overflow-x:hidden;">'
        '<table style="width:100%;max-width:100%;margin:0 auto;table-layout:fixed;'
        'border-collapse:collapse;text-align:center;background:#FFFFFF;color:#1C2830;">'
        '<thead><tr style="background:#0B3A5B;">'
        + header
        + "</tr></thead><tbody>"
        + "".join(body)
        + "</tbody></table>"
        '<p style="text-align:center;color:#5C6B73;font-size:0.9rem;margin:8px 0 0;">'
        "R Responsible · A Accountable · C Consulted · I Informed"
        "</p></div>"
    )
