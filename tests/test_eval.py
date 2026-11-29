"""The evidence ranker and the keyword ranker disagree where the YAML says they should."""

from pathlib import Path

from evals.run_eval import (
    GATE_N,
    cause_failure_mode,
    floor_gaps,
    keyword_cause,
    scenario_paths,
    score_scenario,
)
from invalid_agent.sim.generate import load_scenario

ROOT = Path(__file__).resolve().parents[1]


def test_every_scenario_matches_its_expected_call():
    misses = []
    for path in scenario_paths(ROOT):
        row = score_scenario(load_scenario(path))
        if not row["top1"] or not row["top3"]:
            misses.append(f"{row['id']} evidence={row['evidence']} expect={row['expect']}")
    assert misses == []
    assert len(scenario_paths(ROOT)) >= 15


def test_keyword_ranker_takes_the_herring_and_misses_a_silent_complaint():
    herring = load_scenario(ROOT / "scenarios" / "herring_software.yaml")
    assert keyword_cause(herring) == "software_version"
    scored = score_scenario(herring)
    assert scored["evidence"] == "bad_reagent_lot"
    assert scored["keyword_hit"] is False

    quiet = load_scenario(ROOT / "scenarios" / "bad_lot.yaml")
    assert keyword_cause(quiet) == "no_single_cause"
    assert score_scenario(quiet)["evidence"] == "bad_reagent_lot"


def _perfect(n: int = GATE_N) -> tuple[list[dict], list[dict]]:
    rows = [
        {"id": f"case-{index}", "top1": True, "top3": True, "expect": "a", "evidence": "a", "keyword": "b"}
        for index in range(n)
    ]
    graphs = [{"fidelity_ok": True, "citations_ok": True, "escalate_ok": True} for _ in rows]
    return rows, graphs


def test_pinned_floors_hold_for_a_full_clean_set():
    rows, graphs = _perfect()
    assert floor_gaps(rows, graphs) == []


def test_floor_fails_when_top1_or_fidelity_drops():
    rows, graphs = _perfect()
    rows[0]["top1"] = False
    rows[0]["id"] = "herring_software"
    rows[0]["evidence"] = "software_version"
    rows[0]["keyword"] = "software_version"
    rows[0]["expect"] = "bad_reagent_lot"
    gaps = floor_gaps(rows, graphs)
    assert any(gap.startswith("top-1 ") for gap in gaps)
    assert cause_failure_mode(rows[0]) == "overconfidence on a red herring"
    graphs[1]["fidelity_ok"] = False
    gaps = floor_gaps(rows, graphs)
    assert any(gap.startswith("numeric fidelity ") for gap in gaps)


def test_floor_rejects_a_partial_set():
    rows, graphs = _perfect(5)
    gaps = floor_gaps(rows, graphs)
    assert gaps == [f"scored 5 scenarios; the gate is the full set of {GATE_N}"]


def test_floor_fails_when_citations_or_escalation_drop():
    rows, graphs = _perfect()
    graphs[0]["citations_ok"] = False
    gaps = floor_gaps(rows, graphs)
    assert any(gap.startswith("citations ") for gap in gaps)
    graphs[1]["escalate_ok"] = False
    gaps = floor_gaps(rows, graphs)
    assert any(gap.startswith("escalation ") for gap in gaps)


def test_gate_report_lands_in_out():
    from evals.run_eval import report_path

    path = report_path("", smoke=False, gate=True)
    assert path.as_posix().endswith("out/eval_gate.md")
    assert "evals/reports" not in path.as_posix()


def test_gate_refuses_a_limited_run():
    from evals.run_eval import main

    assert main(["--gate", "--limit", "5", "--skip-graph"]) == 1


def test_weak_lot_stays_below_the_bar():
    row = score_scenario(load_scenario(ROOT / "scenarios" / "weak_lot.yaml"))
    assert row["below_bar"] is True
    assert row["evidence"] == "no_single_cause"
    assert row["keyword"] == "bad_reagent_lot"
    assert row["top1"] is True
