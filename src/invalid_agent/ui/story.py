"""One week of the guided story, computed in Python.

Story weeks are 1, 2, 3, and 4. Each week uses the rows in hand as of
that week. The page does not offer a week switcher. Every number in the
returned view comes from those rows, except the saved week rate, which is
read from the warehouse when that file is present.
"""

from __future__ import annotations

import math
from datetime import date
from typing import Any

import pandas as pd

from invalid_agent.metrics.coq import quality_cost
from invalid_agent.metrics.effectiveness import projection_summary
from invalid_agent.metrics.hypotheses import rank_hypotheses, with_bands
from invalid_agent.metrics.pareto import pareto
from invalid_agent.metrics.rates import overall_rate, stratified_rates
from invalid_agent.metrics.spc import p_chart
from invalid_agent.nodes.planner import build_plan
from invalid_agent.warehouse.read import read_latest_week
from invalid_agent.ui.plain import (
    cause_plain,
    code_plain,
    format_percent,
    plain_case_label,
    with_gloss,
)

STORY_WEEKS: tuple[int, ...] = (1, 2, 3, 4)
_BLANK_LEVELS = {"", "UNREPORTED", "NAN", "NONE"}


def slice_through_story_week(frame: pd.DataFrame, story_week: int) -> pd.DataFrame:
    """Rows from the start of the file through the end of story week ``story_week``."""
    week = min(4, max(1, int(story_week)))
    if frame.empty or "date" not in frame.columns:
        out = frame.copy()
        out.attrs = dict(getattr(frame, "attrs", {}) or {})
        return out
    dates = pd.to_datetime(frame["date"], errors="coerce")
    valid = dates.notna()
    if not bool(valid.any()):
        out = frame.copy()
        out.attrs = dict(getattr(frame, "attrs", {}) or {})
        return out
    start = dates[valid].min()
    end = dates[valid].max()
    if start == end or week >= 4:
        out = frame.loc[valid].copy()
    else:
        cutoff = start + (end - start) * (week / 4.0)
        out = frame.loc[valid & (dates <= cutoff)].copy()
        if out.empty:
            out = frame.loc[valid].copy()
    out.attrs = dict(getattr(frame, "attrs", {}) or {})
    return out


def build_week_view(scenario: dict[str, Any], frame: pd.DataFrame, story_week: int) -> dict[str, Any]:
    """Facts, sentences, and tickets for one story week. No model."""
    week = min(4, max(1, int(story_week)))
    whole = str(scenario.get("product_code") or "").upper() == "JJE"
    sliced = frame.copy() if whole else slice_through_story_week(frame, week)
    estimable = _estimable(scenario, sliced)
    framed = with_bands(sliced.copy())
    framed.attrs["spec_estimable"] = estimable
    spec = float(scenario.get("spec_invalid_rate", 0.02))
    promised = float(scenario.get("promised_validity", 0.98))
    overall = overall_rate(framed, spec, promised, spec_estimable=estimable)
    chart = _plain_chart(p_chart(framed))
    rule1_count = sum(1 for hit in chart["violations"] if int(hit["rule"]) == 1)
    direction, early, late = _direction(chart["points"])
    codes = _code_facts(pareto(framed))
    hypotheses = rank_hypotheses(framed, spec)
    top = hypotheses[0] if hypotheses else {}
    single = str(top.get("cause") or "no_single_cause") != "no_single_cause"
    level = _clean_level(top.get("level"), single)
    previous = None
    if week > 1:
        prev_frame = with_bands(slice_through_story_week(frame, week - 1).copy())
        prev_frame.attrs["spec_estimable"] = _estimable(scenario, prev_frame)
        prev_ranked = rank_hypotheses(prev_frame, spec)
        prev_top = prev_ranked[0] if prev_ranked else {}
        prev_single = str(prev_top.get("cause") or "no_single_cause") != "no_single_cause"
        previous = (prev_single, _clean_level(prev_top.get("level"), prev_single))
    ratio = top.get("lift")
    if ratio is not None:
        try:
            ratio = float(ratio)
        except (TypeError, ValueError):
            ratio = None
        if ratio is not None and not math.isfinite(ratio):
            ratio = None
    cause_sentence = _cause_sentence(single, level, ratio, cause_plain(str(top.get("cause") or "")))
    summary = projection_summary(framed, top if single else {}, spec, promised, spec_estimable=estimable)
    after_chart = _plain_chart(p_chart(summary["frame"])) if summary["applied"] else None
    projection_sentence = _projection_sentence(
        applied=bool(summary["applied"]),
        before=float(summary["before"]["rate"]),
        after=float(summary["after"]["rate"]),
        level=level,
        estimable=estimable,
    )
    breaks = _breaks(framed, scenario, str(top.get("column") or ""))
    default_break = _default_break(breaks, str(top.get("column") or ""))
    tickets, plan_count = _tickets(scenario, top, level, week)
    rate_label = format_percent(float(overall["rate"]))
    range_label = f"{format_percent(float(overall['ci_low']))} to {format_percent(float(overall['ci_high']))}"
    count_label = f"{int(overall['k'])} of {int(overall['n'])}"
    noun = "share of reports" if not estimable else "invalid rate"
    rate_sentence = f"The {noun} this week is {rate_label} ({count_label})."
    rule1_sentence = _rule1_sentence(rule1_count)
    direction_head = _direction_head(direction, early, late)
    direction_sentence = f"{direction_head} {rule1_sentence}".strip()
    measure_sentence = "This file counts test runs." if estimable else "This file counts problem reports."
    decision = _decision(week, level, single, previous)
    unit = int(scenario.get("cost_per_invalid_usd", 85))
    cost = int(overall["k"]) * unit
    if week >= 4:
        held_runs = int(top.get("n") or 0) if single and summary["applied"] else 0
        quality_lines = list(
            quality_cost(
                runs=int(overall["n"]),
                invalids=int(overall["k"]),
                spec_rate=spec,
                held_runs=held_runs,
                internal_per_invalid_usd=unit,
                priced=estimable,
            ).lines
        )
    else:
        held_runs = 0
        quality_lines = []
    arrivals_text = _arrivals(scenario, week)
    complaint = with_gloss(str(scenario.get("complaint") or "").strip())
    device_line = _device_line(scenario)
    case_line = f"Case: {plain_case_label(str(scenario.get('title') or scenario.get('id') or 'case'))}. Week {week}."
    call_label = "Look harder" if (bool(overall["exceeds_spec"]) if estimable else single) else "Watch"
    notes = _notes(
        rate_sentence=rate_sentence,
        cause_sentence=cause_sentence,
        decision=decision,
        cost=cost,
        unit=unit,
        k=int(overall["k"]),
        estimable=estimable,
    )
    view = {
        "story_week": week,
        "estimable": estimable,
        "n": int(overall["n"]),
        "k": int(overall["k"]),
        "rate": float(overall["rate"]),
        "ci_low": float(overall["ci_low"]),
        "ci_high": float(overall["ci_high"]),
        "rate_label": rate_label,
        "range_label": range_label,
        "count_label": count_label,
        "rate_sentence": rate_sentence,
        "call_label": call_label,
        "rule1_count": int(rule1_count),
        "rule1_sentence": rule1_sentence,
        "direction": direction,
        "direction_head": direction_head,
        "direction_sentence": direction_sentence,
        "early_label": format_percent(early),
        "late_label": format_percent(late),
        "chart": chart,
        "after_chart": after_chart,
        "projection_applied": bool(summary["applied"]),
        "before_rate": float(summary["before"]["rate"]),
        "after_rate": float(summary["after"]["rate"]),
        "projection_sentence": projection_sentence,
        "pareto": codes["rows"],
        "code_shares": codes["shares"],
        "majority": codes["majority"],
        "majority_codes": codes["majority_codes"],
        "majority_phrase": codes["majority_phrase"],
        "top_code": codes["top_code"],
        "top_plain": codes["top_plain"],
        "single": single,
        "level": level,
        "cause": str(top.get("cause") or "no_single_cause"),
        "ratio": None if ratio is None else round(float(ratio), 2),
        "cause_sentence": cause_sentence,
        "breaks": breaks,
        "default_break": default_break,
        "tickets": tickets,
        "plan_ticket_count": plan_count,
        "promise_sentence": "",
        "measure_sentence": measure_sentence,
        "decision": decision,
        "complaint": complaint,
        "arrivals": arrivals_text,
        "device_line": device_line,
        "case_line": case_line,
        "glossary": _glossary(scenario),
        "fda": _is_fda(scenario),
        "maker_sentence": (
            f"The company that stands out in these counts is {level}."
            if single and str(top.get("cause") or "") == "reported_manufacturer"
            else ""
        ),
        "notes": notes,
        "cost": cost,
        "unit": unit,
        "held_runs": held_runs,
        "quality_lines": quality_lines,
        "mart_sentence": _mart_sentence(read_latest_week(str(scenario.get("id") or ""))) if week >= 4 else "",
        "window_sentence": (
            "The whole file is in hand."
            if whole
            else _window_sentence(week, whole_file=len(sliced) >= _dated_rows(frame) and week < 4)
        ),
    }
    from invalid_agent.ui.explore import explore_facts

    view["explore"] = explore_facts(
        frame,
        week,
        product_code=str(scenario.get("product_code") or ""),
        device=str(scenario.get("device") or "the device"),
        estimable=estimable,
        whole=whole,
    )
    if week >= 4:
        plan = build_plan(scenario, {"cause": str(top.get("cause") or "no_single_cause"), "level": level}, week)
        view["plan_chart"] = {
            "title": "Investigation plan — simulation, not for clinical use",
            "x_axis": "date",
            "y_axis": "task",
            "start": plan.get("start"),
            "horizon_days": int(plan.get("horizon_days") or 0),
            "tasks": [
                {
                    "id": task["id"],
                    "name": task["name"],
                    "owner": task.get("owner"),
                    "status": task.get("status"),
                    "depends_on": list(task.get("depends_on") or []),
                    "start": task["start"],
                    "end": task["end"],
                    "days": (
                        date.fromisoformat(str(task["end"])) - date.fromisoformat(str(task["start"]))
                    ).days,
                }
                for task in plan["tasks"]
            ],
        }
    return _jsonify(view)


def beat_lines(view: dict[str, Any], beat_id: str) -> list[str]:
    """The sentences for one part of the week. The page prints these and nothing wordier."""
    week = int(view["story_week"])
    if beat_id == "complaint":
        lines = [
            view["case_line"],
            view["measure_sentence"],
            view["device_line"],
            view["window_sentence"],
            "Ask the agent a question to start exploring. "
            "Try how many complaints are in the data so far, or which invalid categories rank from highest to lowest.",
        ]
    elif beat_id == "data":
        lines = [
            view["case_line"],
            view["window_sentence"],
            view["rate_sentence"],
            f"The likely range is {view['range_label']}. That is a 95% range. The model did not pick it.",
            f"This week's call is {view['call_label']}.",
            view.get("direction_head") or view["direction_sentence"],
            view["measure_sentence"],
        ]
    elif beat_id == "charts":
        lines = [
            view["case_line"],
            view["window_sentence"],
            "The bars rank the biggest invalid types first. The line adds them up.",
            view["direction_sentence"],
            "The red marks on the chart are those weeks.",
            view["cause_sentence"],
            _unreported_line(view),
        ]
    elif beat_id == "logged":
        lines = [
            view["case_line"],
            "Jira is the ticket list the team already uses. This page reads the plan. It does not create a live ticket.",
            _ticket_lines(view),
            "A confirmed insight is Your ticket 1, then Your ticket 2. On a real team this would go in Jira.",
        ]
    elif beat_id == "notes":
        lines = [
            view["case_line"],
            view["cause_sentence"],
            view["decision"],
            "The customer note does not claim we know the cause. The team note names the leading group. The leadership note adds the planning cost.",
        ]
    elif beat_id == "wrap":
        lines = [
            view["case_line"],
            "### What came in",
            view["arrivals"] or "Nothing new came in this week. The original complaint still stands.",
            "### What the counts say",
            view["rate_sentence"],
            view["direction_sentence"],
            view["cause_sentence"],
            "### What we recommend",
            view["decision"],
            view["projection_sentence"],
            (
                "This is the last week. The recommendation above is the pitch. It is written out here."
                if week >= 4
                else "Finish this page to unlock the next week. You cannot skip ahead."
            ),
        ]
    else:
        lines = [view["case_line"]]
    return [line for line in lines if str(line).strip()]


def _mart_sentence(mart: dict[str, Any] | None) -> str:
    if not mart:
        return ""
    rate = format_percent(float(mart["invalid_rate"]))
    try:
        days = int(mart["days"]) if mart.get("days") is not None else None
    except (TypeError, ValueError):
        days = None
    span = f" ({days} days)" if days is not None and days < 7 else ""
    return (
        f"Saved rate table, week starting {mart['week_start']}: "
        f"{int(mart['invalids'])} of {int(mart['runs'])} ({rate}){span}."
    )


def _estimable(scenario: dict[str, Any], frame: pd.DataFrame) -> bool:
    if scenario.get("denominator") == "reported_events":
        return False
    return bool(frame.attrs.get("spec_estimable", True))


def _plain_chart(chart: dict[str, Any]) -> dict[str, Any]:
    points = []
    for point in chart.get("points") or []:
        points.append(
            {
                "period": str(point.get("period")),
                "n": int(point["n"]),
                "k": int(point["k"]),
                "p": float(point["p"]),
                "lcl": float(point.get("lcl") or 0.0),
                "ucl": float(point.get("ucl") or 0.0),
                "p_bar": float(point.get("p_bar") or chart.get("p_bar") or 0.0),
            }
        )
    violations = []
    for hit in chart.get("violations") or []:
        violations.append(
            {
                "index": int(hit["index"]),
                "rule": int(hit["rule"]),
                "period": str(hit.get("period") or ""),
                "side": str(hit.get("side") or ""),
            }
        )
    return {"p_bar": float(chart.get("p_bar") or 0.0), "points": points, "violations": violations}


def _direction(points: list[dict[str, Any]]) -> tuple[str, float, float]:
    if not points:
        return "flat", 0.0, 0.0
    third = max(1, len(points) // 3)
    early = sum(float(point["p"]) for point in points[:third]) / third
    late = sum(float(point["p"]) for point in points[-third:]) / third
    if late > early * 1.25 and (late - early) >= 0.005:
        return "up", early, late
    if early > late * 1.25 and (early - late) >= 0.005:
        return "down", early, late
    return "flat", early, late


def _direction_head(direction: str, early: float, late: float) -> str:
    early_label = format_percent(early)
    late_label = format_percent(late)
    if direction == "up":
        return f"The later reports so far are higher ({late_label}) than the early reports ({early_label})."
    if direction == "down":
        return (
            f"The later reports so far are lower ({late_label}) than the early reports ({early_label}). "
            "The rate is not going up."
        )
    return (
        f"The later reports so far ({late_label}) are about the same as the early reports ({early_label}). "
        "The rate is not steadily going up."
    )


def _direction_sentence(direction: str, early: float, late: float, rule1_sentence: str) -> str:
    return f"{_direction_head(direction, early, late)} {rule1_sentence}".strip()


def _code_facts(rows: list[dict[str, Any]]) -> dict[str, Any]:
    plain_rows = []
    shares: dict[str, float] = {}
    for row in rows:
        code = str(row["code"])
        share = float(row["share"])
        shares[code] = share
        plain_rows.append(
            {
                "code": code,
                "plain": code_plain(code),
                "count": int(row["count"]),
                "share": share,
                "cumulative_share": float(row["cumulative_share"]),
            }
        )
    majority_codes: list[str] = []
    running = 0.0
    for row in plain_rows:
        majority_codes.append(row["code"])
        running += row["share"]
        if running >= 0.5:
            break
    phrase = _join_plain([code_plain(code) for code in majority_codes])
    return {
        "rows": plain_rows,
        "shares": shares,
        "majority": bool(majority_codes),
        "majority_codes": majority_codes,
        "majority_phrase": phrase,
        "top_code": plain_rows[0]["code"] if plain_rows else "",
        "top_plain": plain_rows[0]["plain"] if plain_rows else "",
    }


def _join_plain(parts: list[str]) -> str:
    if not parts:
        return ""
    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        return f"{parts[0]} and {parts[1]}"
    return ", ".join(parts[:-1]) + f", and {parts[-1]}"


def _cause_sentence(single: bool, level: str, ratio: float | None, cause: str) -> str:
    if not single:
        return "No single group stands out yet. We will not pretend we know the cause."
    if ratio is None:
        ratio_line = "The other rows had no invalids, so we do not quote how many times higher this group is."
    else:
        ratio_line = f"Its invalid share is about {ratio:.1f} times the share in the other rows."
    return f"The strongest group is {level} ({cause}). {ratio_line}"


def _projection_sentence(*, applied: bool, before: float, after: float, level: str, estimable: bool) -> str:
    noun = "share of reports" if not estimable else "invalid rate"
    if not applied:
        return (
            "No single group stood out enough to remove. "
            "There is no what-if number this week. "
            "We are not hiding a zero. There is nothing to take out."
        )
    before_label = format_percent(before)
    after_label = format_percent(after)
    sentence = (
        f"If we pretend the invalids in {level} never happened, "
        f"the {noun} on this file goes from {before_label} to {after_label}."
    )
    if after <= 0.0:
        sentence += (
            " The what-if is 0% because every invalid in this file sits in that group. "
            "Pretending those rows were fine leaves no invalids. "
            "That is not a real repair. Nobody has rerun the tests."
        )
    elif after < 0.0001:
        sentence += " The what-if is under 0.01%. That is a pretend cleanup of this same file, not a new test."
    else:
        sentence += " This is a pretend cleanup of this same file. It is not a new test, and it is not proof the problem is gone."
    return sentence


def _breaks(frame: pd.DataFrame, scenario: dict[str, Any], hypothesis_column: str) -> dict[str, Any]:
    labels = dict(scenario.get("strata_labels") or {})
    columns = [str(column) for column in (scenario.get("strata_columns") or [])]
    if not columns:
        columns = [column for column in ("reagent_lot", "instrument", "site", "software_version", "manufacturer") if column in frame.columns]
    if hypothesis_column and hypothesis_column not in columns and hypothesis_column in frame.columns:
        columns.append(hypothesis_column)
    found: dict[str, Any] = {}
    for column in columns:
        if column not in frame.columns:
            continue
        shown, hidden_n, hidden_k = _split_blank(stratified_rates(frame, column))
        found[column] = {
            "column": column,
            "label": str(labels.get(column) or column.replace("_", " ")),
            "rows": [
                {
                    "level": str(row["level"]),
                    "n": int(row["n"]),
                    "k": int(row["k"]),
                    "rate_label": format_percent(float(row["rate"])),
                }
                for row in shown
            ],
            "unreported_n": int(hidden_n),
            "unreported_k": int(hidden_k),
        }
    return found


def _split_blank(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int, int]:
    shown = []
    hidden_n = 0
    hidden_k = 0
    for row in rows:
        if str(row.get("level") or "").strip().upper() in _BLANK_LEVELS:
            hidden_n += int(row["n"])
            hidden_k += int(row["k"])
        else:
            shown.append(row)
    return shown, hidden_n, hidden_k


def _default_break(breaks: dict[str, Any], hypothesis_column: str) -> str:
    if hypothesis_column in breaks and breaks[hypothesis_column]["rows"]:
        return hypothesis_column
    best = ""
    best_rows = -1
    for column, payload in breaks.items():
        count = len(payload["rows"])
        if count > best_rows:
            best = column
            best_rows = count
    if best:
        return best
    return next(iter(breaks), "")


def _ticket_lines(view: dict[str, Any]) -> str:
    rows = view.get("tickets") or []
    if not rows:
        return "No plan ticket is in progress this week."
    return " ".join(
        f"{row['key']} — {row['name']} ({row['status']}, {row['owner']})." for row in rows
    )


def _unreported_line(view: dict[str, Any]) -> str:
    breaks = view.get("breaks") or {}
    hidden = sum(int(payload.get("unreported_n") or 0) for payload in breaks.values())
    if hidden <= 0:
        return "Rows with a blank lot or a blank name are left out of the ranking. A blank is not a cause."
    return (
        "Some rows have no lot, brand, or company name. "
        "Those blanks are left out of the table and out of the ranking. "
        "A blank is not a cause."
    )


def _tickets(
    scenario: dict[str, Any],
    top: dict[str, Any],
    level: str,
    story_week: int,
) -> tuple[list[dict[str, str]], int]:
    cleaned = dict(top)
    cleaned["level"] = level
    cleaned["cause"] = str(top.get("cause") or "no_single_cause")
    full = build_plan(scenario, cleaned, week=4)
    current = build_plan(scenario, cleaned, week=story_week)
    keys = {str(task["id"]): f"INV-{index}" for index, task in enumerate(full["tasks"], start=1)}
    shown: list[dict[str, str]] = []
    for task in current["tasks"]:
        slot = 1 if int(task["sim_week"]) <= 1 else int(task["sim_week"])
        if slot > story_week or task["status"] == "To Do":
            continue
        shown.append(
            {
                "key": keys[str(task["id"])],
                "name": _plain_task_name(str(task["name"])),
                "owner": str(task["owner"]),
                "status": str(task["status"]),
            }
        )
    return shown, len(full["tasks"])


def _rule1_sentence(count: int) -> str:
    noun = "week" if int(count) == 1 else "weeks"
    return f"This chart counts {int(count)} {noun} far above the usual rate."


def _is_fda(scenario: dict[str, Any]) -> bool:
    code = str(scenario.get("product_code") or "").upper()
    return str(scenario.get("denominator") or "") == "reported_events" or code in {"OOI", "JJE"}


def _glossary(scenario: dict[str, Any]) -> str:
    if not _is_fda(scenario):
        return ""
    code = str(scenario.get("product_code") or "").upper()
    lines = ["MAUDE is the FDA's public database of device problem reports."]
    if code == "OOI":
        lines.append("OOI means machines that run many nucleic-acid tests at once.")
    elif code == "JJE":
        lines.append("JJE means clinical chemistry analyzers, the machines that measure chemicals in blood.")
    return " ".join(lines)


def _plain_task_name(name: str) -> str:
    text = name.replace(
        "Fishbone review across QA, R&D, and Manufacturing",
        "Sort possible causes into groups (a fishbone diagram sorts possible causes) with quality checks, research, and manufacturing",
    )
    text = text.replace("Containment decision", "Decide on stopping the bad units")
    text = text.replace("Execute containment", "Carry out stopping the bad units")
    text = text.replace("Retest the next-best stratum", "Check the next-best group again")
    text = text.replace("Retest", "Check again")
    text = text.replace("strata", "groups")
    text = text.replace("stratum", "group")
    text = text.replace("5 Whys on the top branch", "Ask why five times on the top cause")
    text = text.replace("run denominator", "count of tests that were run")
    for key, phrase in (
        ("bad_reagent_lot", "a bad reagent lot"),
        ("drifting_instrument", "an instrument that is drifting"),
        ("site_temperature", "site temperature"),
        ("software_version", "a software version"),
        ("preanalytical_hemolysis", "a sample-quality problem"),
        ("user_process_error", "how people ran the test"),
        ("reported_manufacturer", "the company that made the device"),
        ("reported_brand", "the brand name"),
        ("no_single_cause", "no single cause"),
    ):
        text = text.replace(key, phrase)
    return text


def _decision(week: int, level: str, single: bool, previous: tuple[bool, str] | None) -> str:
    who = level if single else "no single group"
    if week >= 4:
        if single:
            return f"We recommend holding {level}. We do not hold every group on this file."
        return "We do not hold one group. No group stood out enough. We keep the case open and ask for a wider look."
    if previous is None:
        return f"We opened the case. The leading read is {who}."
    prev_single, prev_level = previous
    if single and prev_single and prev_level == level:
        return f"The leading group is still {level}. The new notes do not change the counts."
    if single and prev_single:
        return f"The leading group changed from {prev_level} to {level}. We follow the counts, not a side note."
    if single and not prev_single:
        return f"A leading group showed up: {level}. Last week no single group stood out."
    if prev_single:
        return f"Last week's leading group was {prev_level}. This week's slice does not keep a single group."
    return "No single group stands out this week, same as last week. We will not pretend we know the cause."


def _notes(
    *,
    rate_sentence: str,
    cause_sentence: str,
    decision: str,
    cost: int,
    unit: int,
    k: int,
    estimable: bool,
) -> dict[str, str]:
    share_note = (
        ""
        if estimable
        else " Do not quote this number as a test-run rate. It is a share of problem reports."
    )
    return {
        "customer": (
            f"Hello. {rate_sentence}{share_note} We have not confirmed a cause. {decision} "
            "We are not asking you to stop every test."
        ),
        "internal": (
            f"Team note. {rate_sentence} {cause_sentence} {decision} "
            "A new note from a person does not get its own score. The counts do."
        ),
        "leadership": (
            f"Leadership note. {rate_sentence} {cause_sentence} {decision} "
            f"The planning cost is ${cost} ({k} invalids at ${unit} each). "
            "That dollar figure is a planning assumption, not an invoice."
        ),
    }


_WHO_SPOKE = {
    "customer": "a customer",
    "qa": "quality checks (QA), from the internal team",
    "r&d": "the research team (R&D), from the internal team",
    "manufacturing": "the manufacturing team",
    "management": "management",
}


def _arrivals(scenario: dict[str, Any], story_week: int) -> str:
    weeks = (0, 1) if story_week == 1 else (int(story_week),)
    parts: list[str] = []
    for item in scenario.get("injections") or []:
        try:
            item_week = int(item.get("week", -1))
        except (TypeError, ValueError):
            continue
        if item_week not in weeks:
            continue
        source = str(item.get("source") or "update").strip()
        who = _WHO_SPOKE.get(source.casefold(), source)
        if who not in parts:
            parts.append(who)
    if not parts:
        return ""
    return with_gloss("What came in this week: " + "; ".join(parts) + ".")


def _device_line(scenario: dict[str, Any]) -> str:
    """The case line above already glosses OOI, JJE and MAUDE once."""
    device = str(scenario.get("device") or "the device")
    return f"Device: {device}."


def _dated_rows(frame: pd.DataFrame) -> int:
    if frame.empty or "date" not in frame.columns:
        return len(frame)
    dates = pd.to_datetime(frame["date"], errors="coerce")
    counted = int(dates.notna().sum())
    return counted or len(frame)


def _window_sentence(week: int, *, whole_file: bool = False) -> str:
    if week >= 4 or whole_file:
        return f"Here is the data we have as of week {week}."
    return f"Here is the data we have as of week {week}. New data arrives as we go week by week."


def _clean_level(level: Any, single: bool) -> str:
    text = str(level or "").strip()
    if not single or text.lower() in {"", "none", "nan"}:
        return "the leading group"
    return text


def _jsonify(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _jsonify(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonify(item) for item in value]
    if isinstance(value, bool) or value is None:
        return value
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        try:
            value = value.item()
        except Exception:
            return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        return float(value)
    if isinstance(value, int):
        return int(value)
    return value
