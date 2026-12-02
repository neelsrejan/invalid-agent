"""JJE field-invalid audit. Four weeks, one page each, the whole file in hand.

Weeks are steps in the investigation. They do not hide later rows.
"""

from __future__ import annotations

import re
from typing import Any

import pandas as pd

from invalid_agent.data.mapping import INVALID_LABELS, normalize_label
from invalid_agent.ui.plain import code_gloss, code_plain, gloss_tail

THRESHOLD = 0.01
MIN_REPORTS = 100
_SHORT = (
    ("BINDING SITE", "The Binding Site"),
    ("ROCHE", "Roche"),
    ("SIEMENS", "Siemens"),
    ("ABBOTT", "Abbott Labs"),
    ("BECKMAN", "Beckman"),
    ("ORTHO", "Ortho"),
)
_BRANCH = {
    "INV-MECH": "Machine",
    "INV-SW": "Method",
    "INV-NOR": "Material",
    "INV-CAL": "Measurement",
    "INV-USR": "Man",
}


def short_name(raw: str) -> str:
    import unicodedata

    text = unicodedata.normalize("NFKD", str(raw or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.upper()
    text = re.sub(r"[^A-Z0-9 ]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    # "BIOM RIEUX" is bioMerieux after a space was substituted for e-acute.
    text = text.replace("BIOM RIEUX", "BIOMERIEUX")
    for needle, label in _SHORT:
        if re.search(rf"\b{needle}\b", text):
            return label
    cleaned = " ".join(text.split())
    return cleaned.title() if cleaned else "Unreported"


def company_table(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """One row per company. Share is invalid rows divided by total rows."""
    if frame is None or frame.empty:
        return []
    if "manufacturer" not in frame.columns and "manufacturer_name" not in frame.columns:
        return []
    names = _names(frame)
    codes = _codes(frame)
    buckets: dict[str, dict[str, int]] = {}
    for name, code in zip(names, codes):
        label = short_name(name)
        bucket = buckets.setdefault(label, {"total": 0, "invalid": 0})
        bucket["total"] += 1
        if str(code or "").strip():
            bucket["invalid"] += 1
    rows = []
    for label, bucket in buckets.items():
        total = int(bucket["total"])
        invalid = int(bucket["invalid"])
        share = (invalid / total) if total else 0.0
        enough = total >= MIN_REPORTS
        rows.append(
            {
                "name": label,
                "total": total,
                "invalid": invalid,
                "share": share,
                "enough": enough,
                "over": bool(enough and share > THRESHOLD),
                "note": "" if enough else "too few reports to judge",
            }
        )
    rows.sort(key=lambda row: (-row["total"], row["name"]))
    return rows


def flagged_companies(table: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [row for row in table if row.get("over")]


def small_companies(table: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [row for row in table if not row.get("enough")]


def _names(frame: pd.DataFrame) -> list[str]:
    if "manufacturer" in frame.columns:
        return [str(value or "") for value in frame["manufacturer"].tolist()]
    return [str(value or "") for value in frame["manufacturer_name"].tolist()]


def _codes(frame: pd.DataFrame) -> list[str]:
    if "invalid_code" not in frame.columns:
        return [""] * len(frame)
    return [str(value or "") for value in frame["invalid_code"].tolist()]


def _company_mask(frame: pd.DataFrame, company: str) -> pd.Series:
    target = short_name(company).casefold()
    return pd.Series([short_name(name).casefold() == target for name in _names(frame)], index=frame.index)


def pareto_for(frame: pd.DataFrame, company: str) -> list[dict[str, Any]]:
    mask = _company_mask(frame, company)
    subset = frame.loc[mask]
    if subset.empty:
        return []
    codes = [code for code in _codes(subset) if code]
    counts: dict[str, int] = {}
    for code in codes:
        counts[code] = counts.get(code, 0) + 1
    labels = _problem_lists(subset)
    triggers: dict[str, dict[str, int]] = {}
    for code, problems in zip(_codes(subset), labels):
        if not code:
            continue
        bucket = triggers.setdefault(code, {})
        for label in problems:
            if normalize_label(label) in INVALID_LABELS and INVALID_LABELS[normalize_label(label)] == code:
                bucket[label] = bucket.get(label, 0) + 1
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    total = sum(counts.values()) or 1
    running = 0
    rows = []
    for code, count in ranked:
        running += count
        trigger = sorted(triggers.get(code, {}).items(), key=lambda item: (-item[1], item[0]))
        rows.append(
            {
                "code": code,
                "plain": code_plain(code),
                "count": count,
                "share": count / total,
                "cumulative": running / total,
                "triggers": [label for label, _count in trigger[:3]],
            }
        )
    return rows


def cause_set_for(frame: pd.DataFrame, company: str, table: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Smallest top-of-Pareto set that brings this company to 1% or under."""
    rows = table if table is not None else company_table(frame)
    company_row = next((row for row in rows if row["name"].casefold() == short_name(company).casefold()), None)
    pareto = pareto_for(frame, company)
    if company_row is None:
        return {"name": short_name(company), "causes": [], "projected": None, "total": 0, "invalid": 0}
    total = int(company_row["total"])
    invalid = int(company_row["invalid"])
    chosen: list[dict[str, Any]] = []
    removed = 0
    for row in pareto:
        if total and (invalid - removed) / total <= THRESHOLD:
            break
        chosen.append(row)
        removed += int(row["count"])
    projected = ((invalid - removed) / total) if total else 0.0
    tied: list[str] = []
    tie_count = 0
    if chosen:
        last_count = int(chosen[-1]["count"])
        peers = [row for row in pareto if int(row["count"]) == last_count]
        needed = [row for row in chosen if int(row["count"]) == last_count]
        earlier = [row for row in chosen if int(row["count"]) != last_count]
        if not earlier and len(needed) == 1 and len(peers) > 1:
            tied = [str(row["code"]) for row in peers]
            tie_count = last_count
    return {
        "name": company_row["name"],
        "causes": [{"code": row["code"], "plain": row["plain"], "count": row["count"]} for row in chosen],
        "pareto": pareto,
        "tied": tied,
        "tie_count": tie_count,
        "projected": projected,
        "total": total,
        "invalid": invalid,
        "share": company_row["share"],
    }


def _problem_lists(frame: pd.DataFrame) -> list[list[str]]:
    if "product_problems" not in frame.columns:
        return [[] for _ in range(len(frame))]
    lists = []
    for value in frame["product_problems"].tolist():
        if isinstance(value, list):
            lists.append([str(item) for item in value])
        elif isinstance(value, str) and value.strip():
            lists.append([part.strip() for part in value.split("|") if part.strip()])
        else:
            lists.append([])
    return lists


def co_reported(frame: pd.DataFrame, company: str, code: str) -> list[str]:
    mask = _company_mask(frame, company)
    subset = frame.loc[mask]
    codes = _codes(subset)
    found: dict[str, int] = {}
    for row_code, problems in zip(codes, _problem_lists(subset)):
        if row_code != code:
            continue
        for label in problems:
            if normalize_label(label) in INVALID_LABELS:
                continue
            found[label] = found.get(label, 0) + 1
    ranked = sorted(found.items(), key=lambda item: (-item[1], item[0]))
    return [label for label, _count in ranked[:3]]


def issues_for(frame: pd.DataFrame, table: list[dict[str, Any]]) -> list[dict[str, Any]]:
    issues = []
    for company in flagged_companies(table):
        bundle = cause_set_for(frame, company["name"], table)
        for cause in bundle["causes"]:
            others = co_reported(frame, company["name"], cause["code"])
            branch = _BRANCH.get(cause["code"], "Environment")
            issues.append(
                {
                    "company": company["name"],
                    "code": cause["code"],
                    "plain": cause["plain"],
                    "count": cause["count"],
                    "branch": branch,
                    "co_reported": others,
                    "testimonial": _testimonial(company["name"], cause, branch, others),
                    "ticket": f"{company['name']} {cause['code']}: Statement + triage required",
                }
            )
    return issues


def _testimonial(company: str, cause: dict[str, Any], branch: str, others: list[str]) -> str:
    extra = f" The same reports also carry {others[0]}." if others else ""
    plain = code_gloss(str(cause.get("code") or "")) or str(cause.get("plain") or "")
    return (
        f"Simulated note from {company}. "
        f"The {int(cause['count'])} reports are coded {plain}. They point at the {branch} branch.{extra} "
        "This note was written for the exercise and was not sent."
    )


def closeouts_for(frame: pd.DataFrame, table: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for company in flagged_companies(table):
        bundle = cause_set_for(frame, company["name"], table)
        causes = ", ".join(cause["code"] for cause in bundle["causes"]) or "no code"
        branches = _join(sorted({_BRANCH.get(cause["code"], "Environment") for cause in bundle["causes"]})) or "Environment"
        projected = float(bundle["projected"] or 0.0)
        share = float(company["share"])
        rows.append(
            {
                "company": company["name"],
                "causes": [cause["code"] for cause in bundle["causes"]],
                "branches": branches,
                "share": share,
                "projected": projected,
                "under": projected <= THRESHOLD,
                "statement": (
                    f"Simulated close-out for {company['name']}. "
                    f"Root cause: the {branches} {'branches' if ' and ' in branches else 'branch'} behind {causes}. "
                    f"Corrective action: fix that failure on the open complaints. "
                    f"Preventive action: add a release check so it cannot ship again. "
                    f"Public statement: {company['name']} will move its invalid share of field problem reports "
                    f"from {share * 100:.2f}% to {projected * 100:.2f}%, "
                    f"{'under the 1% line' if projected <= THRESHOLD else 'still over the 1% line'}. "
                    "This note was written for the exercise and was not sent."
                ),
            }
        )
    return rows


def request_messages(table: list[dict[str, Any]]) -> list[dict[str, str]]:
    messages = []
    for row in flagged_companies(table):
        messages.append(
            {
                "company": row["name"],
                "summary": f"{row['name']}: Request complaint detail to explain elevated invalid share",
                "message": (
                    f"Hello {row['name']}. Your invalid share of field problem reports is "
                    f"{row['share'] * 100:.2f}% ({int(row['invalid'])} of {int(row['total'])}), over 1%. "
                    "Please send the complaint detail behind these reports. "
                    "This message stays in the app and is not sent."
                ),
            }
        )
    return messages


def preview_rows(frame: pd.DataFrame, limit: int = 10) -> list[dict[str, str]]:
    if frame is None or frame.empty:
        return []
    hidden = {"product_problems"}
    columns = [column for column in frame.columns if column not in hidden]
    head = frame.loc[:, columns].head(limit)
    rows = []
    for record in head.to_dict(orient="records"):
        rows.append({str(key): "" if value is None or (isinstance(value, float) and pd.isna(value)) else str(value) for key, value in record.items()})
    return rows


def attach(frame: pd.DataFrame) -> dict[str, Any]:
    table = company_table(frame)
    flagged = flagged_companies(table)
    return {
        "companies": table,
        "flagged": flagged,
        "small": small_companies(table),
        "cause_sets": [cause_set_for(frame, row["name"], table) for row in flagged],
        "issues": issues_for(frame, table),
        "closeouts": closeouts_for(frame, table),
        "requests": request_messages(table),
        "preview": preview_rows(frame),
        "share_line": "invalid share of field problem reports",
    }


def closeout_card(row: dict[str, Any]) -> str:
    """One company card: the projected rate and whether that plan is under 1%."""
    company = str(row.get("company") or "")
    projected = float(row.get("projected") or 0) * 100
    standing = "gets under 1%" if row.get("under") else "stays over 1%"
    return f"{company}. Projected invalid share {projected:.2f}%. This plan {standing}."


def _cause_label(bundle: dict[str, Any]) -> str:
    tied = [str(code) for code in bundle.get("tied") or []]
    if len(tied) > 1:
        return f"{' or '.join(tied)} (tied at {int(bundle.get('tie_count') or 0)})"
    codes = [str(cause["code"]) for cause in bundle.get("causes") or []]
    return " and ".join(codes) or "no code"


def show_me_fact(view: dict[str, Any], step_id: str) -> tuple[str, str]:
    facts = view.get("explore") or {}
    if step_id == "eda":
        names = _join([row["name"] for row in facts.get("flagged") or []])
        sentence = f"{names} are over 1%." if names else "No company with enough reports is over 1%."
        return "the companies over 1%", sentence
    if step_id == "pareto":
        parts = []
        for bundle in facts.get("cause_sets") or []:
            tied = {str(code) for code in bundle.get("tied") or []}
            bits = []
            if tied:
                names = " or ".join(gloss_tail(str(code)) for code in bundle.get("tied") or [])
                bits.append(f"{names} tied at {int(bundle.get('tie_count') or 0)}")
            bits.extend(
                f"{gloss_tail(str(cause.get('code') or ''))} {int(cause.get('count') or 0)}"
                for cause in bundle.get("causes") or []
                if str(cause.get("code") or "") not in tied
            )
            projected = float(bundle.get("projected") or 0) * 100
            detail = ", ".join(bits) if bits else "no cause"
            parts.append(f"{bundle.get('name')}: {detail}, projected share {projected:.2f}%")
        sentence = (
            "Week 2 cause charts. " + "; ".join(parts) + "."
            if parts
            else "Week 2 cause charts. No company is over 1%."
        )
        return "the causes that get each company under 1%", sentence
    if step_id == "responses":
        parts = []
        for issue in facts.get("issues") or []:
            also = ""
            others = [str(label) for label in issue.get("co_reported") or [] if str(label).strip()]
            if others:
                also = f", also listed with {others[0]}"
            parts.append(
                f"{issue.get('company')}: {int(issue.get('count') or 0)} "
                f"{gloss_tail(str(issue.get('code') or ''))} reports on the {issue.get('branch')} branch{also}"
            )
        sentence = (
            "Week 3 notes and fishbone charts. " + "; ".join(parts) + "."
            if parts
            else "Week 3 notes and fishbone charts. There is no open issue."
        )
        return "the most likely cause branch per issue", sentence
    parts = []
    for row in facts.get("closeouts") or []:
        word = "gets under 1%" if row.get("under") else "stays over 1%"
        parts.append(f"{row['company']} {word}")
    sentence = f"{_join(parts)}." if parts else "No company plan is open."
    return "whether each plan gets under 1%", sentence


def _join(parts: list[str]) -> str:
    if not parts:
        return ""
    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        return f"{parts[0]} and {parts[1]}"
    return ", ".join(parts[:-1]) + f", and {parts[-1]}"


def hints_for(step_id: str) -> list[str]:
    del step_id
    return []


def prompts_for(step_id: str, facts: dict[str, Any]) -> list[str]:
    flagged = [row["name"] for row in facts.get("flagged") or []]
    first = flagged[0] if flagged else "Roche"
    if step_id == "eda":
        return [
            "how many complaints are in the dataset",
            "which companies are over 1%",
            "which companies have too few reports to judge",
        ]
    if step_id == "pareto":
        return [
            f"name the biggest invalid category for {first}",
            f"which causes bring {first} under 1%",
            "how many complaints are in the dataset",
        ]
    if step_id == "responses":
        code = ""
        issues = facts.get("issues") or []
        if issues:
            code = str(issues[0]["code"])
        return [
            f"what is the most likely root cause for {first} {code}".strip(),
            f"which labels are co-reported with {first} {code}".strip(),
            "which companies are over 1%",
        ]
    return [
        f"does {first}'s plan get under 1%",
        "what is the projected invalid share after the fix",
        "how many complaints are in the dataset",
    ]
