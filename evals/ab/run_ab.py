"""Run the protocol-first ranking comparison and check the committed report.

The arms are the evidence ranker and the keyword baseline. Neither calls a model.
The protocol is ``evals/ab/PROTOCOL.md``. ``--write`` writes the report.
``--check`` fails when the committed report differs from a fresh run.
``REPORT_DATE`` is a frozen readout. A new run means a new dated file and a bumped constant.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_ROOT / "src"))
if str(_ROOT / "evals") not in sys.path:
    sys.path.insert(0, str(_ROOT / "evals"))

from run_eval import _expect, keyword_cause, scenario_paths
from scipy.stats import binomtest

from invalid_agent.metrics.hypotheses import rank_hypotheses
from invalid_agent.sim.generate import generate, load_scenario
from invalid_agent.ui.story import slice_through_story_week

REPORT_DATE = "2026-11-29"  # Frozen readout. Bump this when writing a new dated file.
REPORT_PATH = _ROOT / "evals" / "reports" / f"ab_{REPORT_DATE}.md"
HOLDOUT_IDS = frozenset({"bad_lot_noisy", "drift_late", "flat_border", "temp_mild"})
WEEKS = (1, 2, 3, 4)
ALPHA = 0.05
EXPECTED_N = 22


def evidence_cause(frame: Any, spec: float, week: int) -> str:
    ranked = rank_hypotheses(slice_through_story_week(frame, week), spec)
    return str(ranked[0]["cause"])


def first_hit(calls: dict[int, str], expect: str) -> int | None:
    for week in WEEKS:
        if calls[week] == expect:
            return week
    return None


def score_scenario(path: Path) -> dict[str, Any]:
    scenario = load_scenario(path)
    frame = generate(scenario)
    spec = float(scenario.get("spec_invalid_rate", 0.02))
    expect = _expect(scenario)
    evidence = {week: evidence_cause(frame, spec, week) for week in WEEKS}
    keyword = {week: keyword_cause(scenario, week) for week in WEEKS}
    case_id = str(scenario.get("id"))
    marked = bool((scenario.get("eval") or {}).get("holdout"))
    if marked != (case_id in HOLDOUT_IDS):
        raise SystemExit(f"{case_id} holdout flag does not match the protocol")
    return {
        "id": case_id,
        "expect": expect,
        "holdout": marked,
        "evidence": evidence[4],
        "keyword": keyword[4],
        "evidence_hit": evidence[4] == expect,
        "keyword_hit": keyword[4] == expect,
        "evidence_week": first_hit(evidence, expect),
        "keyword_week": first_hit(keyword, expect),
        "keyword_week0": keyword_cause(scenario, 0),
    }


def score_all(root: Path | None = None) -> list[dict[str, Any]]:
    rows = [score_scenario(path) for path in scenario_paths(root)]
    if len(rows) != EXPECTED_N:
        raise SystemExit(f"scored {len(rows)} scenarios; the protocol is {EXPECTED_N}")
    return rows


def discordant(rows: list[dict[str, Any]]) -> tuple[int, int, int, int]:
    evidence_only = sum(1 for row in rows if row["evidence_hit"] and not row["keyword_hit"])
    keyword_only = sum(1 for row in rows if row["keyword_hit"] and not row["evidence_hit"])
    both = sum(1 for row in rows if row["evidence_hit"] and row["keyword_hit"])
    neither = sum(1 for row in rows if not row["evidence_hit"] and not row["keyword_hit"])
    return evidence_only, keyword_only, both, neither


def exact_p(evidence_only: int, keyword_only: int) -> float | None:
    trials = evidence_only + keyword_only
    if trials == 0:
        return None
    return float(binomtest(evidence_only, trials, 0.5, alternative="two-sided").pvalue)


def decision(evidence_hits: int, keyword_hits: int, p_value: float | None) -> str:
    if p_value is not None and p_value < ALPHA and evidence_hits > keyword_hits:
        return "The evidence policy wins this comparison on this synthetic set."
    if p_value is not None and p_value < ALPHA and keyword_hits > evidence_hits:
        return "The keyword policy wins this comparison on this synthetic set."
    return "The test does not separate the two policies."


def _hits(rows: list[dict[str, Any]], key: str) -> str:
    if not rows:
        return "0/0"
    hits = sum(1 for row in rows if row[key])
    return f"{hits}/{len(rows)}"


def _week_counts(rows: list[dict[str, Any]], key: str) -> list[int]:
    return [sum(1 for row in rows if row[key] == week) for week in WEEKS]


def _not_reached(rows: list[dict[str, Any]], key: str) -> int:
    return sum(1 for row in rows if row[key] is None)


def median_reached(weeks: list[int]) -> str:
    if not weeks:
        return "no case reached a correct call"
    ordered = sorted(weeks)
    count = len(ordered)
    if count % 2 == 1:
        return str(ordered[count // 2])
    left = ordered[count // 2 - 1]
    right = ordered[count // 2]
    if left == right:
        return str(left)
    return f"{left} and {right}"


def _format_p(p_value: float | None) -> str:
    if p_value is None:
        return "not computed, no discordant pairs"
    return f"{p_value:.6g}"


def render(rows: list[dict[str, Any]]) -> str:
    seen = [row for row in rows if not row["holdout"]]
    held = [row for row in rows if row["holdout"]]
    evidence_only, keyword_only, both, neither = discordant(rows)
    evidence_hits = sum(1 for row in rows if row["evidence_hit"])
    keyword_hits = sum(1 for row in rows if row["keyword_hit"])
    p_value = exact_p(evidence_only, keyword_only)
    evidence_weeks = [row["evidence_week"] for row in rows if row["evidence_week"] is not None]
    keyword_weeks = [row["keyword_week"] for row in rows if row["keyword_week"] is not None]
    evidence_by_week = _week_counts(rows, "evidence_week")
    keyword_by_week = _week_counts(rows, "keyword_week")
    week0_hits = sum(1 for row in rows if row["keyword_week0"] == row["expect"])
    lines = [
        f"# Protocol-first offline paired comparison {REPORT_DATE}",
        "",
        "Simulation. Synthetic data. Not for clinical use.",
        "",
        "Protocol: `evals/ab/PROTOCOL.md`. The arms are two ranking policies, the evidence ranker and the keyword baseline. This is not a model comparison.",
        "",
        f"n = {len(rows)}. Holdout n = {len(held)}. Seen n = {len(seen)}. Primary calls are story week 4.",
        "",
        "## Week-4 top-1",
        "",
        "| Split | n | Evidence | Keyword |",
        "|---|---:|---:|---:|",
        f"| All | {len(rows)} | {_hits(rows, 'evidence_hit')} | {_hits(rows, 'keyword_hit')} |",
        f"| Seen | {len(seen)} | {_hits(seen, 'evidence_hit')} | {_hits(seen, 'keyword_hit')} |",
        f"| Holdout | {len(held)} | {_hits(held, 'evidence_hit')} | {_hits(held, 'keyword_hit')} |",
        "",
        f"Keyword at week 0, the older cell, matched {week0_hits}/{len(rows)}. That count is not the primary metric and is not used in the decision.",
        "",
        "## Discordant pairs",
        "",
        f"Evidence hit and keyword miss: {evidence_only}.",
        f"Evidence miss and keyword hit: {keyword_only}.",
        f"Both hit: {both}.",
        f"Neither hit: {neither}.",
        f"Exact McNemar p-value: {_format_p(p_value)}.",
        "",
        "## Decision",
        "",
        decision(evidence_hits, keyword_hits, p_value),
        "The page still ships the evidence ranker. This sentence does not change that.",
        "",
        "## Time to a correct call",
        "",
        "The count is the first story week whose top-1 matches the label. Not reached means no week matched.",
        "",
        "| Policy | Week 1 | Week 2 | Week 3 | Week 4 | Not reached | Correct at week 4 | Median of reached |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
        "| Evidence | "
        + " | ".join(str(count) for count in evidence_by_week)
        + f" | {_not_reached(rows, 'evidence_week')} | {_hits(rows, 'evidence_hit')} | {median_reached(evidence_weeks)} |",
        "| Keyword | "
        + " | ".join(str(count) for count in keyword_by_week)
        + f" | {_not_reached(rows, 'keyword_week')} | {_hits(rows, 'keyword_hit')} | {median_reached(keyword_weeks)} |",
        "",
        (
            "A first-match week is the first week the call matched the label. It is not a call that stayed. "
            f"Keyword matched on an earlier week and missed at week 4 on "
            f"{sum(1 for row in rows if row['keyword_week'] is not None and not row['keyword_hit'])} files. "
            f"Evidence did that on "
            f"{sum(1 for row in rows if row['evidence_week'] is not None and not row['evidence_hit'])} files. "
            "The keyword list checks temperature before instrument and lot, and it searches the whole note text, "
            "so a later note that says temperature can replace an earlier instrument or lot call."
        ),
        "",
        "## Per case",
        "",
        "| Scenario | Holdout | Expect | Evidence | Keyword | Evidence week | Keyword week |",
        "|---|---|---|---|---|---:|---:|",
    ]
    for row in rows:
        lines.append(
            f"| {row['id']} | {'yes' if row['holdout'] else ''} | {row['expect']} | {row['evidence']} | "
            f"{row['keyword']} | {row['evidence_week'] or 'not reached'} | {row['keyword_week'] or 'not reached'} |"
        )
    lines.extend(["", "## Failures", ""])
    evidence_misses = [row for row in rows if not row["evidence_hit"]]
    keyword_misses = [row for row in rows if not row["keyword_hit"]]
    if evidence_misses:
        lines.append(f"Evidence missed {len(evidence_misses)} of {len(rows)} at week 4.")
        for row in evidence_misses:
            lines.append(f"- {row['id']}: evidence said {row['evidence']}, label {row['expect']}.")
    else:
        lines.append(f"Evidence missed none of {len(rows)} at week 4.")
    lines.append("")
    if keyword_misses:
        lines.append(f"Keyword missed {len(keyword_misses)} of {len(rows)} at week 4.")
        for row in keyword_misses:
            lines.append(f"- {row['id']}: keyword said {row['keyword']}, label {row['expect']}.")
    else:
        lines.append(f"Keyword missed none of {len(rows)} at week 4.")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Protocol-first offline paired comparison of two ranking policies.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true", help="Write the report.")
    group.add_argument("--check", action="store_true", help="Fail if the committed report differs.")
    args = parser.parse_args(argv)
    text = render(score_all())
    if args.check:
        if not REPORT_PATH.is_file():
            print(f"missing report {REPORT_PATH}", file=sys.stderr)
            return 1
        committed = REPORT_PATH.read_text(encoding="utf-8")
        if committed != text:
            print(f"report out of sync with the code: {REPORT_PATH}", file=sys.stderr)
            return 1
        print(f"report matches {REPORT_PATH}")
        return 0
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(text, encoding="utf-8")
    print(REPORT_PATH)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
