"""Week 1 action items, ticket links, and the Week 2 draft heading."""

from pathlib import Path

import pandas as pd

from invalid_agent.data.frame import frame_from_reports
from invalid_agent.sim.generate import load_scenario
from invalid_agent.ui.audit import company_table, flagged_companies
from invalid_agent.ui.story import build_week_view
from test_dashboard import _click_key, _run_app, _visible

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "openfda_jje.csv"


def _jje_frame():
    raw = pd.read_csv(FIXTURE, dtype=str).fillna("")
    records = []
    for row in raw.to_dict(orient="records"):
        labels = [part.strip() for part in str(row["product_problems"]).split("|") if part.strip()]
        row["product_problems"] = labels
        records.append(row)
    scenario = load_scenario(ROOT / "cases" / "openfda_jje.yaml")
    return scenario, frame_from_reports(records, scenario)


def _boot(monkeypatch):
    import streamlit as st

    for key in ("JIRA_BASE_URL", "JIRA_SITE", "JIRA_URL", "JIRA_EMAIL", "JIRA_API_TOKEN", "JIRA_TOKEN"):
        monkeypatch.delenv(key, raising=False)
    scenario, frame = _jje_frame()
    monkeypatch.setattr("invalid_agent.data.frame.load_frame", lambda _scenario: frame)
    st.cache_data.clear()
    app = _run_app(monkeypatch)
    app.session_state["scenario_id"] = scenario["id"]
    st.cache_data.clear()
    app.run()
    assert not app.exception, app.exception
    return scenario, frame, app


def _week1_ids(app) -> list[str]:
    return [
        str(item["id"])
        for item in app.session_state["open_items"]
        if item.get("kind") == "ticket" and int(item.get("week") or 0) == 1
    ]


def test_action_items_follow_the_goal_and_link_to_a_ticket(monkeypatch):
    scenario, frame, app = _boot(monkeypatch)
    expected = [row["name"] for row in flagged_companies(company_table(frame))]
    assert expected == ["Roche", "Abbott Labs", "Siemens"]
    visible = _visible(app)
    assert "Action Items" not in visible
    assert _week1_ids(app) == []

    app.session_state["done_parts"] = ["1:eda"]
    app.run()
    assert not app.exception, app.exception
    visible = _visible(app)
    assert "Action Items" in visible
    assert "W1 (Independent review to Roche): Data alert: field validity issue above 1%" in visible
    assert "Jira isn't configured. These tickets stay in the app." in visible
    assert not any(str(button.key or "").startswith("jira-") for button in app.button)
    for name in expected:
        assert name in visible
    ids = _week1_ids(app)
    assert len(ids) == len(set(ids)) == len(expected)
    app.run()
    assert _week1_ids(app) == ids

    action_ids = [
        str(button.key).removeprefix("ticket-action-")
        for button in app.button
        if str(button.key or "").startswith("ticket-action-")
    ]
    assert set(action_ids) == set(ids)
    assert 'target="_self"' not in visible
    assert "?ticket=" not in visible
    assert "Ticket (Ticket)" not in visible
    chosen = ids[0]
    item = next(row for row in app.session_state["open_items"] if row["id"] == chosen)
    app.query_params["ticket"] = chosen
    app.run()
    assert not app.exception, app.exception
    ticket = _visible(app)
    assert chosen in ticket
    assert item["company"] in ticket
    assert item["title"] in ticket
    assert "Open" in ticket
    assert "Week 1" in ticket
    assert item["evidence"] in ticket
    assert item["message"] in ticket
    assert "Action Items" not in ticket

    app.session_state["open_items"] = []
    app.query_params["ticket"] = "W1-abbott-labs"
    app.run()
    assert not app.exception, app.exception
    fresh = _visible(app)
    abbott = next(row for row in flagged_companies(company_table(frame)) if row["name"] == "Abbott Labs")
    evidence = f"{abbott['share'] * 100:.2f}% ({int(abbott['invalid'])} of {int(abbott['total'])})"
    assert "W1-abbott-labs" in fresh
    assert "Abbott Labs" in fresh
    assert evidence in fresh
    assert "not open in this session" not in fresh

    app.query_params.clear()
    app.session_state["done_parts"] = ["1:eda"]
    app.run()
    view = build_week_view(scenario, frame, 2)
    app = _click_key(app, "next")
    visible = _visible(app)
    assert "Still open from earlier weeks" in visible
    assert "Draft requests to manufacturers (from the independent data reviewer, not sent)" in visible
    assert "W1 (Independent review to Roche): Data alert: field validity issue above 1%" in visible
    assert "independent reviewer of the public field data" in visible
    assert "They are not sent." in visible
    assert "Ticket (Ticket)" not in visible
    draft_ids = [
        str(button.key).removeprefix("ticket-draft-")
        for button in app.button
        if str(button.key or "").startswith("ticket-draft-")
    ]
    assert set(draft_ids) == set(ids)
    for name in expected:
        assert name in visible
    assert 'target="_self"' not in visible
    assert "?ticket=" not in visible
    from invalid_agent.artifacts.charts import pareto_key

    for bundle in (view.get("explore") or {}).get("cause_sets") or []:
        rows = [{**row, "cumulative_share": row.get("cumulative") or 0} for row in bundle.get("pareto") or []]
        key = pareto_key(rows)
        assert key
        assert key in visible
        for line in key.splitlines():
            code = line.removeprefix("- ").split(" = ", 1)[0]
            assert code in visible
            assert f"{code} = " in visible


def test_show_me_creates_the_same_action_items_once(monkeypatch):
    _scenario, _frame, app = _boot(monkeypatch)
    assert "Action Items" not in _visible(app)
    app = _click_key(app, "show-me")
    visible = _visible(app)
    assert "Action Items" in visible
    ids = _week1_ids(app)
    assert len(ids) == 3
    app.run()
    assert not app.exception, app.exception
    assert _week1_ids(app) == ids
    assert _visible(app).count("Action Items") == 1


def _fresh_app(monkeypatch, query: dict[str, str]):
    """Start a new Streamlit session with only the given query params."""
    import streamlit as st
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("DATA_BACKEND", "synthetic")
    monkeypatch.setenv("LLM_BACKEND", "deterministic")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    for key in ("JIRA_BASE_URL", "JIRA_SITE", "JIRA_URL", "JIRA_EMAIL", "JIRA_API_TOKEN", "JIRA_TOKEN"):
        monkeypatch.delenv(key, raising=False)
    st.cache_data.clear()
    app = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=180)
    for key, value in query.items():
        app.query_params[key] = value
    app.run()
    assert not app.exception, app.exception
    return app


def test_ticket_button_then_back_keeps_week_progress(monkeypatch):
    _scenario, _frame, app = _boot(monkeypatch)
    app = _click_key(app, "show-me")
    assert "1:eda" in app.session_state["done_parts"]
    assert app.session_state["story_week"] == 1
    app = _click_key(app, "ticket-action-W1-roche")
    visible = _visible(app)
    assert "W1-roche" in visible
    assert "Roche" in visible
    assert "Action Items" not in visible
    assert app.session_state["story_week"] == 1
    assert "1:eda" in app.session_state["done_parts"]
    assert app.query_params["ticket"] == "W1-roche"
    assert app.query_params["case"] == "openfda_jje"
    app = _click_key(app, "ticket-back")
    assert app.session_state["story_week"] == 1
    assert "1:eda" in app.session_state["done_parts"]
    assert "Action Items" in _visible(app)
    assert "ticket-action-W1-roche" in {button.key for button in app.button}


def test_cold_ticket_url_reads_case_query_param(monkeypatch):
    scenario, frame = _jje_frame()
    monkeypatch.setattr("invalid_agent.data.frame.load_frame", lambda _scenario: frame)
    app = _fresh_app(monkeypatch, {"case": "openfda_jje", "ticket": "W1-abbott-labs"})
    assert app.session_state["scenario_id"] == "openfda_jje"
    assert app.session_state["story_week"] == 1
    assert app.session_state["done_parts"] == []
    fresh = _visible(app)
    abbott = next(row for row in flagged_companies(company_table(frame)) if row["name"] == "Abbott Labs")
    evidence = f"{abbott['share'] * 100:.2f}% ({int(abbott['invalid'])} of {int(abbott['total'])})"
    assert "W1-abbott-labs" in fresh
    assert "Abbott Labs" in fresh
    assert evidence in fresh
    assert "not open in this session" not in fresh
    assert "0.00% (0 of 0)" not in fresh


def test_scroll_marker_follows_the_week_and_stays_on_a_rerun(monkeypatch):
    _scenario, _frame, app = _boot(monkeypatch)
    assert app.session_state["_scroll_week"] == 1
    app.run()
    assert not app.exception, app.exception
    assert app.session_state["_scroll_week"] == 1
    app.session_state["unlocked_week"] = 2
    app.session_state["story_week"] = 2
    app.run()
    assert not app.exception, app.exception
    assert app.session_state["_scroll_week"] == 2
    app.session_state["talk_nonce"] = int(app.session_state["talk_nonce"]) + 1
    app.run()
    assert app.session_state["_scroll_week"] == 2
    assert app.session_state["story_week"] == 2


def test_week_three_renders_when_fishbones_share_a_branch(monkeypatch):
    _scenario, _frame, app = _boot(monkeypatch)
    app.session_state["unlocked_week"] = 4
    app.session_state["story_week"] = 3
    app.run()
    assert not app.exception, app.exception
    visible = _visible(app)
    assert "Company notes and cause diagrams" in visible
    assert "Independent review to" in visible
    assert "Data alert:" in visible
    assert "Sync findings to Jira" not in visible


def test_every_case_week_and_step_renders(monkeypatch):
    import streamlit as st

    import invalid_agent.data.frame as frame_mod

    _scenario, frame = _jje_frame()
    real_load = frame_mod.load_frame

    def route(spec):
        if str(spec.get("data_backend") or "") == "openfda":
            return frame
        return real_load(spec)

    monkeypatch.setattr(frame_mod, "load_frame", route)
    for key in ("JIRA_BASE_URL", "JIRA_SITE", "JIRA_URL", "JIRA_EMAIL", "JIRA_API_TOKEN", "JIRA_TOKEN"):
        monkeypatch.delenv(key, raising=False)
    st.cache_data.clear()
    app = _run_app(monkeypatch)
    case_ids = sorted(path.stem for path in (ROOT / "scenarios").glob("*.yaml"))
    case_ids.append("openfda_jje")
    assert "bad_lot" in case_ids
    for case_id in case_ids:
        for week in (1, 2, 3, 4):
            app.session_state["scenario_id"] = case_id
            app.session_state["locked_case"] = case_id
            app.session_state["unlocked_week"] = 4
            app.session_state["story_week"] = week
            app.session_state["finished"] = False
            app.session_state["done_parts"] = []
            app.run()
            assert not app.exception, (case_id, week, app.exception)
            visible = _visible(app)
            assert "cannot load" not in visible
            assert f"Week {week} of 4" in visible


def test_cold_ticket_without_case_stays_on_the_default_scenario(monkeypatch):
    app = _fresh_app(monkeypatch, {"ticket": "W1-roche"})
    assert app.session_state["scenario_id"] == "bad_lot"
    assert "not open in this session" in _visible(app)
    app = _click_key(app, "ticket-back")
    assert app.session_state["story_week"] == 1
    assert app.session_state["done_parts"] == []
    assert "Action Items" not in _visible(app)
