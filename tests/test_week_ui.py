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

    for key in ("JIRA_BASE_URL", "JIRA_SITE", "JIRA_URL", "JIRA_EMAIL", "JIRA_API_TOKEN", "JIRA_TOKEN", "JIRA_OWNER_PASSCODE"):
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
    app.session_state["shown_parts"] = ["1:eda"]
    app.run()
    assert not app.exception, app.exception
    visible = _visible(app)
    assert "Action Items" in visible
    assert "W1 (Independent review to Roche): Data alert: field validity issue above 1%" in visible
    assert "Jira isn't connected in this session. Nothing was sent." in visible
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
    app.session_state["shown_parts"] = ["1:eda"]
    app.run()
    view = build_week_view(scenario, frame, 2)
    app = _click_key(app, "next")
    visible = _visible(app)
    assert "Still to do from earlier weeks" in visible
    assert "Draft requests to manufacturers (from the independent data reviewer, not sent)" not in visible
    assert not any(str(button.key or "").startswith("ticket-draft-") for button in app.button)
    assert "over 1%" not in visible
    app = _click_key(app, "show-me")
    visible = _visible(app)
    assert "Draft requests to manufacturers (from the independent data reviewer, not sent)" in visible
    assert "W1 (Independent review to Roche): Data alert: field validity issue above 1%" in visible
    assert "is not sent" in visible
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
    assert "INV-MECH" not in visible
    assert "mechanical problem" in visible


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
    for key in ("JIRA_BASE_URL", "JIRA_SITE", "JIRA_URL", "JIRA_EMAIL", "JIRA_API_TOKEN", "JIRA_TOKEN", "JIRA_OWNER_PASSCODE"):
        monkeypatch.delenv(key, raising=False)
    st.cache_data.clear()
    app = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=180)
    for key, value in query.items():
        app.query_params[key] = value
    app.run()
    assert not app.exception, app.exception
    return app


def test_the_ticket_page_file_button_shows_a_banner(monkeypatch):
    from test_jira_board import MemorySite

    _fresh_ledger()
    try:
        _set_jira(monkeypatch, passcode=None)
        site = MemorySite()
        _patch_jira_transport(monkeypatch, site)
        _scenario, _frame, app = _boot(monkeypatch)
        _set_jira(monkeypatch, passcode=None)
        app = _click_key(app, "show-me")
        app = _click_key(app, "ticket-action-W1-roche")
        app = _click_key(app, "jira-ticket-W1-roche")
        notice = app.session_state.get("jira_ticket_notice") or {}
        links = notice.get("links") or []
        assert notice.get("id") == "W1-roche"
        assert any(str(key).startswith("INV-") for key, _url in links)
        assert "Created" in _success_text(app)
        assert "Created 2" not in _success_text(app)
        assert "session" not in app.session_state.get("jira_keys", {})
    finally:
        _fresh_ledger()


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


_BANNED_SHARE_TITLE = "invalid share of field problem reports"


def _figure_from_chart(chart):
    import plotly.io as pio

    spec = str(getattr(chart, "spec", "") or "")
    if not spec.strip():
        return None
    return pio.from_json(spec)


def _assert_share_phrase_absent(app) -> None:
    """The banned caption is gone from visible text and from every Plotly title."""
    assert _BANNED_SHARE_TITLE not in _visible(app).casefold()
    for chart in list(app.main.get("plotly_chart")):
        figure = _figure_from_chart(chart)
        if figure is None:
            continue
        title_obj = figure.layout.title
        title = "" if title_obj is None else str(getattr(title_obj, "text", "") or "")
        assert _BANNED_SHARE_TITLE not in title.casefold(), (chart.key, title)
        if str(chart.key or "").endswith("-share"):
            assert title == "Invalid share by company"
            assert str(figure.layout.yaxis.title.text) == "Invalid share (%)"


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
    for key in ("JIRA_BASE_URL", "JIRA_SITE", "JIRA_URL", "JIRA_EMAIL", "JIRA_API_TOKEN", "JIRA_TOKEN", "JIRA_OWNER_PASSCODE"):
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
            app.session_state["shown_parts"] = []
            app.run()
            assert not app.exception, (case_id, week, app.exception)
            visible = _visible(app)
            assert "cannot load" not in visible
            assert f"Week {week} of 4" in visible
            if week == 1:
                assert "Invalid by company exceeding 1%" not in visible
            if week == 2:
                assert "Smallest set that gets under 1%" not in visible
                assert "Projected share " not in visible
            if week == 4:
                assert "Projected invalid share" not in visible
            _assert_share_phrase_absent(app)
            assert f"{week}:" not in (app.session_state.get("shown_parts") or [])
            if week == 1 and case_id == "openfda_jje":
                assert "That is the week-1 finding" not in visible
                assert "Roche, Abbott Labs, and Siemens are over 1%" not in visible
                assert "Proceed. Earlier tasks are done, and no risk is trending up." not in visible
            elif week == 1:
                assert "Proceed. Earlier tasks are done, and no risk is trending up." not in visible
                assert "Synthetic rates" not in visible
                assert "T12" not in visible
                assert "Download the charter" not in visible
            elif week < 4:
                assert "were over 1% in week 1" not in visible
                assert "Hold. Lab tests passed" not in visible
                assert "T12" not in visible
                assert "Download the charter" not in visible
            else:
                assert "The projected invalid share is under 1%" not in visible
                assert "Hold. Lab tests passed" not in visible
                assert "Synthetic rates" not in visible
                assert "Dependencies" in visible
                assert "Change control" in visible
                assert "Plan tasks" in visible
                assert "Burndown" in visible
                assert "Executive slides" in visible
                assert "RAID log" not in visible
                assert "Prepare the slides" not in visible
                assert "plan.xml" not in visible
                assert "burndown.csv" not in visible
                assert "Download the charter" not in visible


def _plotly_specs(app) -> list[tuple[str, str]]:
    charts = list(app.main.get("plotly_chart"))
    return [(str(chart.key or ""), str(getattr(chart, "spec", "") or "")) for chart in charts]


def test_practice_closeout_draws_the_rate_chart_and_the_plan(monkeypatch):
    app = _run_app(monkeypatch)
    app.session_state["scenario_id"] = "bad_lot"
    app.session_state["locked_case"] = "bad_lot"
    app.session_state["unlocked_week"] = 4
    app.session_state["story_week"] = 4
    app.session_state["finished"] = False
    app.run()
    assert not app.exception, app.exception
    visible = _visible(app)
    assert "Owners by week" in visible
    assert "Dependencies" in visible
    assert "Change control" in visible
    assert "Executive slides" in visible
    _assert_share_phrase_absent(app)
    assert "RAID log" not in visible
    assert "Prepare the slides" not in visible
    assert "Projected invalid share" not in visible
    assert "Hold. Lab tests passed, but complaints in the field did not fall" not in visible
    app = _click_key(app, "show-me")
    revealed = _visible(app)
    assert "Hold. Lab tests passed, but complaints in the field did not fall" in revealed
    assert "Synthetic rates" not in visible
    assert "SPI " not in visible
    assert all(item.label != "Mermaid source" for item in app.expander)
    assert "flowchart TB" not in visible
    assert "RAID log" not in visible
    assert "Prepare the slides" not in visible
    assert "Download the charter" not in visible
    assert "Download the task list" not in visible
    assert "Download the risk log" not in visible
    assert "Download the change log" not in visible
    assert "Download the project plan" not in visible
    assert "does not draw a weekly invalid-rate chart" not in visible
    specs = _plotly_specs(app)
    keys = {key for key, _spec in specs}
    assert "4-closeout-rate" in keys
    assert "4-closeout-whatif" in keys
    assert "4-closeout-plan" in keys
    blob = "\n".join(spec for _key, spec in specs)
    assert "Weekly invalid rate" in blob
    assert "Invalid rate (%)" in blob
    assert "What-if on this same file, not a new test" in blob
    assert "Investigation plan" in blob
    assert "Confirm rate, interval, and strata" in blob
    assert "not for clinical use" in blob.casefold()


def test_public_closeout_does_not_draw_an_invalid_rate_chart(monkeypatch):
    import streamlit as st

    import invalid_agent.data.frame as frame_mod

    _scenario, frame = _jje_frame()
    real_load = frame_mod.load_frame

    def route(spec):
        if str(spec.get("data_backend") or "") == "openfda":
            return frame
        return real_load(spec)

    monkeypatch.setattr(frame_mod, "load_frame", route)
    st.cache_data.clear()
    app = _run_app(monkeypatch)
    app.session_state["scenario_id"] = "openfda_jje"
    app.session_state["locked_case"] = "openfda_jje"
    app.session_state["unlocked_week"] = 4
    app.session_state["story_week"] = 4
    app.session_state["finished"] = False
    st.cache_data.clear()
    app.run()
    assert not app.exception, app.exception
    visible = _visible(app)
    assert "Weekly rate chart on this practice file" not in visible
    _assert_share_phrase_absent(app)
    assert "Dependencies" in visible
    specs = _plotly_specs(app)
    keys = {key for key, _spec in specs}
    assert "4-closeout-rate" not in keys
    assert "4-closeout-whatif" not in keys
    assert "4-closeout-plan" in keys
    blob = "\n".join(spec for _key, spec in specs)
    assert "Invalid rate" not in blob
    assert "Weekly invalid rate" not in blob
    assert "Investigation plan" in blob
    assert "not for clinical use" in blob.casefold()


def test_the_page_shows_the_saved_week_when_the_mart_is_present(monkeypatch, tmp_path):
    import duckdb
    import streamlit as st

    db = tmp_path / "warehouse.duckdb"
    connection = duckdb.connect(str(db))
    connection.execute(
        """
        create table mart_invalid_rate_by_week (
            scenario_id varchar,
            week_start date,
            runs bigint,
            invalids bigint,
            invalid_rate double,
            days integer
        )
        """
    )
    connection.execute(
        """
        insert into mart_invalid_rate_by_week values
            ('bad_lot', date '2025-04-14', 80, 8, 0.1, 6)
        """
    )
    connection.close()
    monkeypatch.setenv("INVALID_MART_PATH", str(db))
    st.cache_data.clear()
    app = _run_app(monkeypatch)
    assert "Saved rate table" not in _visible(app)
    app.session_state["scenario_id"] = "bad_lot"
    app.session_state["locked_case"] = "bad_lot"
    app.session_state["unlocked_week"] = 4
    app.session_state["story_week"] = 4
    app.session_state["finished"] = False
    app.run()
    assert not app.exception, app.exception
    visible = _visible(app)
    assert "Saved rate table, week starting 2025-04-14" in visible
    assert "8 of 80" in visible
    assert "10.00%" in visible
    assert "(6 days)" in visible


def test_the_page_omits_the_saved_week_when_the_mart_is_missing(monkeypatch, tmp_path):
    import streamlit as st

    monkeypatch.setenv("INVALID_MART_PATH", str(tmp_path / "missing.duckdb"))
    st.cache_data.clear()
    app = _run_app(monkeypatch)
    visible = _visible(app)
    assert "Saved rate table" not in visible
    assert "Week 1 of 4" in visible


def test_cold_ticket_without_case_stays_on_the_default_scenario(monkeypatch):
    app = _fresh_app(monkeypatch, {"ticket": "W1-roche"})
    assert app.session_state["scenario_id"] == "bad_lot"
    assert "not open in this session" in _visible(app)
    app = _click_key(app, "ticket-back")
    assert app.session_state["story_week"] == 1
    assert app.session_state["done_parts"] == []
    assert "Action Items" not in _visible(app)


def _set_jira(monkeypatch, *, passcode: str | None = "owner-pass") -> None:
    monkeypatch.setenv("JIRA_SITE", "https://example.atlassian.net")
    monkeypatch.setenv("JIRA_EMAIL", "pm@example.com")
    monkeypatch.setenv("JIRA_API_TOKEN", "super-secret-token")
    if passcode is None:
        monkeypatch.delenv("JIRA_OWNER_PASSCODE", raising=False)
    else:
        monkeypatch.setenv("JIRA_OWNER_PASSCODE", passcode)


def _patch_jira_transport(monkeypatch, site) -> None:
    from invalid_agent.integrations.jira import clear_board_caches

    clear_board_caches()

    def request(self, method, path, body=None):
        return site.request(method, path, body)

    monkeypatch.setattr("invalid_agent.integrations.jira.HttpxTransport.request", request)


def _button_keys(app) -> set[str]:
    return {str(button.key) for button in app.button}


def _fill_passcode(app, value: str):
    matches = [box for box in app.text_input if str(box.key or "") == "jira-owner-passcode"]
    assert matches, f"missing passcode input; have {[box.key for box in app.text_input]}"
    matches[0].input(value)
    return app


def test_visitor_can_file_without_a_passcode(monkeypatch):
    from test_jira_board import MemorySite

    _set_jira(monkeypatch, passcode=None)
    site = MemorySite()
    _patch_jira_transport(monkeypatch, site)
    _scenario, _frame, app = _boot(monkeypatch)
    _set_jira(monkeypatch, passcode=None)
    app.run()
    assert not app.exception, app.exception
    app = _click_key(app, "show-me")
    visible = _visible(app)
    keys = _button_keys(app)
    assert "jira-file-all" in keys
    assert "jira-sync-plan" in keys
    assert "Jira is read-only on the public demo" not in visible
    app = _click_key(app, "jira-file-all")
    assert not app.exception, app.exception
    created = site.posts("/rest/api/3/issue")
    assert created
    labels = created[-1][2]["fields"]["labels"]
    assert "inv-visitor" in labels
    assert any(str(label).startswith("inv-session-") for label in labels)


def test_the_page_does_not_mark_a_browser_as_the_owner(monkeypatch):
    from test_jira_board import MemorySite

    _set_jira(monkeypatch, passcode="owner-pass")
    site = MemorySite()
    _patch_jira_transport(monkeypatch, site)
    _scenario, _frame, app = _boot(monkeypatch)
    _set_jira(monkeypatch, passcode="owner-pass")
    app.run()
    visible = _visible(app)
    assert "Mark this browser" not in visible
    assert not any(str(item.key) == "jira-passcode" for item in app.text_input)
    app = _click_key(app, "show-me")
    app = _click_key(app, "jira-file-all")
    assert not app.exception, app.exception
    assert app.session_state.get("jira_write_unlocked") is not True
    created = site.posts("/rest/api/3/issue")
    assert created
    assert "inv-visitor" in created[-1][2]["fields"]["labels"]
    before = len(created)
    app = _click_key(app, "jira-file-all")
    assert len(site.posts("/rest/api/3/issue")) == before


def test_a_rerun_does_not_read_jira_status(monkeypatch):
    from test_jira_board import MemorySite

    _set_jira(monkeypatch)
    site = MemorySite()
    site.issues.append(
        {"key": "INV-9", "summary": "T1", "labels": [], "status": "To Do", "type": "Task", "fields": {}}
    )
    _patch_jira_transport(monkeypatch, site)
    app = _run_app(monkeypatch)
    app.session_state["jira_write_unlocked"] = True
    app.session_state["jira_plan_keys"] = {"T1": "INV-9"}
    app.session_state["jira_plan_weeks"] = {"T1": 0}
    site.calls.clear()
    app.run()
    assert not app.exception, app.exception
    assert not [call for call in site.calls if call[0] == "GET"]

    def status_gets():
        return [call for call in site.calls if call[0] == "GET" and "fields=status" in str(call[1])]

    app = _click_key(app, "jira-refresh-status")
    assert len(status_gets()) == 1
    assert "step 1 is To Do" in _visible(app)
    app.run()
    assert len(status_gets()) == 1
    app = _click_key(app, "jira-refresh-status")
    assert len(status_gets()) == 2


def test_two_force_false_reads_within_60s_get_once(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from test_jira_board import MemorySite

    _set_jira(monkeypatch)
    site = MemorySite()
    site.issues.append(
        {"key": "INV-9", "summary": "T1", "labels": [], "status": "To Do", "type": "Task", "fields": {}}
    )
    _patch_jira_transport(monkeypatch, site)

    def script() -> None:
        import streamlit as st

        from app.streamlit_app import _refresh_plan_status

        st.session_state["jira_write_unlocked"] = True
        st.session_state["jira_plan_keys"] = {"T1": "INV-9"}
        _refresh_plan_status(force=False)
        _refresh_plan_status(force=False)

    app = AppTest.from_function(script)
    app.run()
    assert not app.exception, app.exception
    gets = [call for call in site.calls if call[0] == "GET" and "fields=status" in str(call[1])]
    assert len(gets) == 1


def test_plan_status_does_not_follow_the_next_case(monkeypatch):
    from invalid_agent.nodes.planner import build_plan

    _set_jira(monkeypatch)
    app = _run_app(monkeypatch)
    scenario = load_scenario(ROOT / "scenarios" / "bad_lot.yaml")
    plan = build_plan(scenario, {"cause": "bad_reagent_lot", "level": "L-4419"}, week=4)
    statuses = {task["id"]: "AlphaOnly" for task in plan["tasks"]}
    app.session_state["jira_write_unlocked"] = True
    app.session_state["scenario_id"] = "bad_lot"
    app.session_state["locked_case"] = "bad_lot"
    app.session_state["unlocked_week"] = 4
    app.session_state["story_week"] = 4
    app.session_state["finished"] = False
    app.session_state["jira_plan_status"] = statuses
    app.session_state["jira_still_open"] = ["INV-129"]
    app.session_state["jira_plan_keys"] = {task["id"]: f"INV-{task['id']}" for task in plan["tasks"]}
    app.session_state["jira_plan_weeks"] = {task["id"]: int(task["sim_week"]) for task in plan["tasks"]}
    app.run()
    assert not app.exception, app.exception
    visible = _visible(app)
    assert "AlphaOnly" in visible
    app.session_state["scenario_id"] = "drift_clear"
    app.run()
    assert not app.exception, app.exception
    assert "AlphaOnly" not in _visible(app)
    assert app.session_state["jira_plan_status"] == {}
    assert app.session_state["jira_plan_keys"] == {}
    assert app.session_state["jira_still_open"] == []
    app.session_state["unlocked_week"] = 4
    app.session_state["story_week"] = 4
    app.run()
    assert not app.exception, app.exception
    later = _visible(app)
    assert "AlphaOnly" not in later
    assert "week 4 from Jira" not in later


def _success_text(app) -> str:
    return " ".join(str(getattr(item, "value", "") or "") for item in getattr(app, "success", []))


def _fresh_ledger() -> None:
    path = ROOT / "out" / "jira_write_ledger.json"
    if path.exists():
        path.unlink()


def test_sync_plan_banner_names_a_key_and_clears_on_the_next_week(monkeypatch):
    from app.streamlit_app import JIRA_SPINNER
    from test_jira_board import MemorySite

    assert JIRA_SPINNER == "Sending to Jira..."
    from app.streamlit_app import _progress_label
    from invalid_agent.ui.chrome import INK, accent_css

    assert _progress_label(3, 10) == "Sending to Jira..."
    css = accent_css()
    assert "font-size: 1rem" in css
    assert INK in css
    assert "#1C2830" in css
    _fresh_ledger()
    try:
        _set_jira(monkeypatch, passcode=None)
        site = MemorySite()
        _patch_jira_transport(monkeypatch, site)
        _scenario, _frame, app = _boot(monkeypatch)
        _set_jira(monkeypatch, passcode=None)
        app.run()
        assert not app.exception, app.exception
        assert "NaT" not in _visible(app)
        show = next(button for button in app.button if button.key == "show-me")
        assert show.disabled is False
        assert "Sync the plan to Jira" not in _visible(app)
        app = _click_key(app, "show-me")
        app.session_state["jira_busy"] = "plan"
        app.run()
        held = next(item for item in app.button if item.key == "jira-sync-plan")
        assert held.disabled is True
        app.session_state["jira_busy"] = ""
        app.run()
        app = _click_key(app, "jira-sync-plan")
        banner = _success_text(app)
        assert "Created" in banner or "Updated" in banner or "already in Jira" in banner
        links = app.session_state.get("jira_notice_links") or []
        assert any(str(key).startswith("INV-") for key, _url in links)
        app = _click_key(app, "jira-sync-plan")
        again = _success_text(app)
        assert again.strip()
        assert "already in Jira" in again or "Created" in again or "Updated" in again
        button = next(item for item in app.button if item.key == "jira-sync-plan")
        assert button.disabled is False
        assert app.session_state["jira_notice_week"] == 1
        assert app.session_state["jira_notice_source"] == "plan"
        app.session_state["unlocked_week"] = 2
        app.session_state["story_week"] = 2
        app.run()
        assert not app.exception, app.exception
        assert "INV-" not in _success_text(app)
        assert not str(app.session_state.get("jira_notice") or "").strip()
    finally:
        _fresh_ledger()


def test_week_two_chip_answers_roche_with_mech_and_nor(monkeypatch):
    _scenario, _frame, app = _boot(monkeypatch)
    app.session_state["unlocked_week"] = 2
    app.session_state["story_week"] = 2
    app.run()
    assert not app.exception, app.exception
    matches = [button for button in app.button if "which causes bring" in str(button.label).casefold()]
    assert matches, [(button.key, button.label) for button in app.button]
    matches[0].click()
    app.run()
    assert not app.exception, app.exception
    visible = _visible(app)
    assert "doesn't match" not in visible.casefold()
    assert "mechanical problem" in visible
    assert "no usable result" in visible
    assert "INV-MECH" not in visible
    assert "INV-USR (no usable result)" not in visible


def test_a_garbled_code_reply_is_shown_with_the_right_meaning(monkeypatch):
    _scenario, _frame, app = _boot(monkeypatch)
    app.session_state["unlocked_week"] = 2
    app.session_state["story_week"] = 2
    app.session_state["last_reply"] = {
        "week": 2,
        "beat": "pareto",
        "user_text": "typed",
        "text": "The note says INV-USR (no usable result).",
    }
    app.run()
    assert not app.exception, app.exception
    visible = _visible(app)
    assert "used it the wrong way" in visible
    assert "INV-USR (no usable result)" not in visible


def test_show_me_does_not_file_and_resolve_closes_the_session_issue(monkeypatch):
    from invalid_agent.integrations.jira import session_label
    from test_jira_board import MemorySite

    _fresh_ledger()
    try:
        _set_jira(monkeypatch, passcode=None)
        site = MemorySite()
        _patch_jira_transport(monkeypatch, site)
        _scenario, _frame, app = _boot(monkeypatch)
        _set_jira(monkeypatch, passcode=None)
        app.session_state["unlocked_week"] = 3
        app.session_state["story_week"] = 3
        app.run()
        assert not app.exception, app.exception
        before = len(site.posts("/rest/api/3/issue"))
        app = _click_key(app, "show-me")
        assert len(site.posts("/rest/api/3/issue")) == before
        label = session_label(str(app.session_state["jira_session_id"]))
        site.issues.append(
            {
                "key": "INV-55",
                "summary": "side effect",
                "labels": ["inv-visitor", label],
                "status": "To Do",
                "type": "Task",
                "fields": {"labels": ["inv-visitor", label], "summary": "side effect"},
            }
        )
        app.session_state["unlocked_week"] = 4
        app.session_state["story_week"] = 4
        app.run()
        assert not app.exception, app.exception
        assert "Executive slides" in _visible(app)
        app.session_state["open_items"] = list(app.session_state.get("open_items") or [])
        app.session_state["open_items"].append(
            {
                "id": "W1-roche",
                "week": 1,
                "kind": "ticket",
                "text": "Roche ticket from week 1",
                "status": "open",
            }
        )
        scenario_id = str(app.session_state.get("scenario_id") or "")
        app.session_state["jira_keys"][f"{scenario_id}:W1-roche"] = "INV-55"
        app = _click_key(app, "show-me")
        app = _click_key(app, "jira-resolve")
        assert site._by_key("INV-55")["status"] == "Done"
        banner = _success_text(app)
        assert "Closed" in banner
        assert "of your" in banner
        assert "INV-55" not in banner
        links = app.session_state.get("jira_notice_links") or []
        assert any(key == "INV-55" for key, _url in links)
        assert "Roche ticket from week 1" not in _visible(app)
        app.session_state["finished"] = True
        app.session_state["jira_notice"] = ""
        app.run()
        assert "Roche ticket from week 1" not in _visible(app)
        assert "INV-55" not in _success_text(app)
        assert "You finished the four weeks" in _visible(app)
    finally:
        _fresh_ledger()


def test_resolve_counts_every_ticket_this_session_created():
    import streamlit as st

    from app.streamlit_app import _resolve_against_session

    st.session_state.jira_activity = [{"key": f"INV-{number}", "action": "created"} for number in range(150, 168)]
    st.session_state.jira_key_status = {f"INV-{number}": "Done" for number in range(150, 159)}
    text = _resolve_against_session("Closed 9 of your 9 tickets. 0 are still open.", [])
    assert text == "Closed 9 of your 18 tickets. 9 are still open."


def test_a_capped_resolve_keeps_the_reason_in_the_notice():
    import streamlit as st

    from app.streamlit_app import _SESSION_CAP_ONLY, _resolve_against_session

    st.session_state.jira_activity = [{"key": f"INV-{number}", "action": "created"} for number in range(150, 168)]
    st.session_state.jira_key_status = {f"INV-{number}": "Done" for number in range(150, 159)}
    text = _resolve_against_session(_SESSION_CAP_ONLY, [])
    assert "Nothing was sent to Jira" in text
    assert "Closed 9 of your 18 tickets" in text


def test_start_over_returns_to_week_one_and_keeps_jira_keys(monkeypatch):
    _scenario, _frame, app = _boot(monkeypatch)
    keys = {"case:W1-roche": "INV-9"}
    plan_keys = {"T1": "INV-10"}
    statuses = {"INV-9": "Done"}
    app.session_state["unlocked_week"] = 4
    app.session_state["story_week"] = 4
    app.session_state["finished"] = True
    app.session_state["done_parts"] = ["1:eda", "4:closeout"]
    app.session_state["shown_parts"] = ["1:eda", "4:closeout"]
    app.session_state["open_items"] = [
        {"id": "W1-roche", "week": 1, "kind": "ticket", "text": "Roche", "status": "open"}
    ]
    app.session_state["ask_cache"] = {"q": "a"}
    app.session_state["insight_serial"] = 3
    app.session_state["flag_serial"] = 2
    app.session_state["last_reply"] = {"text": "old"}
    app.session_state["deck_bytes"] = b"pptx"
    app.session_state["_scroll_week"] = 4
    app.session_state["jira_keys"] = dict(keys)
    app.session_state["jira_plan_keys"] = dict(plan_keys)
    app.session_state["jira_key_status"] = dict(statuses)
    app.run()
    assert not app.exception, app.exception
    app = _click_key(app, "start-over")
    assert app.session_state["story_week"] == 1
    assert app.session_state["done_parts"] == []
    assert app.session_state["shown_parts"] == []
    assert app.session_state["open_items"] == []
    assert app.session_state["jira_keys"] == keys
    assert app.session_state["jira_plan_keys"] == plan_keys
    assert app.session_state["jira_key_status"] == statuses


def test_a_blocked_create_with_no_ticket_does_not_announce_the_cap():
    import streamlit as st

    from app.streamlit_app import _notice_from_results

    st.session_state.jira_activity = []
    text, links = _notice_from_results(
        [{"ok": False, "action": "rate-limited", "scope": "daily", "limit": 150, "key": ""}]
    )
    assert text.startswith("Nothing was sent to Jira.")
    assert "Jira daily create limit is 150" in text
    assert "isn't connected" not in text
    assert links == []


def test_a_session_cap_after_earlier_creates_keeps_the_cap():
    import streamlit as st

    from app.streamlit_app import _notice_from_results

    st.session_state.jira_activity = [{"key": "INV-4", "action": "created", "url": "https://example/INV-4"}]
    text, links = _notice_from_results(
        [{"ok": False, "action": "rate-limited", "scope": "session", "limit": 25, "key": ""}]
    )
    assert "isn't connected" not in text
    assert "Nothing was sent" not in text
    assert "create limit for this session is 25" in text
    assert links == []


def test_a_reused_ticket_plus_a_cap_keeps_the_link_and_the_cap():
    from app.streamlit_app import _notice_from_results

    text, links = _notice_from_results(
        [
            {"ok": True, "action": "reused", "key": "INV-9", "url": "https://example/INV-9"},
            {"ok": False, "action": "rate-limited", "scope": "daily", "limit": 150, "key": ""},
        ]
    )
    assert "already in Jira" in text
    assert "create limit is 150" in text
    assert "isn't connected" not in text
    assert links == [("INV-9", "https://example/INV-9")]


def test_each_visible_item_is_one_tick_and_a_failed_close_is_not_full():
    import streamlit as st

    from app.streamlit_app import (
        JIRA_NOT_UPDATED,
        _JiraPace,
        _notice_failed,
        _sync_drafts_body,
        _sync_findings_body,
        _sync_resolution_body,
    )

    class Board:
        def browse(self, key):
            return f"https://example/{key}"

        def sync_step(self, **kwargs):
            return {"ok": True, "action": "commented", "key": kwargs["key"], "to": kwargs.get("status")}

        def link(self, parent, child):
            return {"ok": True, "action": "linked", "key": child}

        def close_session_issues(self, **kwargs):
            assert kwargs.get("on_progress") is None
            return []

        def issue_status(self, key):
            return {"ok": True, "status": "To Do"}

    class Counter:
        def __init__(self):
            self.n = 0
            self.action = ""
            self.box = type("Box", (), {"update": staticmethod(lambda *args, **kwargs: None)})()
            self.line = type("Line", (), {"empty": staticmethod(lambda *args, **kwargs: None)})()

        def tick(self, *_args):
            self.n += 1

    def filed(_board, item):
        return {"ok": True, "action": "created", "key": "INV-1", "ticket_id": item.get("id"), "url": "https://example/INV-1"}

    import app.streamlit_app as page

    original = page._ensure_filed
    page._ensure_filed = filed
    try:
        st.session_state.jira_keys = {}
        st.session_state.jira_plan_keys = {}
        st.session_state.jira_activity = []
        st.session_state.jira_creates = 0
        st.session_state.jira_key_status = {}
        st.session_state.scenario_id = "missing"
        st.session_state.open_items = [
            {"id": "W1-a", "week": 1, "kind": "ticket", "company": "Roche", "text": "A", "message": "m"},
            {"id": "W1-b", "week": 1, "kind": "ticket", "company": "Abbott", "text": "B", "message": "m"},
            {"id": "W2-a", "week": 2, "kind": "ticket", "company": "Roche", "code": "INV-MECH", "text": "C", "message": "m", "title": "C", "branch": "Machine"},
        ]
        view = {"explore": {}}
        drafts = Counter()
        _sync_drafts_body(Board(), view, drafts)
        assert drafts.n == 2
        findings = Counter()
        _sync_findings_body(Board(), view, findings)
        assert findings.n == 1
        resolve = Counter()
        _sync_resolution_body(Board(), view, resolve)
        assert resolve.n == 3
    finally:
        page._ensure_filed = original
    pace = _JiraPace(6, "Resolving in Jira...")
    pace.tick()
    pace.close(JIRA_NOT_UPDATED)
    assert _notice_failed(JIRA_NOT_UPDATED)
    assert pace.done == 1
    assert pace.done != pace.total


def test_a_resolve_exception_after_creates_counts_the_session():
    import streamlit as st

    from app.streamlit_app import JIRA_NOT_UPDATED, _resolve_against_session

    st.session_state.jira_activity = [{"key": "INV-1", "action": "created", "url": "https://example/INV-1"}]
    st.session_state.jira_key_status = {"INV-1": "Done"}
    text = _resolve_against_session(JIRA_NOT_UPDATED, [])
    assert "Closed 1 of your 1" in text
    assert "Jira was not updated" in text
    assert "isn't connected" not in text


def test_a_resolve_that_sends_nothing_keeps_the_cap_and_a_reused_link():
    import streamlit as st

    from app.streamlit_app import JIRA_NOT_UPDATED, _JiraPace, _notice_failed, _notice_from_results

    st.session_state.jira_activity = []
    st.session_state.jira_keys = {}
    st.session_state.jira_plan_keys = {}
    st.session_state.open_items = [
        {"id": "W1-roche", "week": 1, "kind": "ticket", "text": "Roche ticket", "status": "Open"},
        {"id": "W1-abbott", "week": 1, "kind": "ticket", "text": "Abbott ticket", "status": "Open"},
    ]
    daily, links = _notice_from_results(
        [{"ok": False, "action": "rate-limited", "scope": "daily", "limit": 150, "key": ""}],
        purpose="resolve",
    )
    assert daily == (
        "Closed 0 of your 2 tickets. 2 are still open. "
        "These tickets were never filed in Jira today because the daily limit was reached, "
        "so there is nothing to close."
    )
    assert "create limit" not in daily
    assert links == []
    st.session_state.open_items = []
    empty, empty_links = _notice_from_results(
        [{"ok": False, "action": "rate-limited", "scope": "daily", "limit": 150, "key": ""}],
        purpose="resolve",
    )
    assert empty == (
        "Nothing was sent to Jira. These tickets were never filed in Jira today "
        "because the daily limit was reached, so there is nothing to close."
    )
    assert "Closed 0 of your 0" not in empty
    assert _notice_failed(empty)
    assert empty_links == []
    session, _links = _notice_from_results(
        [{"ok": False, "action": "rate-limited", "scope": "session", "limit": 25, "key": ""}],
        purpose="resolve",
    )
    assert session == "Nothing was sent to Jira. Jira create limit for this session is 25. No further issues were filed."
    reused, reused_links = _notice_from_results(
        [
            {"ok": True, "action": "reused", "key": "INV-9", "url": "https://example/INV-9"},
            {"ok": False, "action": "rate-limited", "scope": "daily", "limit": 150, "key": ""},
        ],
        purpose="resolve",
    )
    assert "already in Jira" in reused
    assert "create limit is 150" in reused
    assert reused_links == [("INV-9", "https://example/INV-9")]
    partial = "Closed 1 of your 2 tickets. 1 is still open. 1 could not be closed."
    mixed = f"Closed 1 of your 1 ticket. 0 are still open. {JIRA_NOT_UPDATED}"
    assert _notice_failed(partial)
    assert _notice_failed(mixed)
    pace = _JiraPace(2, "Resolving in Jira...")
    pace.tick()
    recorded: list[str] = []
    pace.line.markdown = lambda text: recorded.append(str(text))
    pace.line.empty = lambda: recorded.append("empty")
    pace.close(partial)
    assert recorded == ["empty"]
    assert pace.done == 1
    assert pace.done != pace.total


def test_a_real_cap_after_a_create_is_still_named():
    from app.streamlit_app import _notice_from_results

    text, _links = _notice_from_results(
        [
            {"ok": True, "action": "created", "key": "INV-1", "url": "https://example/INV-1"},
            {"ok": False, "action": "rate-limited", "scope": "daily", "limit": 150, "key": ""},
        ]
    )
    assert "Created 1" in text
    assert "create limit is 150" in text


def test_the_finding_and_the_plan_sync_wait_for_show_me(monkeypatch):
    from test_jira_board import MemorySite

    _fresh_ledger()
    try:
        _set_jira(monkeypatch, passcode=None)
        _patch_jira_transport(monkeypatch, MemorySite())
        _scenario, _frame, app = _boot(monkeypatch)
        _set_jira(monkeypatch, passcode=None)
        app.run()
        visible = _visible(app)
        assert "That is the week-1 finding" not in visible
        assert "Roche, Abbott Labs, and Siemens are over 1%" not in visible
        assert "Invalid by company exceeding 1%" not in visible
        assert "Sync the plan to Jira" not in visible
        assert "jira-sync-plan" not in _button_keys(app)
        _assert_share_phrase_absent(app)
        app = _click_key(app, "show-me")
        visible = _visible(app)
        assert "Invalid by company exceeding 1%" in visible
        plan_at = visible.find("**Summary plan**")
        if plan_at < 0:
            plan_at = visible.find("Summary plan")
        button_at = visible.find("Sync the plan to Jira")
        assert plan_at >= 0 and button_at > plan_at
        assert "jira-sync-plan" in _button_keys(app)
    finally:
        _fresh_ledger()


def test_later_weeks_hide_the_finding_and_week_three_tickets_until_show_me(monkeypatch):
    from test_jira_board import MemorySite

    _fresh_ledger()
    try:
        _set_jira(monkeypatch, passcode=None)
        _patch_jira_transport(monkeypatch, MemorySite())
        _scenario, _frame, app = _boot(monkeypatch)
        _set_jira(monkeypatch, passcode=None)
        app.session_state["unlocked_week"] = 4
        app.session_state["story_week"] = 2
        app.run()
        visible = _visible(app)
        assert "Smallest set that gets under 1%" not in visible
        assert "Projected share " not in visible
        assert "over 1%" not in visible
        assert not any(key.startswith("ticket-draft-") for key in _button_keys(app))
        app = _click_key(app, "show-me")
        shown = _visible(app)
        assert "Smallest set that gets under 1%" in shown
        assert "Week 2 cause charts" in shown
        assert "mechanical problem 53" in shown
        assert any(key.startswith("ticket-draft-") for key in _button_keys(app))
        app.session_state["story_week"] = 3
        app.run()
        keys = _button_keys(app)
        assert not any(key.startswith("ticket-issue-") for key in keys)
        assert "File in Jira" not in _visible(app)
        app = _click_key(app, "show-me")
        assert any(key.startswith("ticket-issue-") for key in _button_keys(app))
        app.session_state["story_week"] = 4
        app.run()
        assert "Projected invalid share" not in _visible(app)
        app = _click_key(app, "show-me")
        assert "Projected invalid share" in _visible(app)
    finally:
        _fresh_ledger()


def _tell(app, text: str):
    box = next(item for item in app.text_input if str(item.key or "").startswith("talk_text_"))
    box.set_value(text)
    tell = next(item for item in app.button if item.label == "Tell the agent")
    tell.click()
    app.run()
    assert not app.exception, app.exception
    return app


def _week_still_hidden(app, week: int) -> None:
    visible = _visible(app)
    step = {1: "eda", 2: "pareto", 3: "responses", 4: "closeout"}[week]
    assert f"{week}:{step}" not in (app.session_state.get("shown_parts") or [])
    _assert_share_phrase_absent(app)
    show = next(button for button in app.button if button.key == "show-me")
    assert not show.disabled
    if week == 1:
        assert "That is the week-1 finding" not in visible
        assert "Invalid by company exceeding 1%" not in visible
        assert "Action Items" not in visible
        assert "File in Jira" not in visible
        assert "File all in Jira" not in visible
        assert "jira-sync-plan" not in _button_keys(app)
    elif week == 2:
        assert "Smallest set that gets under 1%" not in visible
        assert "over 1%" not in visible
        assert not any(key.startswith("ticket-draft-") for key in _button_keys(app))
    elif week == 3:
        assert not any(key.startswith("ticket-issue-") for key in _button_keys(app))
        assert "File in Jira" not in visible
    else:
        assert "Projected invalid share" not in visible


def _week_is_open(app, week: int) -> None:
    visible = _visible(app)
    step = {1: "eda", 2: "pareto", 3: "responses", 4: "closeout"}[week]
    assert f"{week}:{step}" in app.session_state["shown_parts"]
    assert f"{week}:{step}" in app.session_state["done_parts"]
    _assert_share_phrase_absent(app)
    show = next(button for button in app.button if button.key == "show-me")
    assert show.disabled
    if week == 1:
        assert "Invalid by company exceeding 1%" in visible
        assert "Invalid by company exceeding 1%" in visible
        assert "Action Items" in visible
        assert "File in Jira" in visible
        assert "File all in Jira" in visible
        assert "jira-sync-plan" in _button_keys(app)
    elif week == 2:
        assert "Smallest set that gets under 1%" in visible
        assert "over 1%" in visible
        assert any(key.startswith("ticket-draft-") for key in _button_keys(app))
    elif week == 3:
        assert any(key.startswith("ticket-issue-") for key in _button_keys(app))
    else:
        assert "Projected invalid share" in visible


def test_a_matching_typed_answer_reveals_the_finding_and_the_plan_sync(monkeypatch):
    from invalid_agent.llm import GroqLLM
    from test_jira_board import MemorySite

    _fresh_ledger()
    try:
        monkeypatch.setattr(
            GroqLLM,
            "complete",
            lambda self, *args, **kwargs: (
                "The counts support the names you gave.\n"
                '{"meets_goal": true, "reason": "named", "companies": ["Roche", "Abbott Labs", "Siemens"]}'
            ),
        )
        _set_jira(monkeypatch, passcode=None)
        _patch_jira_transport(monkeypatch, MemorySite())
        _scenario, _frame, app = _boot(monkeypatch)
        _set_jira(monkeypatch, passcode=None)
        monkeypatch.setenv("LLM_BACKEND", "groq")
        monkeypatch.setenv("GROQ_API_KEY", "not-a-real-key")
        app.run()
        app = _tell(app, "Roche is over 1%. Abbott Labs is over 1%. Siemens is over 1%.")
        _week_is_open(app, 1)
        app.run()
        assert not app.exception, app.exception
        _week_is_open(app, 1)
        app.session_state["finished"] = True
        app.session_state["unlocked_week"] = 4
        app.run()
        app = _click_key(app, "start-over")
        assert app.session_state["shown_parts"] == []
        assert app.session_state["done_parts"] == []
        _week_still_hidden(app, 1)
    finally:
        _fresh_ledger()


def test_a_typed_answer_that_does_not_match_stays_hidden(monkeypatch):
    from invalid_agent.llm import GroqLLM
    from test_jira_board import MemorySite

    replies = [
        'The names are not the flagged set.\n{"meets_goal": false, "reason": "no", "companies": []}',
        (
            "The counts support the names you gave.\n"
            '{"meets_goal": true, "reason": "named", "companies": ["Roche", "Abbott Labs", "Siemens"]}'
        ),
        (
            "The counts support the names you gave.\n"
            '{"meets_goal": true, "reason": "named", "companies": ["Roche", "Abbott Labs", "Siemens"]}'
        ),
        'That is not this week\'s count.\n{"meets_goal": false, "reason": "unrelated", "companies": []}',
    ]

    def complete(self, *args, **kwargs):
        return replies.pop(0)

    _fresh_ledger()
    try:
        monkeypatch.setattr(GroqLLM, "complete", complete)
        _set_jira(monkeypatch, passcode=None)
        _patch_jira_transport(monkeypatch, MemorySite())
        _scenario, _frame, app = _boot(monkeypatch)
        _set_jira(monkeypatch, passcode=None)
        monkeypatch.setenv("LLM_BACKEND", "groq")
        monkeypatch.setenv("GROQ_API_KEY", "not-a-real-key")
        app.run()
        app = _tell(app, "Roche is over 1%. Abbott Labs is over 1%. Siemens is over 1%.")
        _week_still_hidden(app, 1)
        app = _tell(app, "Beckman is the only company over 1%.")
        _week_still_hidden(app, 1)
        app = _tell(app, "")
        _week_still_hidden(app, 1)
        app = _tell(app, "the weather is nice today")
        _week_still_hidden(app, 1)
        assert "1:eda" not in app.session_state["done_parts"]
    finally:
        _fresh_ledger()


def test_a_matching_typed_answer_that_names_the_chart_still_reveals(monkeypatch):
    from invalid_agent.llm import GroqLLM
    from test_jira_board import MemorySite

    messages = {
        1: "From the Pareto, Roche, Abbott Labs, and Siemens are over 1%.",
        2: (
            "From the Pareto, Roche needs INV-MECH and INV-NOR, Abbott Labs needs INV-MECH, "
            "and Siemens needs INV-MECH and INV-USR."
        ),
        3: (
            "On the fishbone, Roche INV-MECH is Machine, Roche INV-NOR is Material, "
            "Abbott Labs INV-MECH is Machine, Siemens INV-MECH is Machine, "
            "and Siemens INV-USR is Man."
        ),
        4: "On the timeline, Roche, Abbott and Siemens get under 1% after the corrective action.",
    }

    def complete(self, *args, **kwargs):
        return (
            "The counts support the names you gave.\n"
            '{"meets_goal": true, "reason": "named", "companies": ["Roche", "Abbott Labs", "Siemens"]}'
        )

    _fresh_ledger()
    try:
        monkeypatch.setattr(GroqLLM, "complete", complete)
        _set_jira(monkeypatch, passcode=None)
        _patch_jira_transport(monkeypatch, MemorySite())
        _scenario, _frame, app = _boot(monkeypatch)
        _set_jira(monkeypatch, passcode=None)
        monkeypatch.setenv("LLM_BACKEND", "groq")
        monkeypatch.setenv("GROQ_API_KEY", "not-a-real-key")
        app.session_state["unlocked_week"] = 4
        for week, text in messages.items():
            app.session_state["story_week"] = week
            app.session_state["done_parts"] = []
            app.session_state["shown_parts"] = []
            app.run()
            app = _tell(app, text)
            _week_is_open(app, week)
            nxt = next(button for button in app.button if button.key == "next")
            assert nxt.disabled is False
    finally:
        _fresh_ledger()


def test_a_matching_typed_answer_reveals_weeks_two_through_four(monkeypatch):
    from invalid_agent.llm import GroqLLM
    from test_jira_board import MemorySite

    replies = {
        2: (
            "The counts support the causes you named.\n"
            '{"meets_goal": true, "reason": "named", "companies": []}'
        ),
        3: (
            "Each issue is on the notes.\n"
            '{"meets_goal": true, "reason": "named", "companies": []}'
        ),
        4: (
            "Each plan gets under 1%.\n"
            '{"meets_goal": true, "reason": "named", "companies": []}'
        ),
    }
    messages = {
        2: (
            "Roche needs INV-MECH and INV-NOR, Abbott Labs needs INV-MECH, "
            "and Siemens needs INV-MECH and INV-USR."
        ),
        3: (
            "Roche INV-MECH is Machine, Roche INV-NOR is Material, "
            "Abbott Labs INV-MECH is Machine, Siemens INV-MECH is Machine, "
            "and Siemens INV-USR is Man."
        ),
        4: "Roche, Abbott and Siemens get under 1% after the corrective action.",
    }
    misses = {
        2: "Beckman needs INV-MECH.",
        3: "Nobody has an issue.",
        4: "Beckman gets under 1%.",
    }

    def complete(self, *args, **kwargs):
        return replies[app.session_state["story_week"]]

    _fresh_ledger()
    try:
        monkeypatch.setattr(GroqLLM, "complete", complete)
        _set_jira(monkeypatch, passcode=None)
        _patch_jira_transport(monkeypatch, MemorySite())
        _scenario, _frame, app = _boot(monkeypatch)
        _set_jira(monkeypatch, passcode=None)
        monkeypatch.setenv("LLM_BACKEND", "groq")
        monkeypatch.setenv("GROQ_API_KEY", "not-a-real-key")
        app.session_state["unlocked_week"] = 4
        for week in (2, 3, 4):
            app.session_state["story_week"] = week
            app.session_state["done_parts"] = []
            app.session_state["shown_parts"] = []
            app.run()
            app = _tell(app, misses[week])
            _week_still_hidden(app, week)
            app = _tell(app, messages[week])
            _week_is_open(app, week)
            app.run()
            _week_is_open(app, week)
    finally:
        _fresh_ledger()


def test_a_jira_click_shows_the_notice_without_another_interaction(monkeypatch):
    from test_jira_board import MemorySite

    _fresh_ledger()
    try:
        _set_jira(monkeypatch, passcode=None)
        _patch_jira_transport(monkeypatch, MemorySite())
        monkeypatch.setattr(
            "invalid_agent.integrations.jira.TicketBoard._created_today",
            lambda self: 150,
        )
        _scenario, _frame, app = _boot(monkeypatch)
        _set_jira(monkeypatch, passcode=None)
        app.run()
        app = _click_key(app, "show-me")
        app = _click_key(app, "jira-sync-plan")
        warnings = [str(item.value) for item in app.warning]
        assert any(
            "Nothing was sent to Jira." in text and "Jira daily create limit is 150" in text
            for text in warnings
        )
        assert "create limit" not in _success_text(app)
    finally:
        _fresh_ledger()


def test_the_plan_button_is_disabled_while_the_send_runs(monkeypatch):
    import sys

    import streamlit as st
    from streamlit.runtime.scriptrunner import get_script_run_ctx
    from streamlit.testing.v1.element_tree import parse_tree_from_messages

    from test_jira_board import MemorySite

    _fresh_ledger()
    try:
        _set_jira(monkeypatch, passcode=None)
        _patch_jira_transport(monkeypatch, MemorySite())
        _scenario, _frame, app = _boot(monkeypatch)
        _set_jira(monkeypatch, passcode=None)
        app.run()
        app = _click_key(app, "show-me")
        seen = {"writes": 0, "busy": "", "disabled": None}

        def spy(view, scenario, week):
            del view, scenario, week
            ctx = get_script_run_ctx()
            runner = ctx._enqueue.__self__
            app._tree = parse_tree_from_messages(runner.forward_msgs())
            seen["busy"] = str(app.session_state.get("jira_busy") or "")
            seen["disabled"] = bool(app.button(key="jira-sync-plan").disabled)
            seen["writes"] += 1

        original_button = st.button

        def wrapped_button(label, *args, **kwargs):
            result = original_button(label, *args, **kwargs)
            if kwargs.get("key") == "jira-sync-plan":
                sys.modules["__main__"]._sync_plan = spy
            return result

        monkeypatch.setattr(st, "button", wrapped_button)
        app = _click_key(app, "jira-sync-plan")
        assert seen["busy"] == "plan"
        assert seen["disabled"] is True
        assert seen["writes"] == 1
        app.run()
        assert seen["writes"] == 1
    finally:
        _fresh_ledger()


def test_resolve_of_unfiled_tickets_does_not_announce_a_create(monkeypatch):
    from test_jira_board import MemorySite

    _fresh_ledger()
    try:
        _set_jira(monkeypatch, passcode=None)
        _patch_jira_transport(monkeypatch, MemorySite())
        monkeypatch.setattr(
            "invalid_agent.integrations.jira.TicketBoard._created_today",
            lambda self: 150,
        )
        _scenario, _frame, app = _boot(monkeypatch)
        _set_jira(monkeypatch, passcode=None)
        app.session_state["unlocked_week"] = 4
        app.session_state["story_week"] = 4
        app.session_state["jira_keys"] = {}
        app.session_state["jira_plan_keys"] = {}
        app.session_state["jira_activity"] = []
        app.run()
        app = _click_key(app, "show-me")
        app = _click_key(app, "jira-resolve")
        warnings = " ".join(str(item.value) for item in app.warning)
        assert "were never filed in Jira today because the daily limit was reached" in warnings
        assert "so there is nothing to close." in warnings
        assert "create limit" not in warnings
        assert "nothing to close" not in _success_text(app)
        open_tickets = [
            item
            for item in app.session_state["open_items"]
            if item.get("kind") == "ticket"
            and str(item.get("text") or "").strip()
            and str(item.get("status") or "").casefold() != "done"
        ]
        assert f"Closed 0 of your {len(open_tickets)} " in warnings
    finally:
        _fresh_ledger()


def test_connected_plan_sync_uses_the_plan_tasks_expander(monkeypatch):
    from test_jira_board import MemorySite

    _fresh_ledger()
    try:
        _set_jira(monkeypatch, passcode=None)
        _patch_jira_transport(monkeypatch, MemorySite())
        _scenario, _frame, app = _boot(monkeypatch)
        _set_jira(monkeypatch, passcode=None)
        app.run()
        app = _click_key(app, "show-me")
        app = _click_key(app, "jira-sync-plan")
        labels = [str(item.label) for item in app.expander]
        assert "Plan tasks" not in labels
        assert "Tickets closed" not in labels
        assert "Plan tasks" in _visible(app)
        assert "/jira/software/c/projects/INV/boards" in _visible(app)
        assert "/browse/" not in _visible(app)
        app.session_state["unlocked_week"] = 2
        app.session_state["story_week"] = 2
        app.run()
        assert "jira-sync-plan" not in _button_keys(app)
        assert "jira-sync-drafts" not in _button_keys(app)
        app = _click_key(app, "show-me")
        assert "jira-sync-drafts" in _button_keys(app)
    finally:
        _fresh_ledger()


def test_a_plan_move_does_not_announce_a_create_limit():
    from app.streamlit_app import _notice_from_results

    text, _links = _notice_from_results(
        [
            {"ok": True, "action": "transitioned", "to": "Done", "key": "INV-9", "ticket_id": "plan-T1", "url": ""},
            {"ok": False, "action": "still-open", "key": "INV-8", "scope": "daily", "limit": 150},
        ],
        purpose="plan",
    )
    assert "create limit" not in text
    assert text.startswith("1 plan task is Done because the story had already finished it.")


def test_a_failed_resolve_is_counted_in_the_notice():
    from app.streamlit_app import _SESSION_CAP, _SESSION_CAP_ONLY, _notice_from_results

    done_and_failed, _links = _notice_from_results(
        [
            {"ok": True, "action": "transitioned", "to": "Done", "key": "INV-1", "url": ""},
            {"ok": False, "action": "error", "key": "INV-2", "url": ""},
        ],
        purpose="resolve",
    )
    assert done_and_failed == (
        "Closed 1 of your 2 tickets. 0 are still open. 1 could not be closed."
    )
    done_and_capped, _links = _notice_from_results(
        [
            {"ok": True, "action": "transitioned", "to": "Done", "key": "INV-1", "url": ""},
            {"ok": False, "action": "rate-limited", "scope": "session-writes", "key": "INV-2", "limit": 120},
        ],
        purpose="resolve",
    )
    assert done_and_capped.startswith("Closed 1 of your 2 tickets.")
    assert _SESSION_CAP in done_and_capped
    assert "could not be closed" not in done_and_capped
    empty, _links = _notice_from_results([], purpose="resolve")
    assert empty == "Jira was not updated. The ticket stays in the app."
    keyless, _links = _notice_from_results(
        [{"ok": False, "action": "rate-limited", "scope": "session-writes", "key": "", "limit": 120}],
        purpose="resolve",
    )
    assert keyless == _SESSION_CAP_ONLY
    one, _links = _notice_from_results(
        [{"ok": True, "action": "transitioned", "to": "Done", "key": "INV-9", "url": ""}],
        purpose="resolve",
    )
    assert one.startswith("Closed 1 of your 1 ticket.")


def test_notice_counts_match_the_keys_and_a_full_day_is_a_plain_sentence():
    from app.streamlit_app import JIRA_PAUSED, _notice_from_results

    text, links = _notice_from_results(
        [
            {"ok": True, "action": "already", "key": "INV-1", "url": "https://example/INV-1"},
            {"ok": True, "action": "already", "key": "INV-1", "url": "https://example/INV-1"},
            {"ok": True, "action": "already", "key": "", "url": ""},
            {"ok": True, "action": "reused", "key": "INV-2", "url": ""},
            {"ok": True, "action": "skipped", "key": "INV-3", "url": "https://example/INV-3"},
        ]
    )
    assert "3 already in Jira." in text
    assert [key for key, _url in links] == ["INV-1", "INV-2", "INV-3"]
    paused, empty = _notice_from_results(
        [{"ok": False, "action": "rate-limited", "scope": "daily-writes", "key": "", "limit": 600}]
    )
    assert paused == JIRA_PAUSED
    assert empty == []
    assert "Sending to Jira" not in paused
    one, _links = _notice_from_results(
        [{"ok": True, "action": "transitioned", "to": "Done", "key": "INV-55", "url": "https://example/INV-55"}]
    )
    assert one.startswith("1 ticket is Done: INV-55.")
    moved, _links = _notice_from_results(
        [{"ok": True, "action": "transitioned", "to": "Done", "key": "INV-9", "url": ""}],
        ["This Jira site has no sprint, so the chart stays on the plan."],
        purpose="plan",
    )
    assert moved.startswith("1 plan task is Done because the story had already finished it.")
    assert ". This Jira site has no sprint" in moved
    capped, _links = _notice_from_results(
        [{"ok": False, "action": "rate-limited", "scope": "session-writes", "key": "", "limit": 120}]
    )
    assert capped.startswith("Nothing was sent to Jira.")
    assert "used its Jira writes" not in capped
    two, _links = _notice_from_results(
        [
            {"ok": True, "action": "transitioned", "to": "Done", "key": "INV-92", "url": ""},
            {"ok": True, "action": "transitioned", "to": "Done", "key": "INV-93", "url": ""},
        ]
    )
    assert two.startswith("2 tickets are Done: INV-92 INV-93")


def test_a_full_sandbox_does_not_show_send_progress(monkeypatch):
    import json

    from invalid_agent.integrations.jira import DAILY_WRITE_LIMIT, utc_day
    from app.streamlit_app import JIRA_PAUSED
    from test_jira_board import MemorySite

    path = ROOT / "out" / "jira_write_ledger.json"
    _fresh_ledger()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"date": utc_day(), "writes": DAILY_WRITE_LIMIT}), encoding="utf-8")
        _set_jira(monkeypatch, passcode=None)
        site = MemorySite()
        _patch_jira_transport(monkeypatch, site)
        _scenario, _frame, app = _boot(monkeypatch)
        _set_jira(monkeypatch, passcode=None)
        app.run()
        app = _click_key(app, "show-me")
        app = _click_key(app, "jira-sync-plan")
        assert _success_text(app) == JIRA_PAUSED
        assert "Sending to Jira (" not in _visible(app)
        assert site.issues == []
    finally:
        _fresh_ledger()


def test_a_list_banner_stays_off_the_ticket_and_survives_show_me(monkeypatch):
    from test_jira_board import MemorySite

    _fresh_ledger()
    try:
        _set_jira(monkeypatch, passcode=None)
        site = MemorySite()
        _patch_jira_transport(monkeypatch, site)
        _scenario, _frame, app = _boot(monkeypatch)
        _set_jira(monkeypatch, passcode=None)
        app.run()
        app = _click_key(app, "show-me")
        app = _click_key(app, "jira-sync-plan")
        banner = _success_text(app)
        assert banner.strip()
        app.run()
        assert _success_text(app) == banner
        app.session_state["jira_notice"] = "Created 2 · Already in Jira 1"
        app.session_state["jira_notice_source"] = "plan"
        app.session_state["jira_notice_week"] = 1
        app.session_state["jira_notice_scope"] = "list"
        app.session_state["jira_notice_links"] = [("INV-92", "https://example/INV-92"), ("INV-93", "https://example/INV-93")]
        app.query_params["ticket"] = "W1-roche"
        app.run()
        visible = _visible(app) + _success_text(app)
        assert "Created 2 · Already in Jira 1" not in visible
        assert "INV-92" not in visible
        app.session_state["jira_ticket_notice"] = {
            "id": "W1-roche",
            "text": "Created 1",
            "links": [("INV-40", "https://example/INV-40")],
            "week": 1,
        }
        app.run()
        assert "Created 1" in _success_text(app)
        assert "INV-40" in _visible(app) or "INV-40" in _success_text(app)
        assert "Created 2 · Already in Jira 1" not in _success_text(app)
    finally:
        _fresh_ledger()


def test_a_leftover_jira_busy_flag_does_not_stick_on_the_ticket(monkeypatch):
    from test_jira_board import MemorySite

    _fresh_ledger()
    try:
        _set_jira(monkeypatch, passcode=None)
        _patch_jira_transport(monkeypatch, MemorySite())
        _scenario, _frame, app = _boot(monkeypatch)
        _set_jira(monkeypatch, passcode=None)
        app = _click_key(app, "show-me")
        app.session_state["jira_busy"] = "plan"
        app.run()
        assert app.session_state.get("jira_busy") in {"", None}
        app.query_params["ticket"] = "W1-roche"
        app.run()
        button = next(item for item in app.button if item.key == "jira-ticket-W1-roche")
        assert button.disabled is False
    finally:
        _fresh_ledger()


def test_an_in_flight_jira_run_disables_every_jira_button(monkeypatch):
    from test_jira_board import MemorySite

    _fresh_ledger()
    try:
        _set_jira(monkeypatch, passcode=None)
        _patch_jira_transport(monkeypatch, MemorySite())
        _scenario, _frame, app = _boot(monkeypatch)
        _set_jira(monkeypatch, passcode=None)
        app = _click_key(app, "show-me")
        app.session_state["jira_busy"] = "plan"
        app.run()
        jira_buttons = [button for button in app.button if str(button.key or "").startswith("jira-")]
        assert len(jira_buttons) >= 2
        assert all(button.disabled for button in jira_buttons)
        assert app.session_state.get("jira_busy") in {"", None}
        assert app.session_state.get("jira_running") in {"", None}
    finally:
        _fresh_ledger()


def _company_headers(app) -> list[str]:
    names = []
    for item in app.subheader:
        text = str(item.value)
        folded = text.casefold()
        if any(token in folded for token in ("roche", "abbott", "siemens")):
            names.append(text)
    return names


def test_charts_are_grouped_under_company_headers_before_show_me(monkeypatch):
    _scenario, _frame, app = _boot(monkeypatch)
    assert "All companies" in [str(item.value) for item in app.subheader]
    app.session_state["unlocked_week"] = 4
    app.session_state["story_week"] = 2
    app.run()
    assert _company_headers(app) == ["Roche", "Abbott Labs", "Siemens"]
    assert any(key.startswith("2-pareto") for key, _spec in _plotly_specs(app))
    assert "Smallest set that gets under 1%" not in _visible(app)
    app.session_state["story_week"] = 3
    app.run()
    assert _company_headers(app) == ["Roche", "Abbott Labs", "Siemens"]
    assert any("fishbone" in key for key, _spec in _plotly_specs(app))
    app.session_state["story_week"] = 4
    app.run()
    app = _click_key(app, "show-me")
    assert _company_headers(app)[:3] == ["Roche", "Abbott Labs", "Siemens"]


def test_weeks_three_and_four_do_not_list_earlier_work(monkeypatch):
    _scenario, _frame, app = _boot(monkeypatch)
    app.session_state["unlocked_week"] = 4
    case_id = str(app.session_state["scenario_id"])
    app.session_state["open_items"] = [
        {"week": 1, "kind": "ticket", "text": "Old open ticket", "status": "open", "id": "W1-old"},
        {"week": 1, "kind": "ticket", "text": "Already filed", "status": "open", "id": "W1-filed"},
        {"week": 2, "kind": "ticket", "text": "Finished earlier", "status": "done", "id": "W2-done"},
    ]
    app.session_state["jira_keys"] = {f"{case_id}:W1-filed": "INV-201"}
    app.session_state["jira_still_open"] = ["INV-201", "INV-9"]
    app.session_state["story_week"] = 2
    app.run()
    assert "Still to do from earlier weeks" in _visible(app)
    assert "Old open ticket" in _visible(app)
    for story_week in (3, 4):
        app.session_state["story_week"] = story_week
        app.run()
        visible = _visible(app)
        assert "Still to do from earlier weeks" not in visible
        assert "Old open ticket" not in visible
        assert "Already filed" not in visible
        assert "Finished earlier" not in visible


def test_executive_slides_page_in_the_app(monkeypatch):
    _scenario, _frame, app = _boot(monkeypatch)
    app.session_state["unlocked_week"] = 4
    app.session_state["story_week"] = 4
    app.run()
    visible = _visible(app)
    assert "Executive slides" in visible
    assert "padding-top:56.25%" in visible
    assert "1 / 8" in visible
    assert "Prepare the slides" not in visible
    assert "Download the slides" not in visible
    assert "Download deck (.pptx)" in visible
    assert "table-layout:fixed" in visible
    assert "R Responsible · A Accountable · C Consulted · I Informed" in visible
    assert "Responsible/Accountable" not in visible
    app = _click_key(app, "slide-next")
    shown = _visible(app)
    assert "2 / 8" in shown
    assert "2.63%" in shown
    assert "2.19%" in shown
    assert "3.16%" in shown
    app = _click_key(app, "slide-prev")
    assert "1 / 8" in _visible(app)


def test_finish_deletes_only_issues_this_run_created(monkeypatch):
    from test_jira_board import MemorySite

    _fresh_ledger()
    try:
        site = MemorySite()
        site._n = 200
        _set_jira(monkeypatch, passcode=None)
        _patch_jira_transport(monkeypatch, site)
        _scenario, _frame, app = _boot(monkeypatch)
        _set_jira(monkeypatch, passcode=None)
        app = _click_key(app, "show-me")
        app = _click_key(app, "jira-file-all")
        created = {issue["key"] for issue in site.issues}
        assert created
        assert all(key.startswith("INV-20") for key in created)
        site.issues.append(
            {
                "key": "INV-900",
                "summary": "Someone else's issue",
                "labels": ["leave-this"],
                "status": "To Do",
                "type": "Task",
                "fields": {},
            }
        )
        app.session_state["unlocked_week"] = 4
        app.session_state["story_week"] = 4
        app.run()
        app = _click_key(app, "show-me")
        app = _click_key(app, "next")
        assert not app.exception, app.exception
        notice = str(app.session_state.get("jira_notice") or "")
        assert "Removed" in notice
        assert "could not" not in notice
        assert "super-secret-token" not in _visible(app)
        left = {issue["key"] for issue in site.issues}
        assert left == {"INV-900"}
        app.session_state["finished"] = False
        app.session_state["done_parts"] = ["4:closeout"]
        app.run()
        app = _click_key(app, "next")
        again = str(app.session_state.get("jira_notice") or "")
        assert again == "Nothing new was removed."
        assert "super-secret-token" not in again
        assert {issue["key"] for issue in site.issues} == {"INV-900"}
    finally:
        _fresh_ledger()


def test_finish_reports_a_delete_failure_without_the_token(monkeypatch):
    from test_jira_board import MemorySite

    _fresh_ledger()
    try:
        site = MemorySite()
        site._n = 200
        _set_jira(monkeypatch, passcode=None)
        _patch_jira_transport(monkeypatch, site)
        _scenario, _frame, app = _boot(monkeypatch)
        _set_jira(monkeypatch, passcode=None)
        app = _click_key(app, "show-me")
        app = _click_key(app, "jira-file-all")
        site.deny_delete = True
        app.session_state["unlocked_week"] = 4
        app.session_state["story_week"] = 4
        app.run()
        app = _click_key(app, "show-me")
        app = _click_key(app, "next")
        notice = str(app.session_state.get("jira_notice") or "")
        assert "could not be deleted" in notice
        assert "super-secret-token" not in notice
        assert "super-secret-token" not in _visible(app)
        assert site.issues
        tickets = [item for item in app.session_state["open_items"] if item.get("kind") == "ticket"]
        assert tickets
        assert all(str(item.get("status") or "") != "done" for item in tickets)
        assert "still in the app" in _visible(app)
    finally:
        _fresh_ledger()


def test_finish_reports_a_missing_permission_and_does_not_pretend_it_removed_them(monkeypatch):
    from test_jira_board import MemorySite

    _fresh_ledger()
    try:
        site = MemorySite()
        site._n = 200
        _set_jira(monkeypatch, passcode=None)
        _patch_jira_transport(monkeypatch, site)
        _scenario, _frame, app = _boot(monkeypatch)
        _set_jira(monkeypatch, passcode=None)
        app = _click_key(app, "show-me")
        app = _click_key(app, "jira-file-all")
        created = {issue["key"] for issue in site.issues}
        assert created
        site.delete_error = "You are missing permission to delete this issue"
        app.session_state["unlocked_week"] = 4
        app.session_state["story_week"] = 4
        app.run()
        app = _click_key(app, "show-me")
        app = _click_key(app, "next")
        notice = str(app.session_state.get("jira_notice") or "")
        assert "could not be deleted" in notice
        assert "Nothing new was removed." not in notice
        assert created <= {issue["key"] for issue in site.issues}
        kept = {str(row.get("key") or "") for row in app.session_state.get("jira_activity") or []}
        assert created <= kept
        app.session_state["finished"] = False
        app.session_state["done_parts"] = ["4:closeout"]
        app.run()
        app = _click_key(app, "next")
        again = str(app.session_state.get("jira_notice") or "")
        assert again != "Nothing new was removed."
        assert "could not be deleted" in again
        assert created <= {issue["key"] for issue in site.issues}
    finally:
        _fresh_ledger()


def test_a_plan_axis_question_does_not_reveal_the_week(monkeypatch):
    _scenario, _frame, app = _boot(monkeypatch)
    app.session_state["unlocked_week"] = 4
    app.session_state["story_week"] = 4
    app.run()
    app = _tell(app, "the investigation plan looks about a 1 month timeline by the axis")
    visible = _visible(app)
    assert "28 days, about one month" in visible
    assert "horizontal axis" in visible
    assert "Projected invalid share" not in visible
    assert "4:closeout" not in (app.session_state.get("shown_parts") or [])
    app.session_state["story_week"] = 2
    app.run()
    app = _tell(app, "what does the investigation plan axis show")
    assert "not on this page" in _visible(app)
    assert "2:pareto" not in (app.session_state.get("shown_parts") or [])
