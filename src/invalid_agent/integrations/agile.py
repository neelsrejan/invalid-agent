"""Plan-derived points, acceptance lines, and the burndown.

Story points are the task's duration in days. A week only sees tasks the
plan already contains. The burndown says whether the numbers came from that
plan or from Jira statuses.
"""

from __future__ import annotations

import csv
import io
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from invalid_agent.artifacts.controls import task_duration_days
from invalid_agent.integrations.jira_constants import POINTS_PROPERTY, SPRINT_NAME, points_label

__all__ = ["POINTS_PROPERTY", "SPRINT_NAME", "points_label"]


def sync_plan(
    board: Any,
    *,
    case_id: str,
    tasks: list[dict[str, Any]],
    week: int,
    review: str,
    retro: str,
    creates_used: int,
    on_progress: Any | None = None,
) -> list[dict[str, Any]]:
    """File this week's plan tasks, then points, acceptance lines, notes, and a sprint."""
    results: list[dict[str, Any]] = []
    used = int(creates_used)
    keys: list[tuple[str, str]] = []
    epic_key = ""
    total = len(tasks)
    for index, task in enumerate(tasks, start=1):
        if on_progress:
            on_progress(index, total)
        points = story_points(task)
        ticket_id = f"plan-{task['id']}"
        acceptance = gherkin_for_task(task, tasks)
        filed = board.file_ticket(
            ticket_id=ticket_id,
            case_id=case_id,
            summary=f"{task['id']} {task['name']}"[:255],
            description=acceptance,
            creates_used=used,
            extra_labels=["inv-plan"],
        )
        filed["ticket_id"] = ticket_id
        filed["sim_week"] = int(task["sim_week"])
        results.append(filed)
        used += int(filed.get("creates") or 0)
        epic_key = epic_key or str(filed.get("epic_key") or "")
        if filed.get("action") == "rate-limited" or not filed.get("ok") or not filed.get("key"):
            if filed.get("action") == "rate-limited":
                break
            continue
        key = str(filed["key"])
        keys.append((str(task["id"]), key))
        pointed = board.ensure_points(key, points)
        pointed["ticket_id"] = ticket_id
        results.append(pointed)
        noted = board.sync_step(
            ticket_id=ticket_id,
            key=key,
            step="gherkin",
            body=acceptance,
        )
        noted["ticket_id"] = ticket_id
        results.append(noted)
        status_name = str(task.get("status") or "")
        # Only a task the plan already marks Done moves to Done. An open
        # plan item stays open.
        if status_name == "Done":
            moved = _transition(board, key, "Done")
        elif status_name == "In Progress":
            moved = _transition(board, key, "In Progress")
        else:
            moved = None
        if moved is not None:
            moved["ticket_id"] = ticket_id
            results.append(moved)
    if not keys:
        return results
    story_week = int(week)
    if epic_key:
        for step, body in ((f"review-w{story_week}", review), (f"retro-w{story_week}", retro)):
            posted = board.sync_step(
                ticket_id=f"plan-week-{story_week}",
                key=epic_key,
                step=step,
                body=body,
            )
            posted["ticket_id"] = f"plan-week-{story_week}"
            results.append(posted)
    sprint = board.ensure_sprint([key for _task_id, key in keys], creates_used=used)
    sprint["ticket_id"] = f"plan-week-{story_week}"
    results.append(sprint)
    return results


def close_remaining(
    board: Any,
    *,
    tasks: list[dict[str, Any]],
    keys_by_id: dict[str, str],
    epic_key: str,
    recommendation: str,
    week: int,
) -> list[dict[str, Any]]:
    """Mark every plan task Done and post the recommendation on the epic.

    The epic itself stays open. It is this session's epic, created beside the
    first ticket, but it is a container, not a work ticket, so Resolve leaves
    it open. A ticket already at Done is left there.
    The rank guard refuses a downward move.
    """
    results: list[dict[str, Any]] = []
    for task in tasks:
        task_id = str(task.get("id") or "")
        key = str(keys_by_id.get(task_id) or "")
        if not key:
            continue
        moved = _transition(board, key, "Done")
        moved["ticket_id"] = f"plan-{task_id}"
        results.append(moved)
    if epic_key:
        posted = board.sync_step(
            ticket_id=f"plan-week-{int(week)}",
            key=epic_key,
            step="final-recommendation",
            body=recommendation,
            status="",
        )
        posted["ticket_id"] = f"plan-week-{int(week)}"
        results.append(posted)
    return results


def _transition(board: Any, key: str, status_name: str) -> dict[str, Any]:
    try:
        moved = board.transition(key, status_name)
    except Exception as exc:
        return {"ok": False, "action": "error", "key": key, "creates": 0, "error": type(exc).__name__}
    if isinstance(moved, dict):
        moved.setdefault("creates", 0)
        return moved
    return {"ok": False, "action": "error", "key": key, "creates": 0, "error": "transition"}


def story_points(task: dict[str, Any]) -> int:
    return task_duration_days(task)


def _nouns(ids: list[str], empty: str, one: str, many: str) -> str:
    if not ids:
        return f"{empty} {one}"
    if len(ids) == 1:
        return f"{ids[0]} {one}"
    return f"{', '.join(ids)} {many}"


def gherkin_for_task(task: dict[str, Any], tasks: list[dict[str, Any]] | None = None) -> str:
    """Given the predecessors are done, when the owner finishes the task, later work is unblocked."""
    siblings = list(tasks or [])
    task_id = str(task["id"])
    predecessors = [str(item) for item in (task.get("depends_on") or [])]
    successors = [
        str(other["id"])
        for other in siblings
        if task_id in [str(item) for item in (other.get("depends_on") or [])]
    ]
    given = _nouns(predecessors, "no earlier task", "is Done", "are Done")
    later = _nouns(successors, "no later task", "is unblocked", "are unblocked")
    return (
        f"Given {given}\n"
        f"When {task['owner']} completes {task['name']}\n"
        f"Then {task_id} is Done and {later}\n"
    )


def visible_statuses(statuses: dict[str, str], weeks: dict[str, int], week: int) -> dict[str, str]:
    """Keep statuses for tasks the story week already contains."""
    story_week = int(week)
    return {
        str(task_id): str(name)
        for task_id, name in statuses.items()
        if int(weeks.get(str(task_id), story_week)) <= story_week
    }


def week_notes(plan: dict[str, Any], risks: list[dict[str, Any]], week: int) -> dict[str, str]:
    story_week = int(week)
    done = [str(task["id"]) for task in plan["tasks"] if task.get("status") == "Done"]
    doing = [str(task["id"]) for task in plan["tasks"] if task.get("status") == "In Progress"]
    ahead = [str(task["id"]) for task in plan["tasks"] if task.get("status") == "To Do"]
    risk_ids = [str(risk["id"]) for risk in risks]
    rising = [str(risk["id"]) for risk in risks if str(risk.get("trend") or "") == "up"]
    if doing:
        review_action = f"Action: finish {doing[0]} before the next week."
    elif ahead:
        review_action = f"Action: start {ahead[0]}."
    else:
        review_action = "Action: record that this week's tasks are done."
    if rising:
        retro_action = f"Action: name the check that would stop {rising[0]} rising."
    elif risk_ids:
        retro_action = f"Action: re-read {risk_ids[0]} before adding a task."
    else:
        retro_action = "Action: do not add a task that is not on the plan."
    review = "\n".join(
        [
            f"# Sprint review, week {story_week}",
            "",
            "Simulation. Synthetic data. Not for clinical use.",
            "",
            f"Done: {', '.join(done) or 'none'}.",
            f"Underway: {', '.join(doing) or 'none'}.",
            f"Still to do: {', '.join(ahead) or 'none'}.",
            review_action,
            "",
        ]
    )
    retro = "\n".join(
        [
            f"# Retro, week {story_week}",
            "",
            "Simulation. Synthetic data. Not for clinical use.",
            "",
            f"Risks on the register: {', '.join(risk_ids) or 'none'}.",
            retro_action,
            "",
        ]
    )
    return {"review": review, "retro": retro}


def _stamp_ideal(rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    start = int(rows[0]["total_points"])
    first = int(rows[0]["week"])
    last = int(rows[-1]["week"])
    span = last - first
    for row in rows:
        if span == 0:
            row["ideal_points"] = start
        else:
            row["ideal_points"] = int(round(start * (1 - (int(row["week"]) - first) / span)))


def burndown_rows(history: list[tuple[int, dict[str, Any]]]) -> list[dict[str, Any]]:
    """Remaining points are tasks that are not Done. Scope is that week's plan."""
    rows = []
    previous: list[dict[str, Any]] = []
    for story_week, plan in history:
        tasks = list(plan["tasks"])
        total = 0
        remaining = 0
        already = {str(task["id"]) for task in previous if task.get("status") == "Done"}
        completed = 0
        for task in tasks:
            points = story_points(task)
            total += points
            if task.get("status") != "Done":
                remaining += points
            elif str(task["id"]) not in already:
                completed += points
        rows.append(
            {
                "week": int(story_week),
                "total_points": total,
                "remaining_points": remaining,
                "completed_points": completed,
                "source": "plan",
            }
        )
        previous = tasks
    _stamp_ideal(rows)
    return rows


def burndown_from_statuses(
    plan: dict[str, Any],
    statuses: dict[str, str],
    week: int,
) -> dict[str, Any] | None:
    """Use Jira only when every task id in this plan has a status."""
    by_id = {str(task["id"]): task for task in plan["tasks"]}
    if not by_id or any(task_id not in statuses for task_id in by_id):
        return None
    total = 0
    remaining = 0
    for task_id, task in by_id.items():
        points = story_points(task)
        total += points
        if str(statuses.get(task_id) or "").casefold() != "done":
            remaining += points
    return {
        "week": int(week),
        "total_points": total,
        "remaining_points": remaining,
        "completed_points": total - remaining,
        "source": "jira",
    }


def overlay_jira(rows: list[dict[str, Any]], jira_row: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Replace one week with Jira remaining points and recompute that week's velocity."""
    if jira_row is None:
        return rows
    week = int(jira_row["week"])
    updated: list[dict[str, Any]] = []
    previous: dict[str, Any] | None = None
    seen = False
    for row in rows:
        if int(row["week"]) != week:
            updated.append(row)
            previous = row
            continue
        seen = True
        if previous is None:
            completed = int(jira_row["total_points"]) - int(jira_row["remaining_points"])
        else:
            added = int(jira_row["total_points"]) - int(previous["total_points"])
            completed = int(previous["remaining_points"]) + added - int(jira_row["remaining_points"])
        merged = {**row, **jira_row, "completed_points": completed, "source": "jira"}
        updated.append(merged)
        previous = merged
    if not seen:
        updated.append({**jira_row, "source": "jira"})
    _stamp_ideal(updated)
    return updated


def burndown_title(rows: list[dict[str, Any]]) -> str:
    jira_weeks = [int(row["week"]) for row in rows if row.get("source") == "jira"]
    if not jira_weeks:
        return "plan"
    return "plan; " + "; ".join(f"week {week} from Jira" for week in jira_weeks)


def burndown_csv(rows: list[dict[str, Any]]) -> str:
    buffer = io.StringIO()
    fields = ["week", "total_points", "remaining_points", "completed_points", "ideal_points", "source"]
    writer = csv.DictWriter(buffer, fieldnames=fields)
    writer.writeheader()
    for row in rows:
        writer.writerow({name: row.get(name, "") for name in fields})
    return buffer.getvalue()


def burndown_figure(rows: list[dict[str, Any]]):
    """Line chart for the burndown table. Remaining, scope, and the ideal line."""
    import plotly.graph_objects as go

    weeks = [int(row["week"]) for row in rows]
    figure = go.Figure()
    figure.add_trace(
        go.Scatter(
            x=weeks,
            y=[int(row["remaining_points"]) for row in rows],
            mode="lines+markers",
            name="Remaining",
            line={"color": "#0B3A5B"},
        )
    )
    figure.add_trace(
        go.Scatter(
            x=weeks,
            y=[int(row["total_points"]) for row in rows],
            mode="lines",
            name="Scope",
            line={"color": "#8A5A00"},
        )
    )
    figure.add_trace(
        go.Scatter(
            x=weeks,
            y=[int(row.get("ideal_points") or 0) for row in rows],
            mode="lines",
            name="Ideal",
            line={"color": "#5C6B73", "dash": "dash"},
        )
    )
    figure.update_layout(
        title=burndown_title(rows),
        paper_bgcolor="#F7F5F2",
        plot_bgcolor="#FFFFFF",
        xaxis_title="Week",
        yaxis_title="Points",
    )
    return figure


def burndown_png(rows: list[dict[str, Any]]) -> bytes:
    figure, axis = plt.subplots(figsize=(6, 3))
    weeks = [int(row["week"]) for row in rows]
    remaining = [int(row["remaining_points"]) for row in rows]
    scope = [int(row["total_points"]) for row in rows]
    ideal = [int(row.get("ideal_points") or 0) for row in rows]
    axis.plot(weeks, remaining, marker="o", color="#0B3A5B", label="Remaining")
    axis.plot(weeks, scope, color="#8A5A00", label="Scope")
    axis.plot(weeks, ideal, linestyle="--", color="#5C6B73", label="Ideal")
    for week, point, row in zip(weeks, remaining, rows):
        axis.annotate(str(row.get("source") or "plan"), (week, point))
    axis.set_xlabel("Week")
    axis.set_ylabel("Points")
    axis.set_title(burndown_title(rows))
    axis.legend()
    figure.tight_layout()
    payload = io.BytesIO()
    figure.savefig(payload, format="png")
    plt.close(figure)
    return payload.getvalue()
