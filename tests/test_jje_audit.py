"""JJE audit weeks on the frozen public extract."""

from pathlib import Path

import pandas as pd

from invalid_agent.data.mapping import INVALID_LABELS, normalize_manufacturer, primary_invalid_code
from invalid_agent.data.frame import frame_from_reports
from invalid_agent.sim.generate import load_scenario
from invalid_agent.ui.audit import cause_set_for, company_table, flagged_companies, short_name
from invalid_agent.ui.story import build_week_view
from invalid_agent.ui.talkback import part_fact, respond

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "openfda_jje.csv"
WEEKS = ("eda", "pareto", "responses", "closeout")
ASKS = (
    "how many complaints are in the dataset",
    "which companies are over 1%",
    "name the biggest invalid category for roche",
    "which companies have too few reports to judge",
)


def _records() -> list[dict]:
    raw = pd.read_csv(FIXTURE, dtype=str).fillna("")
    records = []
    for row in raw.to_dict(orient="records"):
        labels = [part.strip() for part in str(row["product_problems"]).split("|") if part.strip()]
        assert primary_invalid_code(labels) == str(row["invalid_code"])
        row["product_problems"] = labels
        records.append(row)
    return records


def _frame() -> pd.DataFrame:
    scenario = load_scenario(ROOT / "cases" / "openfda_jje.yaml")
    return frame_from_reports(_records(), scenario)


def _view(week: int = 1) -> dict:
    scenario = load_scenario(ROOT / "cases" / "openfda_jje.yaml")
    return build_week_view(scenario, _frame(), week)


def test_label_map_includes_the_missing_phrases():
    assert INVALID_LABELS["program or algorithm execution problem"] == "INV-SW"
    assert INVALID_LABELS["failure to obtain sample"] == "INV-NOR"
    assert INVALID_LABELS["program or algorithm execution failure"] == "INV-SW"
    assert primary_invalid_code(["Program or Algorithm Execution Failure"]) == "INV-SW"


def test_company_table_and_cause_sets_use_the_recomputed_file():
    frame = _frame()
    table = company_table(frame)
    by_name = {row["name"]: row for row in table}
    assert by_name["Roche"]["invalid"] == 81 and by_name["Roche"]["total"] == 2249
    assert by_name["Siemens"]["invalid"] == 13 and by_name["Siemens"]["total"] == 485
    assert by_name["Abbott Labs"]["invalid"] == 10 and by_name["Abbott Labs"]["total"] == 748
    assert by_name["Beckman"]["over"] is False and by_name["Beckman"]["enough"] is True
    assert by_name["Ortho"]["total"] == 64
    assert by_name["Biomerieux Italia"]["invalid"] == 1
    assert short_name("bioMérieux Italia") == "Biomerieux Italia"
    assert short_name("BIOM RIEUX ITALIA") == "Biomerieux Italia"
    assert normalize_manufacturer("BIOM\u00b4RIEUX ITALIA") == "BIOMERIEUX ITALIA"
    assert by_name["Ortho"]["note"] == "too few reports to judge"
    assert by_name["The Binding Site"]["total"] == 3
    assert [row["name"] for row in flagged_companies(table)] == ["Roche", "Abbott Labs", "Siemens"]
    roche = cause_set_for(frame, "Roche", table)
    assert [cause["code"] for cause in roche["causes"]] == ["INV-MECH", "INV-NOR"]
    assert roche["projected"] < 0.01
    abbott = cause_set_for(frame, "Abbott Labs", table)
    assert [cause["code"] for cause in abbott["causes"]] == ["INV-MECH"]
    siemens = cause_set_for(frame, "Siemens", table)
    assert [cause["code"] for cause in siemens["causes"]] == ["INV-MECH", "INV-USR"]
    week1 = _view(1)
    week4 = _view(4)
    assert week1["explore"]["total"] == week4["explore"]["total"] == 4221
    assert "product_problems" not in (week1["explore"]["preview"][0] if week1["explore"]["preview"] else {})


def test_neel_phrases_answer_on_every_week_and_do_not_unlock():
    for week, step in enumerate(WEEKS, start=1):
        view = _view(week)
        for text in ASKS:
            reply = respond(text, view, step, ticket_key="Your ticket 1", flag_key="Flag 1")
            assert reply["confirmed"] is False, (step, text)
            assert "can't answer" not in reply["text"]
            assert "GOOD QUESTION" not in reply["text"]
            assert "NOT QUITE" not in reply["text"]
            assert "charts part" not in reply["text"]
        counted = respond(ASKS[0], view, step, ticket_key="Your ticket 1", flag_key="Flag 1")
        assert "4,221" in counted["text"]


def test_week_two_and_week_three_insights_differ_and_cite_their_charts():
    week2 = _view(2)
    week3 = _view(3)
    _finding2, sentence2 = part_fact(week2, "pareto")
    _finding3, sentence3 = part_fact(week3, "responses")
    assert sentence2 != sentence3
    assert "Week 2 cause charts" in sentence2
    assert "mechanical problem 53" in sentence2
    assert "projected share 0.58%" in sentence2
    assert "fishbone" not in sentence2
    assert "Week 3 notes and fishbone charts" in sentence3
    assert "53 mechanical problem reports on the Machine branch" in sentence3
    assert "projected share" not in sentence3


def test_plan_axis_question_is_answered_from_the_chart_without_groq(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    question = "the investigation plan looks about a 1 month timeline by the axis"
    week4 = _view(4)
    week4["revealed"] = False
    reply = respond(question, week4, "closeout", ticket_key="Your ticket 1", flag_key="Flag 1")
    assert reply["confirmed"] is False
    assert "28 days, about one month" in reply["text"]
    assert "horizontal axis" in reply["text"]
    assert "2025-01-06" in reply["text"]
    assert "Projected invalid share" not in reply["text"]
    earlier = respond(question, _view(2), "pareto", ticket_key="Your ticket 1", flag_key="Flag 1")
    assert earlier["confirmed"] is False
    assert "not on this page" in earlier["text"]
    pareto = respond(
        "what does the horizontal axis of the pareto chart show",
        _view(2),
        "pareto",
        ticket_key="Your ticket 1",
        flag_key="Flag 1",
    )
    assert pareto["confirmed"] is False
    assert "problem type" in pareto["text"]
    assert "horizontal axis" in pareto["text"]
    assert "28 days" not in pareto["text"]
    assert "projected share" not in pareto["text"]
    axis = respond(
        "what does the horizontal axis show?",
        _view(2),
        "pareto",
        ticket_key="Your ticket 1",
        flag_key="Flag 1",
    )
    assert axis["confirmed"] is False
    assert "problem type" in axis["text"]
    assert "company" in axis["text"]
    assert "not on this page" not in axis["text"]
    duration = respond(
        "how long has Roche been over 1%?",
        _view(1),
        "eda",
        ticket_key="Your ticket 1",
        flag_key="Flag 1",
    )
    assert duration["confirmed"] is False
    assert "time axis" in duration["text"]
    assert "Roche" in duration["text"]
    assert "not on this page" not in duration["text"]
    assert "gets under 1%" not in duration["text"]
    month = respond(
        "which month is on the pareto chart?",
        _view(4),
        "closeout",
        ticket_key="Your ticket 1",
        flag_key="Flag 1",
    )
    assert month["confirmed"] is False
    assert "problem type" in month["text"]
    assert "28 days" not in month["text"]
    assert "4:closeout" not in str(month)
    from invalid_agent.ui.weeks import _user_prompt

    brief = _user_prompt(question, week4["explore"], "closeout", week4)
    assert "Horizontal axis: date" in brief
    assert "28 days" in brief
    assert "Do not state the week's finding" in brief


def test_each_week_prompt_stays_under_the_input_cap():
    from invalid_agent.ui.prompt_budget import PROMPT_TOKEN_CAP, fit_user, prompt_tokens
    from invalid_agent.ui.week1 import RUBRIC
    from invalid_agent.ui.week1 import _user_prompt as week1_prompt
    from invalid_agent.ui.weeks import _rubric
    from invalid_agent.ui.weeks import _user_prompt

    question = "the investigation plan looks about a 1 month timeline by the axis"
    measured: dict[int, int] = {}
    for week, step in enumerate(WEEKS, start=1):
        view = _view(week)
        view["revealed"] = False
        if week == 1:
            system = RUBRIC
            user = week1_prompt(question, view["explore"], view)
        else:
            system = _rubric(step)
            user = _user_prompt(question, view["explore"], step, view)
        measured[week] = prompt_tokens(system, user)
        assert measured[week] <= PROMPT_TOKEN_CAP
        assert question in user
        assert "User:" in user
        assert "projected share" not in user.casefold()
    view = _view(4)
    view["revealed"] = True
    opened = _user_prompt(question, view["explore"], "closeout", view)
    measured[5] = prompt_tokens(_rubric("closeout"), opened)
    assert measured[5] <= PROMPT_TOKEN_CAP
    huge = "x" * 20000
    packed = fit_user(RUBRIC, ["Table:\nRoche | 81 | 2249", huge], question)
    assert prompt_tokens(RUBRIC, packed) <= PROMPT_TOKEN_CAP
    assert "Roche | 81 | 2249" in packed
    assert question in packed
    assert huge not in packed
    assert all(size <= PROMPT_TOKEN_CAP for size in measured.values()), measured


def test_goal_claim_unlocks_and_show_me_logs_the_same_fact():
    expectations = {
        "eda": "Roche, Abbott Labs, and Siemens are over 1%.",
        "pareto": "Week 2 cause charts. Roche: mechanical problem 53, no usable result 15, projected share 0.58%; Abbott Labs: mechanical problem or software abort tied at 4, projected share 0.80%; Siemens: mechanical problem 8, someone used it the wrong way 4, projected share 0.21%.",
        "responses": "Week 3 notes and fishbone charts. Roche: 53 mechanical problem reports on the Machine branch, also listed with High Test Results; Roche: 15 no usable result reports on the Material branch, also listed with Incorrect, Inadequate or Imprecise Result or Readings; Abbott Labs: 4 mechanical problem reports on the Machine branch, also listed with Incorrect, Inadequate or Imprecise Result or Readings; Siemens: 8 mechanical problem reports on the Machine branch; Siemens: 4 someone used it the wrong way reports on the Man branch.",
        "closeout": "Roche gets under 1%, Abbott Labs gets under 1%, and Siemens gets under 1%.",
    }
    for week, step in enumerate(WEEKS, start=1):
        view = _view(week)
        finding, sentence = part_fact(view, step)
        assert sentence == expectations[step], sentence
        reply = respond(sentence, view, step, ticket_key="Your ticket 1", flag_key="Flag 1")
        assert reply["confirmed"] is False
        assert not reply["text"].startswith("YEP")
        assert "GOOD QUESTION" not in reply["text"]
        assert "I can look up" not in reply["text"]
        asked = respond("which companies are over 1%", view, step, ticket_key="Your ticket 1", flag_key="Flag 1")
        assert asked["confirmed"] is False


def test_guard_rejects_company_swap_on_new_tools():
    from invalid_agent.ui import explore

    view = _view(2)
    facts = view["explore"]

    class Swap:
        def select_tools(self, text, specs):
            return [{"name": "threshold_flags", "arguments": {}}]

        def phrase(self, text, results):
            return "Siemens is at 3.60% (81 of 2249), Roche is at 2.68% (13 of 485), Abbott Labs 1.34% (10 of 748)."

    template = explore._sentence_for(explore.run_tool("threshold_flags", {}, facts), facts, view)
    assert explore._answer_with_client("x", facts, view, Swap()) == template

    class Foreign:
        def select_tools(self, text, specs):
            return [{"name": "company_causes", "arguments": {"company": "Roche"}}]

        def phrase(self, text, results):
            return "Siemens needs INV-MECH (53) and INV-NOR (15)."

    cause = explore._sentence_for(explore.run_tool("company_causes", {"company": "Roche"}, facts), facts, view)
    assert explore._answer_with_client("x", facts, view, Foreign()) == cause


def test_goal_claims_reject_wrong_companies_codes_branches_and_numbers():
    bad = {
        "eda": (
            "Roche, Abbott Labs, Siemens, and Beckman are over 1%.",
            "Roche, Abbott Labs, and Siemens are over 10%",
            "Roche, Abbott Labs, and Siemens are over 1.5%",
            "Roche, Abbott Labs, and Siemens are under 1%, everyone else over 1%",
            "Roche 99 of 2250, Abbott Labs 10 of 748, Siemens 13 of 485 are over 1%",
            "Roche, Abbott Labs, and Siemens are over 1% except Siemens",
            "Roche and Siemens are over 1%",
        ),
        "pareto": (
            "Roche needs INV-MECH, Abbott Labs needs INV-NOR, and Siemens needs INV-USR to get under 1%.",
            "Roche needs INV-MECH and INV-NOR and INV-CAL and INV-SW, Abbott Labs needs INV-MECH, Siemens needs INV-MECH and INV-USR to get under 1%",
            "Roche INV-MECH INV-NOR Abbott Labs INV-MECH Siemens INV-MECH INV-USR under 10%",
        ),
        "responses": (
            "Roche INV-MECH is Machine, Roche INV-NOR is Material, Abbott Labs INV-MECH is Machine, Siemens INV-MECH is Man, and Siemens INV-USR is Machine.",
        ),
        "closeout": (
            "Roche gets under 1%, Abbott Labs gets under 1%, and Siemens stays over 1%",
            "Roche and Abbott Labs get under 1%",
        ),
    }
    for week, step in enumerate(WEEKS, start=1):
        view = _view(week)
        for text in bad[step]:
            reply = respond(text, view, step, ticket_key="Your ticket 1", flag_key="Flag 1")
            assert reply["confirmed"] is False, (step, text)


def test_the_roche_cause_chip_names_mech_and_nor():
    view = _view(2)
    reply = respond(
        "which causes bring Roche under 1%",
        view,
        "pareto",
        ticket_key="Your ticket 1",
        flag_key="Flag 1",
    )
    text = reply["text"]
    assert "doesn't match" not in text.casefold()
    assert "INV-MECH" in text
    assert "INV-NOR" in text
    assert "no usable result (INV-USR)" not in text
    assert reply["confirmed"] is False


def test_a_wrong_code_parenthetical_is_rewritten():
    from invalid_agent.ui.plain import correct_code_labels, gloss_once

    fixed = correct_code_labels("INV-USR (no usable result)")
    assert fixed == "INV-USR (someone used it the wrong way)"
    swapped = correct_code_labels("no usable result (INV-USR)")
    assert swapped == "INV-USR (someone used it the wrong way)"
    tied = "INV-MECH or INV-SW (tied at 4), INV-NOR (12%), INV-MECH (12)"
    assert correct_code_labels(tied) == tied
    shown = gloss_once("INV-USR (no usable result)", set())
    assert shown == "INV-USR (someone used it the wrong way)"
    tied_gloss = gloss_once(
        "Roche needs INV-MECH and INV-NOR, Abbott Labs needs INV-MECH or INV-SW (tied at 4).",
        set(),
    )
    assert tied_gloss.count("INV-MECH (mechanical problem)") == 1
    assert "INV-SW (software abort, tied at 4)" in tied_gloss
    assert "INV-NOR (no usable result)" in tied_gloss
    assert "tied at 4" in tied_gloss
    assert "(software abort) (tied at 4)" not in tied_gloss
    assert "a mechanical problem (INV-MECH)" not in tied_gloss
    again = gloss_once("Roche INV-MECH is Machine.", set())
    assert again == "Roche INV-MECH (mechanical problem) is Machine."
    titled = gloss_once("Data alert: mechanical problem (INV-MECH)", set())
    assert titled == "Data alert: mechanical problem (INV-MECH)"
    kept = gloss_once("INV-NOR (12%) and INV-MECH (12).", set())
    assert "INV-NOR (no usable result, 12%)" in kept
    assert "INV-MECH (mechanical problem, 12)" in kept


def test_week_one_too_few_chip_names_ortho_not_the_flagged_set():
    from invalid_agent.ui.audit import prompts_for
    from invalid_agent.ui.week1 import judge_week1
    from invalid_agent.ui.weeks import chip_reply

    view = _view(1)
    facts = view["explore"]
    prompt = next(item for item in prompts_for("eda", facts) if "too few" in item)
    reply = chip_reply(prompt, facts, "eda")
    assert reply is not None
    assert "Ortho (1/64 = 1.56%)" in reply
    assert "too few reports to judge" in reply
    assert "Roche, Abbott Labs, and Siemens are over 1%" not in reply
    assert "Roche" not in reply
    shown = judge_week1(prompt, view, None)
    assert "Ortho (1/64 = 1.56%)" in shown.text
    assert "Roche" not in shown.text


def test_over_one_chip_keeps_small_companies_out_of_the_flagged_line():
    from invalid_agent.ui.week1 import judge_week1

    view = _view(1)

    class Dump:
        model = "llama"

        def complete(self, **_kwargs):
            return (
                "Ortho, Roche, Abbott Labs, and Siemens are over 1%. "
                "The document does not explicitly state that the company is safe.\n"
                '{"meets_goal": false, "reason": "question", "companies": ["Ortho", "Roche"]}'
            )

    shown = judge_week1("which companies are over 1%", view, Dump())
    assert shown.text.startswith("Over 1% with enough reports: Roche")
    assert "too few reports to judge" in shown.text
    assert "Ortho" in shown.text.split("Too few", 1)[-1]
    assert "Ortho" not in shown.text.split("Too few", 1)[0]
    assert "does not explicitly" not in shown.text


def test_a_siemens_cause_question_answers_from_the_table():
    from invalid_agent.ui.weeks import judge_week

    view = _view(2)

    class Dump:
        model = "llama"

        def complete(self, **_kwargs):
            raise AssertionError("the table already answers this")

    shown = judge_week("which causes bring Siemens under 1%?", view, Dump(), "pareto")
    assert shown.meets_goal is False
    assert shown.text.startswith("Siemens needs ")
    assert "INV-" in shown.text
    assert "document" not in shown.text.casefold()


def test_week_one_does_not_say_a_later_weeks_finding():
    view = _view(1)
    for text in ("which causes bring Roche under 1%", "what is the projected invalid share after the fix"):
        reply = respond(text, view, "eda", ticket_key="Your ticket 1", flag_key="Flag 1")
        assert "0.58" not in reply["text"], text
        assert "INV-NOR (15)" not in reply["text"], text
        assert reply["confirmed"] is False


def test_phrased_reply_cannot_add_a_company_to_the_flags():
    from invalid_agent.ui.explore import answer_message

    class Stub:
        def __init__(self, tool, phrased):
            self.tool, self.phrased = tool, phrased

        def select_tools(self, text, specs):
            return [{"name": self.tool, "arguments": {}}]

        def phrase(self, text, results):
            return self.phrased

    for tool, view, phrased in (
        ("threshold_flags", _view(1), "Roche, Abbott Labs, Siemens and Beckman are over 1%."),
        ("threshold_flags", _view(1), "Only Ortho is over 1%."),
        ("capa_outlook", _view(4), "Siemens stays over 1% after the fix."),
    ):
        assert answer_message("q", view, Stub(tool, phrased)) != phrased, phrased


def test_db_shaped_rows_without_invalid_code_still_count_roche():
    records = []
    for row in _records():
        bare = dict(row)
        bare.pop("invalid_code", None)
        bare.pop("is_invalid_type", None)
        records.append(bare)
    scenario = load_scenario(ROOT / "cases" / "openfda_jje.yaml")
    frame = frame_from_reports(records, scenario)
    by_name = {row["name"]: row for row in company_table(frame)}
    assert by_name["Roche"]["invalid"] == 81 and by_name["Roche"]["total"] == 2249


def test_a_missing_problem_table_uses_the_cached_extract(monkeypatch, caplog):
    import logging

    from invalid_agent.data import frame as frame_mod

    def missing(_code, _start, _end):
        raise RuntimeError('relation "maude_problem" does not exist')

    monkeypatch.setattr(frame_mod, "_query_case_rows", missing)
    monkeypatch.setattr("invalid_agent.data.cache.read_rows", lambda *_args, **_kwargs: [])
    scenario = load_scenario(ROOT / "cases" / "openfda_jje.yaml")
    with caplog.at_level(logging.WARNING):
        built = frame_mod.load_openfda_frame(scenario)
    assert "cached JJE extract" in caplog.text
    assert "no product_problems" in caplog.text
    assert len(built) == 4221


def test_week_three_chips_each_answer_their_own_row():
    from invalid_agent.ui.audit import prompts_for
    from invalid_agent.ui.weeks import chip_reply

    view = _view(3)
    facts = view["explore"]
    prompts = prompts_for("responses", facts)
    replies = [chip_reply(prompt, facts, "responses") for prompt in prompts]
    assert len(replies) == 3
    assert len(set(replies)) == 3
    issue = facts["issues"][0]
    cause, co_reported, companies = replies
    assert issue["company"] in cause
    assert issue["branch"] in cause
    assert issue["code"] in cause
    assert "is Machine" not in cause or "most likely" in cause
    if issue["co_reported"]:
        assert any(str(label) in co_reported for label in issue["co_reported"])
    else:
        assert "no other label" in co_reported
    for name in ("Roche", "Abbott Labs", "Siemens"):
        assert name in companies
    assert "4221" not in cause
    for reply in replies:
        assert reply
        assert "doesn't match" not in reply.casefold()


def test_week_three_note_names_the_cause_once():
    view = _view(3)
    for issue in view["explore"]["issues"]:
        text = str(issue["testimonial"])
        assert str(issue["count"]) in text
        assert text.count(str(issue["code"])) == 1
        assert "are coded" in text
        assert "reports (" not in text


def test_roche_closeout_chip_uses_roches_projected_rate():
    from invalid_agent.ui.audit import closeout_card
    from invalid_agent.ui.weeks import chip_reply

    view = _view(4)
    facts = view["explore"]
    roche = next(row for row in facts["closeouts"] if row["company"] == "Roche")
    reply = chip_reply("does Roche's plan get under 1%", facts, "closeout")
    projected = f"{float(roche['projected']) * 100:.2f}%"
    assert projected in reply
    assert "Roche" in reply
    assert "Abbott" not in reply
    assert "Siemens" not in reply
    if roche["under"]:
        assert "gets under 1%" in reply
    else:
        assert "stays over 1%" in reply
    card = closeout_card(roche)
    assert projected in card
    assert "Roche" in card
    assert ("gets under 1%" if roche["under"] else "stays over 1%") in card


def test_closeout_chip_stays_hidden_until_show_me():
    hidden = _view(4)
    hidden["revealed"] = False
    reply = respond(
        "what is the projected invalid share after the fix",
        hidden,
        "closeout",
        ticket_key="Your ticket 1",
        flag_key="Flag 1",
    )
    assert reply["confirmed"] is False
    assert "until Show me" in reply["text"]
    assert "0.58%" not in reply["text"]
    shown = _view(4)
    shown["revealed"] = True
    opened = respond(
        "what is the projected invalid share after the fix",
        shown,
        "closeout",
        ticket_key="Your ticket 1",
        flag_key="Flag 1",
    )
    assert "0.58%" in opened["text"]
    assert opened["confirmed"] is False


def test_projected_share_chip_names_each_closeout_rate():
    from invalid_agent.ui.weeks import chip_reply

    view = _view(4)
    facts = view["explore"]
    reply = chip_reply("what is the projected invalid share after the fix", facts, "closeout")
    rows = list(facts["closeouts"])
    assert rows
    for row in rows:
        percent = f"{float(row['projected']) * 100:.2f}%"
        assert row["company"] in reply
        assert percent in reply
    assert "However" not in reply


def test_week_one_chips_skip_the_rubric_and_label_a_small_company():
    from invalid_agent.ui.week1 import judge_week1

    view = _view(1)
    facts = view["explore"]
    ortho = next(row for row in facts["companies"] if row["name"] == "Ortho")
    percent = f"{float(ortho['share']) * 100:.2f}%"

    class Dump:
        model = "openai/gpt-oss-20b"

        def complete(self, **_kwargs):
            return (
                "This file has 4221 reports. Ortho is over 1% "
                f"({percent}). However, the goal requires naming only the flagged companies.\n"
                '{"meets_goal": false, "reason": "question", "companies": []}'
            )

    counted = judge_week1("how many complaints are in the dataset", view, Dump())
    assert "4221" in counted.text
    assert "However, the goal requires" not in counted.text
    assert "too few reports to judge" in counted.text
    over, _, few = counted.text.partition("Ortho")
    assert percent in counted.text
    listed = judge_week1("which companies are over 1%", view, None)
    head, _, tail = listed.text.partition("Too few")
    assert "Ortho" not in head
    assert "Ortho" in tail
    assert percent in tail
