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

SPRINT_NAME = "INV investigation"
POINTS_PROPERTY = "inv-points"


def sync_plan(
    board: Any,
    *,
    case_id: str,
    tasks: list[dict[str, Any]],
    week: int,
    review: str,
    retro: str,
    creates_used: int,
) -> list[dict[str, Any]]:
    """File this week's plan tasks, then points, acceptance lines, notes, and a sprint."""
    results: list[dict[str, Any]] = []
    used = int(creates_used)
    keys: list[tuple[str, str]] = []
    for task in tasks:
        points = story_points(task)
        ticket_id = f"plan-{task['id']}"
        filed = board.file_ticket(
            ticket_id=ticket_id,
            case_id=case_id,
            summary=f"{task['id']} {task['name']}"[:255],
            description=gherkin_for_task(task),
            creates_used=used,
            extra_labels=["inv-plan"],
        )
        filed["ticket_id"] = ticket_id
        filed["sim_week"] = int(task["sim_week"])
        results.append(filed)
        used += int(filed.get("creates") or 0)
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
            body=gherkin_for_task(task),
        )
        noted["ticket_id"] = ticket_id
        results.append(noted)
    if not keys:
        return results
    story_week = int(week)
    first_key = keys[0][1]
    for step, body in ((f"review-w{story_week}", review), (f"retro-w{story_week}", retro)):
        posted = board.sync_step(
            ticket_id=f"plan-week-{story_week}",
            key=first_key,
            step=step,
            body=body,
        )
        posted["ticket_id"] = f"plan-week-{story_week}"
        results.append(posted)
    sprint = board.ensure_sprint([key for _task_id, key in keys], creates_used=used)
    sprint["ticket_id"] = f"plan-week-{story_week}"
    results.append(sprint)
    return results


def story_points(task: dict[str, Any]) -> int:
    return task_duration_days(task)


def gherkin_for_task(task: dict[str, Any]) -> str:
    waits = ", ".join(str(item) for item in (task.get("depends_on") or [])) or "nothing"
    return (
        f"Given {task['id']} is on the plan for week {int(task['sim_week'])}\n"
        f"When the owner is {task['owner']}\n"
        f"Then {task['id']} is finished and later work can start after {waits}\n"
    )


def visible_statuses(statuses: dict[str, str], weeks: dict[str, int], week: int) -> dict[str, str]:
    """Keep statuses for tasks the story week already contains."""
    story_week = int(week)
    return {
        str(task_id): str(name)
        for task_id, name in statuses.items()
        if int(weeks.get(str(task_id), story_week)) <= story_week
    }


def points_label(points: int) -> str:
    """Visible fallback when the Story Points field is not on the screen.

    Jira labels reject a colon, so the label is points-N. The same count is
    also stored as the issue property inv-points.
    """
    return f"points-{int(points)}"


def week_notes(plan: dict[str, Any], risks: list[dict[str, Any]], week: int) -> dict[str, str]:
    story_week = int(week)
    done = [str(task["id"]) for task in plan["tasks"] if task.get("status") == "Done"]
    doing = [str(task["id"]) for task in plan["tasks"] if task.get("status") == "In Progress"]
    ahead = [str(task["id"]) for task in plan["tasks"] if task.get("status") == "To Do"]
    risk_ids = [str(risk["id"]) for risk in risks]
    review = "\n".join(
        [
            f"# Sprint review, week {story_week}",
            "",
            "Simulation. Synthetic data. Not for clinical use.",
            "",
            f"Done: {', '.join(done) or 'none'}.",
            f"Underway: {', '.join(doing) or 'none'}.",
            f"Still to do: {', '.join(ahead) or 'none'}.",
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
            "Keep the next week inside the tasks already on the plan.",
            "",
        ]
    )
    return {"review": review, "retro": retro}


def burndown_rows(history: list[tuple[int, dict[str, Any]]]) -> list[dict[str, Any]]:
    """Remaining points are tasks that are not Done. Scope is that week's plan."""
    rows = []
    for story_week, plan in history:
        total = 0
        remaining = 0
        for task in plan["tasks"]:
            points = story_points(task)
            total += points
            if task.get("status") != "Done":
                remaining += points
        rows.append(
            {
                "week": int(story_week),
                "total_points": total,
                "remaining_points": remaining,
                "source": "plan",
            }
        )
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
        "source": "jira",
    }


def burndown_csv(rows: list[dict[str, Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=["week", "total_points", "remaining_points", "source"])
    writer.writeheader()
    for row in rows:
        writer.writerow(
            {
                "week": row["week"],
                "total_points": row["total_points"],
                "remaining_points": row["remaining_points"],
                "source": row["source"],
            }
        )
    return buffer.getvalue()


def burndown_png(rows: list[dict[str, Any]]) -> bytes:
    figure, axis = plt.subplots(figsize=(6, 3))
    weeks = [int(row["week"]) for row in rows]
    remaining = [int(row["remaining_points"]) for row in rows]
    source = rows[-1]["source"] if rows else "plan"
    axis.plot(weeks, remaining, marker="o", color="#0B3A5B")
    axis.set_xlabel("Week")
    axis.set_ylabel("Remaining points")
    axis.set_title(f"Burndown from the {source}")
    figure.tight_layout()
    payload = io.BytesIO()
    figure.savefig(payload, format="png")
    plt.close(figure)
    return payload.getvalue()
