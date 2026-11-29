"""Week 4 writes a deck whose numbers are the close-out facts."""

from pathlib import Path

from pptx import Presentation

from invalid_agent.graph import main
from invalid_agent.nodes.closeout import render_closeout


def test_week_four_writes_a_deck_and_a_projection(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_BACKEND", "deterministic")
    main(["--scenario", "bad_lot", "--week", "4", "--out", str(tmp_path)])
    closeout = (tmp_path / "closeout.md").read_text(encoding="utf-8")
    assert "Not for clinical use" in closeout
    assert "Not observed follow-up" in closeout
    assert "bad_reagent_lot" in closeout
    deck_path = tmp_path / "exec_deck.pptx"
    assert deck_path.is_file()
    presentation = Presentation(str(deck_path))
    assert len(presentation.slides) == 8
    chunks: list[str] = []
    for slide in presentation.slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                chunks.append(shape.text_frame.text)
    text = "\n".join(chunks)
    assert "Not for clinical use" in text
    assert "Not observed follow-up" in text
    assert "3.67" in text
    assert "L-4419" in text
    assert "synthetic planning costs" in text
    assert "not a company valuation" in text
    assert "External failure is not priced." in text
    assert "The spike costs $" in text
    assert "Stopping the leading group costs $" in text
    assert "$250" not in text
    assert "The recommendation still comes from the counts." in text
    assert "Quality cost" in closeout
    assert "not a company valuation" in closeout
    assert Path(tmp_path / "closeout_pchart.png").is_file()


def test_a_problem_report_note_does_not_price_the_buckets():
    text = render_closeout(
        {
            "evidence_ids": ["metric:overall:rate"],
            "level": "ABBOTT",
            "single": True,
            "spec_estimable": False,
            "banner": "Public file.",
            "device": "panel",
            "scenario_id": "openfda_jje",
            "cause": "reported_manufacturer",
            "category": "Leading group",
            "d7": "Keep watching the file.",
            "d8": "The what-if is a share of reports.",
            "rate_pct": 0.0,
            "confidence_pct": 95,
            "ci_low_pct": 0.0,
            "ci_high_pct": 0.02,
            "spec_pct": 2.0,
            "promised_pct": 98.0,
            "after_pct": 0.0,
            "recommendation": "We do not hold one group.",
            "quality_lines": ["This file counts problem reports. It does not price a quality cost."],
            "k": 1,
            "n": 10,
            "unit": 85,
            "cost": 85,
        }
    )
    assert "does not price a quality cost" in text
    assert "Cost at $" not in text
