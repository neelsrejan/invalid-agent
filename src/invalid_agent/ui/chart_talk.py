"""Answers about charts that are already on the page.

Numbers come from the view. A chart that is not drawn yet is not described.
The finding stays out of these replies.
"""

from __future__ import annotations

from typing import Any


def answer_chart(message: str, view: dict[str, Any]) -> str | None:
    text = " ".join(str(message or "").casefold().split())
    if not text:
        return None
    named = _named_chart(text)
    if named == "pareto":
        return _pareto_answer(view)
    if named == "fishbone":
        return _fishbone_answer(view)
    if named == "company":
        return _company_answer(view)
    if _about_plan(text):
        return _plan_answer(view)
    if "axis" in text or "axes" in text:
        return _axes_on_page(view)
    if "how long" in text:
        return _duration_answer(view)
    return None


_QUESTION_STARTS = frozenset(
    {"what", "which", "how", "where", "does", "do", "is", "are", "show", "explain", "who", "when", "why"}
)


def is_chart_question(message: str) -> bool:
    """True when the message is asking about a chart, not stating this week's finding."""
    cleaned = " ".join(str(message or "").casefold().split())
    if not cleaned:
        return False
    if cleaned.endswith("?"):
        return True
    return cleaned.split()[0] in _QUESTION_STARTS


def _named_chart(text: str) -> str:
    if any(word in text for word in ("pareto", "cause chart", "problem type")):
        return "pareto"
    if "fishbone" in text or "cause diagram" in text:
        return "fishbone"
    if "share chart" in text or "company chart" in text or ("company" in text and "axis" in text):
        return "company"
    return ""


def _about_plan(text: str) -> bool:
    if any(word in text for word in ("timeline", "gantt", "plan chart", "investigation plan")):
        return True
    if "how long" in text and any(word in text for word in ("plan", "gantt", "task", "timeline")):
        return True
    return "month" in text and any(word in text for word in ("plan", "axis", "timeline", "gantt"))


def _duration_answer(view: dict[str, Any]) -> str:
    return (
        "These charts do not have a time axis, so they do not show how long a company has been over 1%. "
        + _company_answer(view)
    )


def _plan_answer(view: dict[str, Any]) -> str:
    plan = view.get("plan_chart") or {}
    tasks = list(plan.get("tasks") or [])
    if not plan or not tasks:
        return "The investigation plan chart is not on this page."
    start = str(plan.get("start") or "")
    horizon = int(plan.get("horizon_days") or 0)
    last = max(str(task.get("end") or "") for task in tasks)
    span = f"{horizon} days"
    if horizon == 28:
        span = f"{horizon} days, about one month"
    title = str(plan.get("title") or "Investigation plan")
    return (
        f"The chart titled {title} uses dates on the horizontal axis and one task on each row. "
        f"It starts on {start} and runs {span}. The last bar ends on {last}."
    )


def _pareto_answer(view: dict[str, Any]) -> str:
    from invalid_agent.ui.plain import gloss_tail

    week = int(view.get("story_week") or 1)
    bundles = list((view.get("explore") or {}).get("cause_sets") or [])
    if week < 2 or not bundles:
        return "The Pareto chart is not on this page."
    parts = []
    for bundle in bundles:
        bits = [
            f"{gloss_tail(str(row.get('code') or ''))} {int(row.get('count') or 0)}"
            for row in bundle.get("pareto") or []
        ]
        if bits:
            parts.append(f"{bundle.get('name')}: {', '.join(bits)}")
    sentence = (
        "The Pareto chart has problem type on the horizontal axis and invalid reports on the vertical axis."
    )
    if parts:
        sentence = f"{sentence} {' '.join(parts)}."
    return sentence


def _fishbone_answer(view: dict[str, Any]) -> str:
    from invalid_agent.ui.plain import gloss_tail

    week = int(view.get("story_week") or 1)
    issues = list((view.get("explore") or {}).get("issues") or [])
    if week < 3 or not issues:
        return "The fishbone chart is not on this page."
    bits = [
        f"{issue.get('company')} {gloss_tail(str(issue.get('code') or ''))}: "
        f"{int(issue.get('count') or 0)} reports, {issue.get('branch')} branch"
        for issue in issues
    ]
    return f"The fishbone chart has no numeric axis. {'; '.join(bits)}."


def _company_answer(view: dict[str, Any]) -> str:
    companies = list((view.get("explore") or {}).get("companies") or [])
    if not companies:
        return "The company share chart is not on this page."
    bits = [
        f"{row.get('name')} {int(row.get('invalid') or 0)} of {int(row.get('total') or 0)}"
        for row in companies
    ]
    return (
        "The company share chart has company on the horizontal axis and invalid share on the vertical axis. "
        + ", ".join(bits)
        + "."
    )


def _axes_on_page(view: dict[str, Any]) -> str:
    lines = [_company_answer(view)]
    week = int(view.get("story_week") or 1)
    if week >= 2:
        lines.append(_pareto_answer(view))
    if week >= 3:
        lines.append(_fishbone_answer(view))
    if week >= 4:
        lines.append(_plan_answer(view))
    return " ".join(lines)


def chart_brief(view: dict[str, Any], *, revealed: bool) -> str:
    """Axes, ranges, and the top rows. The table already holds every count."""
    lines = ["Charts on the page:"]
    week = int(view.get("story_week") or 1)
    facts = view.get("explore") or {}
    companies = list(facts.get("companies") or [])
    if week >= 1 and companies:
        shares = [float(row.get("share") or 0) * 100 for row in companies]
        ranked = sorted(companies, key=lambda row: float(row.get("share") or 0), reverse=True)[:3]
        top = ", ".join(
            f"{row.get('name')} {int(row.get('invalid') or 0)} of {int(row.get('total') or 0)} "
            f"({float(row.get('share') or 0) * 100:.2f}%)"
            for row in ranked
        )
        lines.append(
            "Company share chart. Horizontal axis: company. Vertical axis: invalid share. "
            f"{len(companies)} companies, share from {min(shares):.2f}% to {max(shares):.2f}%. Top: {top}."
        )
    bundles = list(facts.get("cause_sets") or [])
    if week >= 2 and bundles:
        lines.append(
            "Pareto chart per company. Horizontal axis: problem type. "
            "Vertical axis: invalid reports. A line shows the cumulative share."
        )
        for bundle in bundles:
            bars = list(bundle.get("pareto") or [])[:3]
            counts = ", ".join(f"{row.get('code')} {int(row.get('count') or 0)}" for row in bars)
            lines.append(f"{bundle.get('name')} top bars: {counts}.")
    issues = list(facts.get("issues") or [])
    if week >= 3 and issues:
        lines.append("Fishbone chart per issue. The marked branch is the one the note names. There is no numeric axis.")
        for issue in issues:
            lines.append(
                f"{issue.get('company')} {issue.get('code')}: {int(issue.get('count') or 0)} reports, "
                f"branch {issue.get('branch')}."
            )
    plan = view.get("plan_chart") or {}
    tasks = list(plan.get("tasks") or [])
    if week >= 4 and plan and tasks:
        last = max(str(task.get("end") or "") for task in tasks)
        lines.append(
            f"Investigation plan chart. Title: {plan.get('title')}. "
            f"Horizontal axis: date, from {plan.get('start')}, {int(plan.get('horizon_days') or 0)} days. "
            f"Vertical axis: task. {len(tasks)} tasks. The last bar ends on {last}. "
            "The page also has a dependency graph, a change-control table, a plan table, and a burndown table."
        )
    if not revealed:
        lines.append("Do not state the week's finding. It is not on the page yet.")
    return "\n".join(lines)


def chart_extra(view: dict[str, Any]) -> str:
    """Task dates. This is the first section dropped when the prompt is over the cap."""
    plan = view.get("plan_chart") or {}
    tasks = list(plan.get("tasks") or [])
    if int(view.get("story_week") or 1) < 4 or not tasks:
        return ""
    rows = [f"{task.get('id')} {task.get('start')} to {task.get('end')}" for task in tasks]
    edges = [
        f"{pred}->{task.get('id')}"
        for task in tasks
        for pred in (task.get("depends_on") or [])
    ]
    statuses = ", ".join(
        f"{task.get('id')} {task.get('status')}" for task in tasks if task.get("status")
    )
    extra = ""
    if edges:
        extra += "\nDependencies: " + ", ".join(edges) + "."
    if statuses:
        extra += "\nStatus: " + statuses + "."
    return "Plan task dates:\n" + "\n".join(rows) + extra
