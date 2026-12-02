from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from invalid_agent.config import WEEK1_GROQ_FALLBACK, load_settings
from invalid_agent.ui.audit import show_me_fact
from invalid_agent.ui.plain import code_gloss, code_plain
from invalid_agent.ui.week1 import _mentions, _pair_names_its_company, _segments

_CODE = re.compile(r"\binv-[a-z]+\b", re.I)
_PCT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|percent)", re.I)
_N_OF_M = re.compile(r"(\d[\d,]*)\s*(?:of|/|out of)\s*(\d[\d,]*)", re.I)
_NOT = re.compile(r"n't|\b(?:not|no|neither)\b|(?<!inv-)\bnor\b", re.I)
_COMPLETE_TIMEOUT = 30.0

_PARETO_RUBRIC = (
    "You answer from the table only. Python already computed every count. "
    "The week goal is met only when the user names, for every flagged company, "
    "the codes that bring that company under 1%. "
    "When the table marks a tie, any one of the tied codes fills that slot. "
    "An extra code, or a company that is not flagged, does not meet the goal. "
    "A question does not meet the goal. Answer it from the table. "
    "Write the reply in your own words, then one JSON object on its own line: "
    '{"meets_goal": false, "reason": "short", "companies": []}. '
    "Do not write YEP, CLOSE, NOT QUITE, GOOD QUESTION, Remember, or Jira. "
    "Do not praise the user. Do not invent a percent or a count. "
    "Lead with the computed numbers in one plain sentence. "
    "Do not say the document fails to state something. Do not repeat a gloss."
)
_RESPONSE_RUBRIC = (
    "You answer from the table only. Python already computed every issue. "
    "The week goal is met only when the user covers every company and issue code, "
    "and the branch, the simulated note, and the ticket agree with that row. "
    "A question does not meet the goal. Answer it from the table. "
    "Write the reply in your own words, then one JSON object on its own line: "
    '{"meets_goal": false, "reason": "short", "companies": []}. '
    "Do not write YEP, CLOSE, NOT QUITE, GOOD QUESTION, Remember, or Jira. "
    "Do not praise the user. Do not invent a percent or a count. "
    "Lead with the computed numbers in one plain sentence. "
    "Do not say the document fails to state something. Do not repeat a gloss."
)
_CLOSE_RUBRIC = (
    "You answer from the table only. Python already computed every close-out. "
    "The week goal is met only when the user covers every flagged company and "
    "the root cause, the corrective action, and the public statement agree with that row. "
    "A question does not meet the goal. Answer it from the table. "
    "Write the reply in your own words, then one JSON object on its own line: "
    '{"meets_goal": false, "reason": "short", "companies": []}. '
    "Do not write YEP, CLOSE, NOT QUITE, GOOD QUESTION, Remember, or Jira. "
    "Do not praise the user. Do not invent a percent or a count. "
    "Lead with the computed numbers in one plain sentence. "
    "Do not say the document fails to state something. Do not repeat a gloss."
)
_CLAIM = re.compile(
    r">\s*1\b|\btoo\b(?!\s+few)|\b(?:under|below|over|above|exceeds?|flagged|also)\b|\b(?:more|greater) than\b",
    re.I,
)
_EXTRA = re.compile(r"\btoo\b(?!\s+few)|\b(?:flagged|also)\b|\bin the set\b", re.I)


@dataclass(frozen=True)
class WeekVerdict:
    text: str
    meets_goal: bool
    reason: str
    companies: tuple[str, ...]


def _named_bundle(message: str, facts: dict[str, Any]) -> dict[str, Any] | None:
    lowered = " ".join(str(message or "").casefold().split())
    for bundle in facts.get("cause_sets") or []:
        name = str(bundle.get("name") or "")
        if name and name.casefold() in lowered:
            return bundle
    return None


def _named_issue(message: str, facts: dict[str, Any]) -> dict[str, Any] | None:
    lowered = " ".join(str(message or "").casefold().split())
    for issue in facts.get("issues") or []:
        company = str(issue.get("company") or "")
        code = str(issue.get("code") or "")
        if company and company.casefold() in lowered and code and code.casefold() in lowered:
            return issue
    return None


def _named_closeout(message: str, facts: dict[str, Any]) -> dict[str, Any] | None:
    lowered = " ".join(str(message or "").casefold().split())
    for row in facts.get("closeouts") or []:
        name = str(row.get("company") or "")
        if name and name.casefold() in lowered:
            return row
    return None


def _flagged_sentence(facts: dict[str, Any]) -> str:
    names = [str(row.get("name") or "") for row in facts.get("flagged") or [] if row.get("name")]
    if not names:
        return "No company with enough reports is over 1%."
    if len(names) == 1:
        return f"{names[0]} is over 1%."
    if len(names) == 2:
        return f"{names[0]} and {names[1]} are over 1%."
    return f"{', '.join(names[:-1])}, and {names[-1]} are over 1%."


def _small_company_sentence(facts: dict[str, Any]) -> str:
    rows = [
        row
        for row in facts.get("companies") or []
        if not row.get("enough") and row.get("name")
    ]
    if not rows:
        return "No company has too few reports to judge."

    def one(row: dict[str, Any]) -> str:
        share = float(row.get("share") or 0) * 100
        return f"{row['name']} ({int(row['invalid'])}/{int(row['total'])} = {share:.2f}%)"

    names = [one(row) for row in rows]
    if len(names) == 1:
        return f"{names[0]} has too few reports to judge."
    if len(names) == 2:
        return f"{names[0]} and {names[1]} have too few reports to judge."
    return f"{', '.join(names[:-1])}, and {names[-1]} have too few reports to judge."


def chip_reply(message: str, facts: dict[str, Any], step_id: str, *, revealed: bool = True) -> str | None:
    """Answer a suggested chip from the table. A chip never gets the mismatch line."""
    from invalid_agent.ui.audit import prompts_for

    cleaned = " ".join(str(message or "").casefold().split()).rstrip("?.")
    known = {" ".join(prompt.casefold().split()).rstrip("?.") for prompt in prompts_for(step_id, facts)}
    if cleaned not in known:
        return None
    bundle = _named_bundle(cleaned, facts)
    if bundle and "under 1" in cleaned and "cause" in cleaned:
        parts = [code_gloss(str(cause["code"])) for cause in bundle.get("causes") or []]
        if parts:
            return f"{bundle['name']} needs {' and '.join(parts)} to get under 1%."
    if bundle and "biggest invalid" in cleaned:
        rows = list(bundle.get("pareto") or [])
        if rows:
            top = rows[0]
            code = str(top.get("code") or "")
            return (
                f"The biggest invalid category for {bundle['name']} is "
                f"{code_gloss(code)}, {int(top.get('count') or 0)} reports."
            )
    if "how many" in cleaned and ("complaint" in cleaned or "report" in cleaned or "dataset" in cleaned):
        from invalid_agent.ui.explore import total_answer

        return total_answer(facts)
    if "which companies are over 1" in cleaned:
        from invalid_agent.ui.explore import threshold_sentence

        return threshold_sentence(facts)
    if "too few" in cleaned:
        return _small_company_sentence(facts)
    issue = _named_issue(cleaned, facts)
    if issue and "root cause" in cleaned:
        plain = code_gloss(str(issue.get("code") or ""))
        return (
            f"The most likely root cause for {issue['company']} is {plain}. "
            f"It points at the {issue.get('branch') or 'unassigned'} branch."
        )
    if issue and "co-reported" in cleaned:
        others = [str(item) for item in (issue.get("co_reported") or []) if str(item).strip()]
        plain = code_gloss(str(issue.get("code") or ""))
        if not others:
            return f"{issue['company']}'s reports coded {plain} carry no other label."
        return (
            f"The labels co-reported with {issue['company']}'s reports coded {plain} "
            f"are {', '.join(others)}."
        )
    if "projected" in cleaned and "invalid share" in cleaned:
        if not revealed:
            return "The close-out finding stays off this page until Show me."
        rows = list(facts.get("closeouts") or [])
        if rows:
            parts = [
                f"{row['company']} {float(row.get('projected') or 0) * 100:.2f}%"
                for row in rows
            ]
            return "Projected invalid share after the fix: " + ", ".join(parts) + "."
    if "plan" in cleaned and "under 1" in cleaned:
        if not revealed:
            return "The close-out finding stays off this page until Show me."
        row = _named_closeout(cleaned, facts)
        if row:
            projected = float(row.get("projected") or 0) * 100
            standing = "gets under 1%" if row.get("under") else "stays over 1%"
            return f"{row['company']}'s plan {standing}. The projected invalid share is {projected:.2f}%."
    _finding, sentence = show_me_fact({"explore": facts}, step_id)
    return sentence or "The table did not load."


def _open_question(message: str, facts: dict[str, Any], step_id: str) -> str | None:
    """A free-text question about one company's causes, answered from the table."""
    raw = str(message or "").strip()
    cleaned = " ".join(raw.casefold().split()).rstrip("?.")
    if "?" not in raw and not re.match(r"^(which|what|how|does|name|is|are)\b", cleaned):
        return None
    if step_id != "pareto":
        return None
    bundle = _named_bundle(cleaned, facts)
    if not bundle:
        return None
    if "biggest" in cleaned or "invalid category" in cleaned:
        rows = list(bundle.get("pareto") or [])
        if not rows:
            return None
        top = rows[0]
        code = str(top.get("code") or "")
        return (
            f"The biggest invalid category for {bundle['name']} is "
            f"{code_gloss(code)}, {int(top.get('count') or 0)} reports."
        )
    if "cause" in cleaned or "under 1" in cleaned:
        parts = [code_gloss(str(cause["code"])) for cause in bundle.get("causes") or [] if cause.get("code")]
        if parts:
            return f"{bundle['name']} needs {' and '.join(parts)} to get under 1%."
    return None


def _drop_hedges(text: str) -> str:
    kept = []
    for sentence in re.split(r"(?<=[.!?])\s+", str(text or "").strip()):
        if re.search(r"does not explicitly|not explicitly state|the document does not", sentence, re.I):
            continue
        kept.append(sentence)
    return " ".join(kept).strip()


def judge_week(message: str, view: dict[str, Any], client: Any | None, step_id: str) -> WeekVerdict:
    facts = view.get("explore") or {}
    if step_id not in {"pareto", "responses", "closeout"}:
        return _python(message, facts, step_id, "no week", revealed=bool(view.get("revealed", True)))
    canned = chip_reply(message, facts, step_id, revealed=bool(view.get("revealed", True)))
    if canned:
        return WeekVerdict(canned, False, "chip", ())
    direct = _open_question(message, facts, step_id)
    if direct:
        return WeekVerdict(direct, False, "question", ())
    if client is None:
        return _python(message, facts, step_id, "no model", revealed=bool(view.get("revealed", True)))
    raw = _complete(client, message, facts, step_id, view)
    if raw is None:
        fallback = _fallback_client(client)
        if fallback is not None:
            raw = _complete(fallback, message, facts, step_id, view)
            _copy_failure(client, fallback)
    revealed = bool(view.get("revealed", True))
    if not raw:
        return _with_failure(_python(message, facts, step_id, "model down", revealed=revealed), client)
    parsed = _parse(raw)
    if parsed is None:
        return _with_failure(_python(message, facts, step_id, "unparsed", revealed=revealed), client)
    prose, payload = parsed
    return _guard(message, facts, step_id, prose, payload, revealed=revealed)


def compact_table(facts: dict[str, Any], step_id: str, *, revealed: bool = True) -> str:
    if step_id == "pareto":
        return _pareto_table(facts, revealed=revealed)
    if step_id == "responses":
        return _response_table(facts)
    return _close_table(facts, revealed=revealed)


def python_sentence(message: str, facts: dict[str, Any], step_id: str, *, revealed: bool = True) -> str:
    if not str(message or "").strip():
        return "Type a question, or type what you think the screen is saying."
    from invalid_agent.ui.explore import match_intent, threshold_sentence, total_answer

    intent = match_intent(message) if facts else None
    if intent == "total" and "total" in facts:
        return total_answer(facts)
    if intent == "threshold" and facts.get("companies"):
        return threshold_sentence(facts)
    if not revealed and step_id == "closeout":
        return "The close-out finding stays off this page until Show me."
    _finding, sentence = show_me_fact({"explore": facts}, step_id)
    if not revealed and step_id == "pareto":
        sentence = re.sub(r", projected share [0-9.]+%", "", sentence)
    return sentence or "The table did not load."


def _pareto_table(facts: dict[str, Any], *, revealed: bool = True) -> str:
    lines = ["company | code | count | in the set that gets under 1%"]
    for bundle in facts.get("cause_sets") or []:
        chosen = {str(cause["code"]) for cause in bundle.get("causes") or []}
        tied = {str(code) for code in bundle.get("tied") or []}
        for row in bundle.get("pareto") or []:
            code = str(row["code"])
            mark = "tie" if code in tied else ("yes" if code in chosen else "no")
            lines.append(f"{bundle['name']} | {code} | {int(row['count'])} | {mark}")
        if revealed:
            projected = float(bundle.get("projected") or 0) * 100
            lines.append(f"{bundle['name']} projected {projected:.2f}%")
    return "\n".join(lines)


def _response_table(facts: dict[str, Any]) -> str:
    lines = ["company | code | count | branch"]
    for issue in facts.get("issues") or []:
        lines.append(
            f"{issue['company']} | {issue['code']} | {int(issue.get('count') or 0)} | {issue['branch']}"
        )
    return "\n".join(lines)


def _close_table(facts: dict[str, Any], *, revealed: bool = True) -> str:
    header = "company | causes | share"
    if revealed:
        header += " | projected"
    lines = [header]
    for row in facts.get("closeouts") or []:
        share = float(row["share"]) * 100
        causes = ", ".join(str(code) for code in row.get("causes") or [])
        if revealed:
            projected = float(row["projected"]) * 100
            lines.append(f"{row['company']} | {causes} | {share:.2f}% | {projected:.2f}%")
        else:
            lines.append(f"{row['company']} | {causes} | {share:.2f}%")
    return "\n".join(lines)


def _python(
    message: str,
    facts: dict[str, Any],
    step_id: str,
    reason: str,
    *,
    revealed: bool = True,
) -> WeekVerdict:
    return WeekVerdict(python_sentence(message, facts, step_id, revealed=revealed), False, reason, ())


def _rows(facts: dict[str, Any]) -> list[dict[str, Any]]:
    return [row for row in facts.get("companies") or [] if str(row.get("name") or "").strip()]


def _runs(message: str, rows: list[dict[str, Any]]) -> dict[str, list[str]]:
    runs: dict[str, list[str]] = {}
    current: str | None = None
    for part in _segments(message):
        names = list(dict.fromkeys(name for _start, _end, name in _mentions(part, rows)))
        if len(names) > 1:
            for name in names:
                runs.setdefault(name, []).append(part)
            current = names[-1]
            continue
        if len(names) == 1:
            current = names[0]
        if current is None:
            continue
        runs.setdefault(current, []).append(part)
    return runs


def _known_codes(facts: dict[str, Any]) -> set[str]:
    found: set[str] = set()
    for bundle in facts.get("cause_sets") or []:
        for row in bundle.get("pareto") or []:
            found.add(str(row["code"]))
        for cause in bundle.get("causes") or []:
            found.add(str(cause["code"]))
        for code in bundle.get("tied") or []:
            found.add(str(code))
    for issue in facts.get("issues") or []:
        found.add(str(issue["code"]))
    for row in facts.get("closeouts") or []:
        for code in row.get("causes") or []:
            found.add(str(code))
    return {code for code in found if code}


def _stamp(message: str, codes: set[str]) -> str:
    pairs: list[tuple[str, str]] = []
    for code in codes:
        plain = code_plain(code).casefold()
        core = re.sub(r"^(?:a|an|the)\s+", "", plain.split("(")[0].strip())
        for phrase in (plain, core):
            if phrase:
                pairs.append((phrase, code))
    pairs.sort(key=lambda item: len(item[0]), reverse=True)
    text = str(message or "")
    for phrase, code in pairs:
        text = re.sub(re.escape(phrase), code, text, flags=re.I)
    return text


def _stands(parts: list[str], name: str, rows: list[dict[str, Any]]) -> bool:
    mentioned = [part for part in parts if any(hit == name for _start, _end, hit in _mentions(part, rows))]
    return any(_NOT.search(part) is None for part in mentioned)


def _claimed_codes(parts: list[str]) -> set[str]:
    found: set[str] = set()
    for part in parts:
        if _NOT.search(part):
            continue
        found.update(code.upper() for code in _CODE.findall(part))
    return found


def _code_gap(
    runs: dict[str, list[str]], groups: list[dict[str, Any]], rows: list[dict[str, Any]]
) -> tuple[list[str], list[str]]:
    missing: list[str] = []
    wrong: list[str] = []
    required: set[str] = set()
    for group in groups:
        name = str(group["name"])
        required.add(name)
        parts = runs.get(name) or []
        claimed = _claimed_codes(parts)
        causes = {str(code).upper() for code in group["causes"]}
        tied = {str(code).upper() for code in group.get("tied") or []}
        if tied:
            ok = bool(claimed & tied) and (causes - tied) <= claimed
        else:
            ok = bool(causes) and causes <= claimed
        if not _stands(parts, name, rows) or not ok:
            missing.append(name)
        if claimed - causes - tied:
            wrong.append(name)
    for name, parts in runs.items():
        if name in required:
            continue
        if _claimed_codes(parts):
            wrong.append(name)
            continue
        for part in parts:
            if not any(hit == name for _start, _end, hit in _mentions(part, rows)):
                continue
            if _NOT.search(part):
                continue
            if _EXTRA.search(part):
                wrong.append(name)
                break
    return missing, wrong


def _pareto_groups(facts: dict[str, Any]) -> list[dict[str, Any]]:
    groups = []
    for bundle in facts.get("cause_sets") or []:
        groups.append(
            {
                "name": bundle["name"],
                "causes": [cause["code"] for cause in bundle.get("causes") or []],
                "tied": list(bundle.get("tied") or []),
            }
        )
    return groups


def _issue_groups(facts: dict[str, Any]) -> list[dict[str, Any]]:
    by_company: dict[str, list[str]] = {}
    for issue in facts.get("issues") or []:
        by_company.setdefault(str(issue["company"]), []).append(str(issue["code"]))
    return [{"name": name, "causes": codes, "tied": []} for name, codes in by_company.items()]


def _company_gap(runs: dict[str, list[str]], required: set[str], rows: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    missing: list[str] = []
    wrong: list[str] = []
    for row in rows:
        name = str(row["name"])
        parts = runs.get(name) or []
        if name in required and not _stands(parts, name, rows):
            missing.append(name)
        if name in required:
            continue
        for part in parts:
            if not any(hit == name for _start, _end, hit in _mentions(part, rows)):
                continue
            if _NOT.search(part):
                continue
            if _CLAIM.search(part):
                wrong.append(name)
                break
    return missing, wrong


def _gap_line(step_id: str) -> str:
    if step_id == "pareto":
        return "That doesn't match the cause sets that get each company under 1% yet. Check the charts."
    if step_id == "responses":
        return "That doesn't match the companies and issue codes yet. Check the notes."
    return "That doesn't match the companies in the close-out yet. Check the statements."


def _shares(facts: dict[str, Any]) -> set[str]:
    shares = {"1", "1.0", "1.00"}

    def add(value: Any) -> None:
        if value is None:
            return
        pct = float(value) * 100
        shares.add(f"{pct:.2f}")
        shares.add(f"{pct:.1f}")

    for row in facts.get("companies") or []:
        add(row.get("share"))
    if facts.get("invalid_share") is not None:
        add(facts.get("invalid_share"))
    for bundle in facts.get("cause_sets") or []:
        add(bundle.get("projected"))
    for row in facts.get("closeouts") or []:
        add(row.get("share"))
        add(row.get("projected"))
    return shares


def _pairs(facts: dict[str, Any]) -> set[tuple[int, int]]:
    pairs: set[tuple[int, int]] = set()
    if facts.get("total") is not None and facts.get("invalid_total") is not None:
        pairs.add((int(facts["invalid_total"]), int(facts["total"])))
    for row in facts.get("companies") or []:
        pairs.add((int(row["invalid"]), int(row["total"])))
    for bundle in facts.get("cause_sets") or []:
        invalid = int(bundle.get("invalid") or 0)
        total = int(bundle.get("total") or 0)
        for row in list(bundle.get("pareto") or []) + list(bundle.get("causes") or []):
            count = int(row["count"])
            pairs.add((count, invalid))
            pairs.add((count, total))
    return pairs


def _numbers_ok(prose: str, facts: dict[str, Any]) -> bool:
    if any(value not in _shares(facts) for value in _PCT.findall(prose)):
        return False
    rows = _rows(facts)
    pairs = _pairs(facts)
    for match in _N_OF_M.finditer(prose):
        total = int(match.group(2).replace(",", ""))
        pair = (int(match.group(1).replace(",", "")), total)
        if total < 100 and not _pair_names_its_company(prose, match.start(), total, rows):
            continue
        if pair not in pairs:
            return False
    return True


def _guard(
    message: str,
    facts: dict[str, Any],
    step_id: str,
    prose: str,
    payload: dict[str, Any],
    *,
    revealed: bool = True,
) -> WeekVerdict:
    meets = payload.get("meets_goal") is True or str(payload.get("meets_goal")).strip().casefold() == "true"
    reason = str(payload.get("reason") or "").strip()
    if not _numbers_ok(prose, facts):
        return WeekVerdict(python_sentence(message, facts, step_id, revealed=revealed), False, "invented number", ())
    if not meets:
        plain = _drop_hedges(prose) or python_sentence(message, facts, step_id, revealed=revealed)
        return WeekVerdict(plain, False, reason, ())
    rows = _rows(facts)
    stamped = _stamp(message, _known_codes(facts))
    runs = _runs(stamped, rows)
    if step_id == "closeout":
        required = {str(row["company"]) for row in facts.get("closeouts") or []}
        missing, wrong = _company_gap(runs, required, rows)
        ready = bool(required)
    else:
        groups = _pareto_groups(facts) if step_id == "pareto" else _issue_groups(facts)
        missing, wrong = _code_gap(runs, groups, rows)
        ready = bool(groups)
    if not ready or missing or wrong:
        return WeekVerdict(_gap_line(step_id), False, "entity set", ())
    return WeekVerdict(prose, True, reason, tuple(str(row["name"]) for row in rows if str(row["name"]) in runs))


def _user_prompt(message: str, facts: dict[str, Any], step_id: str, view: dict[str, Any] | None = None) -> str:
    from invalid_agent.ui.chart_talk import chart_brief, chart_extra
    from invalid_agent.ui.prompt_budget import fit_user

    payload = view or {"explore": facts, "story_week": {"pareto": 2, "responses": 3, "closeout": 4}.get(step_id, 1)}
    revealed = bool((view or {}).get("revealed"))
    return fit_user(
        _rubric(step_id),
        [
            f"Table:\n{compact_table(facts, step_id, revealed=revealed)}",
            chart_brief(payload, revealed=revealed),
            chart_extra(payload),
        ],
        message,
    )


def _rubric(step_id: str) -> str:
    return {"pareto": _PARETO_RUBRIC, "responses": _RESPONSE_RUBRIC, "closeout": _CLOSE_RUBRIC}[step_id]


def _effort(client: Any) -> str:
    model = str(getattr(client, "model", "") or "")
    if model.startswith("openai/"):
        return "low"
    return "none"


def _failure_note(client: Any) -> str:
    from invalid_agent.llm import failure_caption

    return failure_caption(str(getattr(client, "last_failure", "") or ""))


def _copy_failure(client: Any, fallback: Any) -> None:
    reason = str(getattr(fallback, "last_failure", "") or "").strip()
    if reason and not str(getattr(client, "last_failure", "") or "").strip():
        try:
            client.last_failure = reason
        except Exception:
            return


def _with_failure(verdict: WeekVerdict, client: Any) -> WeekVerdict:
    note = _failure_note(client)
    if not note or note in verdict.text:
        return verdict
    return WeekVerdict(f"{verdict.text} {note}", verdict.meets_goal, verdict.reason, verdict.companies)


def _complete(client: Any, message: str, facts: dict[str, Any], step_id: str, view: dict[str, Any] | None = None) -> str | None:
    from invalid_agent.llm import safe_call_reason

    try:
        text = client.complete(
            system=_rubric(step_id),
            user=_user_prompt(message, facts, step_id, view),
            temperature=0,
            reasoning_effort=_effort(client),
            timeout=_COMPLETE_TIMEOUT,
        )
    except Exception as exc:
        try:
            client.last_failure = safe_call_reason(exc)
        except Exception:
            pass
        return None
    return str(text or "")


def _fallback_client(client: Any) -> Any | None:
    model = str(getattr(client, "model", "") or "")
    if model == WEEK1_GROQ_FALLBACK:
        return None
    settings = load_settings()
    if not settings.groq_api_key:
        return None
    from invalid_agent.llm import GroqLLM

    try:
        return GroqLLM(settings.groq_api_key, WEEK1_GROQ_FALLBACK)
    except Exception:
        return None


def _parse(raw: str) -> tuple[str, dict[str, Any]] | None:
    text = re.sub(r"<think>.*?</think>", "", str(raw or ""), flags=re.DOTALL).strip()
    decoder = json.JSONDecoder()
    start = text.rfind("{")
    while start >= 0:
        try:
            payload, _end = decoder.raw_decode(text[start:])
        except json.JSONDecodeError:
            start = text.rfind("{", 0, start)
            continue
        if isinstance(payload, dict) and "meets_goal" in payload:
            prose = re.sub(r"```(?:json)?\s*$", "", text[:start]).strip()
            if not prose:
                prose = str(payload.get("reply") or payload.get("text") or "").strip()
            if not prose:
                return None
            return prose, payload
        start = text.rfind("{", 0, start)
    return None
