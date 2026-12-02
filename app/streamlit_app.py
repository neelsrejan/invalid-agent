"""Invalid Bot dashboard.

The guided walk is four JJE pages: companies over 1%, cause sets, simulated
responses, and the close-out. Next stays off until that page's goal is logged.
"""

from __future__ import annotations

import logging
import os
import re
import sys
import tempfile
import time
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
_SRC_TEXT = str(_SRC.resolve())
sys.path[:] = [entry for entry in sys.path if entry != _SRC_TEXT]
sys.path.insert(0, _SRC_TEXT)

from invalid_agent.fresh import checkout, ensure_checkout, note_imports

with checkout(_SRC):
    ensure_checkout(_SRC)

    import pandas as pd
    import streamlit as st

    from invalid_agent.artifacts.charts import (
        before_after_figure,
        company_share_figure,
        fishbone_figure,
        p_chart_figure,
        pareto_figure,
    )
    from invalid_agent.config import find_repo_root, load_settings
    from invalid_agent.llm import ToolCaller
    from invalid_agent.data.frame import load_frame
    from invalid_agent.sim.generate import load_scenario
    from invalid_agent.ui.guide import GUIDE_STEPS, progress_label
    from invalid_agent.ui.plain import (
        PRACTICE_BANNER,
        PUBLIC_BANNER,
        CODE_PLAIN,
        gloss_once,
        gloss_seen_for_banner,
        gloss_tail,
        code_phrase,
        plain_case_label,
        unexplained_jargon,
    )
    from invalid_agent.ui.story import build_week_view
    from invalid_agent.ui.talkback import (
        AUDIT_WEEKS,
        LOOKUP_PARTS,
        accepted_signatures,
        example_prompts,
        part_fact,
        respond,
        reword_reply,
    )
    import invalid_agent.ui.audit
    import invalid_agent.ui.explore
    import invalid_agent.ui.week1
    import invalid_agent.ui.weeks

    note_imports()

_LOG = logging.getLogger("invalid_agent.ui")

ROOT = find_repo_root()

# Widget keys Streamlit drops when the widget is not on the current screen.
# Re-assigning them before any widget is created keeps the value.
_KEPT_KEYS = (
    "scenario_id",
    "story_week",
    "beat",
    "unlocked_week",
    "finished",
    "locked_case",
    "stratum",
    "stratum_for_week",
    "audience",
    "rules_only",
    "open_items",
    "insight_serial",
    "flag_serial",
    "last_reply",
    "deck_bytes",
    "deck_error",
)


def _apply_streamlit_secrets() -> None:
    """Copy Streamlit secrets into the environment. Existing env vars win."""
    try:
        secrets = st.secrets
    except Exception:
        return
    names = (
        "OPENFDA_API_KEY",
        "DATABASE_URL",
        "DATABASE_URL_READONLY",
        "DEMO_READONLY_PASSWORD",
        "GROQ_API_KEY",
        "GROQ_MODEL",
        "WEEK1_GROQ_MODEL",
        "LLM_BACKEND",
        "LLM_MODEL",
        "DATA_BACKEND",
        "JIRA_BASE_URL",
        "JIRA_SITE",
        "JIRA_URL",
        "JIRA_EMAIL",
        "JIRA_API_TOKEN",
        "JIRA_TOKEN",
        "JIRA_PROJECT_KEY",
        "JIRA_OWNER_PASSCODE",
        "OLLAMA_HOST",
        "MANUFACTURER_DISPLAY",
    )
    for name in names:
        try:
            value = secrets[name]
        except Exception:
            continue
        if value and not os.environ.get(name):
            os.environ[name] = str(value)


def _scenarios(public: bool) -> list[Path]:
    synthetic = sorted((ROOT / "scenarios").glob("*.yaml"))
    hosted = [ROOT / "cases" / "openfda_jje.yaml"]
    hosted = [path for path in hosted if path.is_file()]
    if public:
        return hosted
    return synthetic + hosted


def _init_state(ids: list[str]) -> None:
    if "talk_nonce" not in st.session_state:
        st.session_state.talk_nonce = 0
    for key in _KEPT_KEYS:
        if key in st.session_state:
            st.session_state[key] = st.session_state[key]
    if st.session_state.get("scenario_id") not in ids:
        case = _query_value("case")
        st.session_state.scenario_id = case if case in ids else ids[0]
    if "story_week" not in st.session_state:
        st.session_state.story_week = 1
    if "beat" not in st.session_state:
        st.session_state.beat = 0
    if "unlocked_week" not in st.session_state:
        st.session_state.unlocked_week = 1
    if "finished" not in st.session_state:
        st.session_state.finished = False
    if not isinstance(st.session_state.get("open_items"), list):
        st.session_state.open_items = []
    if "insight_serial" not in st.session_state:
        st.session_state.insight_serial = 0
    if "flag_serial" not in st.session_state:
        st.session_state.flag_serial = 0
    if "audience" not in st.session_state:
        st.session_state.audience = "customer"
    if not isinstance(st.session_state.get("done_parts"), list):
        st.session_state.done_parts = []
    if not isinstance(st.session_state.get("shown_parts"), list):
        st.session_state.shown_parts = []
    if not isinstance(st.session_state.get("jira_keys"), dict):
        st.session_state.jira_keys = {}
    if not isinstance(st.session_state.get("jira_activity"), list):
        st.session_state.jira_activity = []
    if "jira_creates" not in st.session_state:
        st.session_state.jira_creates = 0
    if "jira_write_unlocked" not in st.session_state:
        st.session_state.jira_write_unlocked = False
    if "jira_writes" not in st.session_state:
        st.session_state.jira_writes = 0
    if not isinstance(st.session_state.get("jira_still_open"), list):
        st.session_state.jira_still_open = []
    if not isinstance(st.session_state.get("jira_key_status"), dict):
        st.session_state.jira_key_status = {}
    if not st.session_state.get("jira_session_id"):
        import secrets

        st.session_state.jira_session_id = secrets.token_hex(4)
    st.session_state.unlocked_week = min(4, max(1, int(st.session_state.unlocked_week)))
    st.session_state.story_week = min(
        st.session_state.unlocked_week,
        max(1, int(st.session_state.story_week)),
    )
    st.session_state.beat = min(len(GUIDE_STEPS) - 1, max(0, int(st.session_state.beat)))
    current = st.session_state.scenario_id
    previous = st.session_state.get("locked_case")
    if previous and previous != current:
        st.session_state.story_week = 1
        st.session_state.beat = 0
        st.session_state.unlocked_week = 1
        st.session_state.finished = False
        st.session_state.done_parts = []
        st.session_state.shown_parts = []
        st.session_state.open_items = []
        st.session_state.ask_cache = {}
        st.session_state.insight_serial = 0
        st.session_state.flag_serial = 0
        st.session_state.last_reply = None
        st.session_state.stratum_for_week = None
        st.session_state.deck_bytes = None
        st.session_state.deck_error = False
        st.session_state.jira_keys = {}
        st.session_state.jira_plan_keys = {}
        st.session_state.jira_plan_weeks = {}
        st.session_state.jira_plan_status = {}
        st.session_state.jira_still_open = []
        st.session_state.jira_key_status = {}
        st.session_state.jira_status_error = False
        st.session_state.jira_status_at = 0
        st.session_state._scroll_week = None
    st.session_state.locked_case = current


def _page_chrome(banner: str) -> None:
    st.set_page_config(page_title="Invalid Triage Bot", layout="wide")
    with checkout(_SRC):
        from invalid_agent.ui.chrome import BANNER_BG, BANNER_FG, accent_css

    st.markdown(accent_css(), unsafe_allow_html=True)
    st.markdown(
        """
        <style>
          header[data-testid="stHeader"] { position: static !important; }
          [data-testid="stToolbar"] { position: static !important; }
          .block-container { padding-top: 1.2rem !important; padding-bottom: 6rem !important; }
          div[data-testid="stHtml"],
          div[data-testid="stHtml"] iframe,
          div[data-testid="stHtml"] div {
            height: auto !important;
            max-height: none !important;
            overflow: visible !important;
            white-space: normal !important;
          }
          div[data-testid="stMetric"] { position: static !important; top: auto !important; }
          div[data-testid="stHorizontalBlock"] { position: static !important; }
        </style>
        """,
        unsafe_allow_html=True,
    )
    safe = (
        banner.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    st.html(
        f'<div style="background:{BANNER_BG};color:{BANNER_FG};padding:16px 18px;'
        "border-radius:6px;margin-top:8px;max-width:100%;box-sizing:border-box;"
        'height:auto;overflow:visible;">'
        '<p style="margin:0;color:#FFFFFF;font-size:16px;line-height:1.45;'
        "font-family:sans-serif;font-weight:500;white-space:normal;"
        'overflow-wrap:anywhere;word-break:break-word;">'
        f"{safe}</p></div>"
    )
    st.title("Invalid Triage Bot")
    st.caption(
        "It shows the invalid types and the complaints for a device, "
        "then tracks progress toward the failure mode and a way to reduce future complaints."
    )


_VIEW_SCHEMA = 6


@st.cache_data(show_spinner=False)
def _week_view(scenario_path: str, story_week: int, view_schema: int) -> dict:
    del view_schema
    scenario = load_scenario(scenario_path)
    frame = load_frame(scenario)
    return build_week_view(scenario, frame, story_week)


def _talk_llm(rules_only: bool):
    if rules_only:
        return None
    try:
        with checkout(_SRC):
            from invalid_agent.llm import get_llm
        llm = get_llm()
    except Exception:
        return None
    if getattr(llm, "name", "deterministic") == "deterministic":
        return None
    return llm


def _tool_client(rules_only: bool) -> ToolCaller | None:
    llm = _talk_llm(rules_only)
    if not isinstance(llm, ToolCaller):
        return None
    return llm


def _talk_client(beat_id: str, rules_only: bool) -> ToolCaller | None:
    if beat_id not in AUDIT_WEEKS:
        return _tool_client(rules_only)
    if rules_only:
        return None
    with checkout(_SRC):
        from invalid_agent.llm import GroqLLM
    settings = load_settings()
    if not settings.groq_api_key:
        return None
    return GroqLLM(settings.groq_api_key, settings.week1_groq_model)


def _apply_talk(message: str, view: dict, beat_id: str, week: int, rules_only: bool) -> None:
    ticket_key = f"Your ticket {int(st.session_state.insight_serial) + 1}"
    flag_key = f"Flag {int(st.session_state.flag_serial) + 1}"
    asked = dict(view)
    asked["revealed"] = _part_shown(week, beat_id)
    reply = respond(
        message,
        asked,
        beat_id,
        ticket_key=ticket_key,
        flag_key=flag_key,
        tool_client=_talk_client(beat_id, rules_only),
    )
    signature = str(reply.get("signature") or "")
    existing = next(
        (
            item
            for item in st.session_state.open_items
            if (
                signature
                and item.get("signature") == signature
                and item.get("kind") == reply["log_kind"]
                and int(item.get("week") or 0) == int(week)
            )
        ),
        None,
    )
    text = str(reply.get("text") or "")
    if existing and reply["log_kind"] in {"ticket", "flag"}:
        text = text.replace(str(reply.get("log_key") or ""), str(existing["key"]))
    elif reply["log_kind"] == "ticket" and reply.get("bullet"):
        st.session_state.insight_serial = int(st.session_state.insight_serial) + 1
        st.session_state.open_items.append(
            {
                "week": week,
                "key": reply["log_key"],
                "text": reply["bullet"],
                "kind": "ticket",
                "signature": signature,
            }
        )
    elif reply["log_kind"] == "flag":
        st.session_state.flag_serial = int(st.session_state.flag_serial) + 1
        st.session_state.open_items.append(
            {
                "week": week,
                "key": reply["log_key"],
                "text": signature,
                "kind": "flag",
                "signature": signature,
            }
        )
    elif reply.get("log_kind") == "insight" and reply.get("confirmed") and existing is None:
        st.session_state.open_items.append(
            {
                "week": week,
                "key": "Insight",
                "text": text,
                "kind": "insight",
                "signature": signature,
            }
        )
    if reply.get("confirmed") and signature in accepted_signatures(view, beat_id):
        _mark_done(week, beat_id)
        if beat_id in AUDIT_WEEKS:
            _mark_shown(week, beat_id)
    if beat_id in LOOKUP_PARTS or beat_id in AUDIT_WEEKS:
        shown = text
    else:
        shown = reword_reply(text, _talk_llm(rules_only))
    if unexplained_jargon(shown):
        shown = text
    st.session_state.last_reply = {
        "week": week,
        "beat": beat_id,
        "user_text": reply.get("user_text") or "",
        "text": shown,
    }
    st.session_state.talk_nonce = int(st.session_state.get("talk_nonce") or 0) + 1


def _mark_done(week: int, beat_id: str) -> None:
    key = f"{int(week)}:{beat_id}"
    done = st.session_state.done_parts
    if key not in done:
        done.append(key)


def _part_done(week: int, beat_id: str) -> bool:
    return f"{int(week)}:{beat_id}" in st.session_state.done_parts


def _mark_shown(week: int, beat_id: str) -> None:
    """Remember that this part is open. Show me sets this, and so does a matching typed answer."""
    key = f"{int(week)}:{beat_id}"
    shown = st.session_state.shown_parts
    if key not in shown:
        shown.append(key)


def _part_shown(week: int, beat_id: str) -> bool:
    return f"{int(week)}:{beat_id}" in (st.session_state.get("shown_parts") or [])


def _fresh_gloss() -> None:
    public = load_settings().data_backend == "openfda"
    st.session_state._gloss_seen = gloss_seen_for_banner(public)


def _hide_codes(text: str) -> str:
    """Visitor text uses the plain problem name and does not show the code."""
    cleaned = str(text or "")
    for code in sorted(CODE_PLAIN, key=len, reverse=True):
        phrase = code_phrase(code)
        tail = gloss_tail(code)
        cleaned = cleaned.replace(CODE_PLAIN[code], phrase)
        if tail:
            cleaned = cleaned.replace(f"{code} ({tail})", phrase)
        cleaned = re.sub(rf"\b{re.escape(code)}\b", phrase, cleaned)
    return cleaned


def _say(text: str) -> str:
    seen = st.session_state.get("_gloss_seen")
    if not isinstance(seen, set):
        seen = set()
        st.session_state._gloss_seen = seen
    return _hide_codes(gloss_once(str(text or ""), seen))


def _ticket_slug(company: str, code: str = "") -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(company or "").casefold()).strip("-") or "company"
    if code:
        extra = re.sub(r"[^a-z0-9]+", "-", str(code).casefold()).strip("-")
        return f"{slug}-{extra}"
    return slug


def _ticket_id(week: int, company: str, code: str = "") -> str:
    return f"W{int(week)}-{_ticket_slug(company, code)}"


_COMPLAINT_PLAIN = "Data alert: field validity issue above 1%"


def _review_title(week: int, company: str, plain: str) -> str:
    return f"W{int(week)} (Independent review to {company}): {plain}"


def _cause_plain(code: str) -> str:
    tail = gloss_tail(code) or code_phrase(code)
    return f"Data alert: {tail}"


def _widget_key(*parts: object) -> str:
    raw = "-".join(str(part) for part in parts if str(part) != "")
    return re.sub(r"[^A-Za-z0-9_-]+", "-", raw).strip("-") or "chart"


def _query_value(name: str) -> str:
    raw = st.query_params.get(name, "")
    if isinstance(raw, list):
        raw = raw[0] if raw else ""
    return str(raw or "").strip()


def _ticket_label(item: dict, label: str | None = None) -> str:
    if label is not None:
        return label
    text = str(item.get("text") or item.get("title") or "").strip()
    return text or str(item.get("id") or "")


def _open_ticket(ticket_id: str) -> None:
    """Set the ticket in the URL without starting a new Streamlit session."""
    st.query_params["ticket"] = ticket_id
    case = str(st.session_state.get("scenario_id") or "").strip()
    if case:
        st.query_params["case"] = case


def _show_ticket_link(item: dict, label: str | None = None, *, key: str) -> None:
    ticket_id = str(item.get("id") or "")
    if not ticket_id:
        return
    if st.button(_ticket_label(item, label), key=key):
        _open_ticket(ticket_id)
        st.rerun()


def _item_line(item: dict) -> str:
    text = str(item.get("text") or "").strip()
    if item.get("kind") == "insight":
        return f"- **Insight:** {text}"
    if item.get("kind") == "ticket":
        return f"- {_ticket_label(item)}"
    key = str(item.get("key") or "")
    prefix = f"{key}:"
    if text.startswith(prefix):
        text = text[len(prefix) :].strip()
    return f"- **{key}** (Flag): {text}"


def _selected_ticket() -> str:
    return _query_value("ticket")


def _find_ticket(week: int, company: str, code: str = "") -> dict | None:
    ticket_id = _ticket_id(week, company, code)
    for item in st.session_state.open_items:
        if str(item.get("id") or "") == ticket_id:
            return item
    return None


def _ensure_tickets(rows: list[dict]) -> None:
    items = st.session_state.open_items
    have = {str(item.get("id") or "") for item in items}
    for row in rows:
        ticket_id = str(row.get("id") or "")
        if not ticket_id or ticket_id in have:
            continue
        items.append(row)
        have.add(ticket_id)


def _complaint_ticket_rows(view: dict) -> list[dict]:
    facts = view.get("explore") or {}
    held = facts.get("_held") or {}
    requests = list(held.get("requests") or facts.get("requests") or [])
    flagged = {str(row.get("name") or ""): row for row in (facts.get("flagged") or [])}
    rows = []
    for request in requests:
        company = str(request.get("company") or "")
        stats = flagged.get(company) or {}
        share = float(stats.get("share") or 0.0)
        invalid = int(stats.get("invalid") or 0)
        total = int(stats.get("total") or 0)
        ticket_id = _ticket_id(1, company)
        title = _COMPLAINT_PLAIN
        row = {
            "id": ticket_id,
            "week": 1,
            "key": ticket_id,
            "company": company,
            "title": title,
            "text": _review_title(1, company, title),
            "kind": "ticket",
            "status": "Open",
            "signature": ticket_id,
            "message": str(request.get("message") or ""),
        }
        if total > 0:
            row["evidence"] = f"{share * 100:.2f}% ({invalid} of {total})"
        rows.append(row)
    return rows


def _issue_ticket_rows(view: dict) -> list[dict]:
    facts = view.get("explore") or {}
    held = facts.get("_held") or {}
    issues = list(held.get("issues") or facts.get("issues") or [])
    rows = []
    for issue in issues:
        company = str(issue.get("company") or "")
        code = str(issue.get("code") or "")
        ticket_id = _ticket_id(2, company, code)
        title = _cause_plain(code)
        count = int(issue.get("count") or 0)
        rows.append(
            {
                "id": ticket_id,
                "week": 2,
                "key": ticket_id,
                "company": company,
                "code": code,
                "branch": str(issue.get("branch") or ""),
                "title": title,
                "text": _review_title(2, company, title),
                "kind": "ticket",
                "status": "Open",
                "signature": ticket_id,
                "message": str(issue.get("testimonial") or ""),
                "evidence": f"{count} reports coded {code}",
            }
        )
    return rows


def _case_view(rows: list[tuple[Path, dict, str]]) -> dict | None:
    scenario_id = str(st.session_state.get("scenario_id") or "")
    for path, scenario, _label in rows:
        if str(scenario.get("id")) != scenario_id:
            continue
        try:
            return _week_view(str(path), 1, _VIEW_SCHEMA)
        except Exception as exc:
            _LOG.error("ticket view failed: %s", type(exc).__name__)
            return None
    return None


def _ticket_record(ticket_id: str, rows: list[tuple[Path, dict, str]]) -> dict | None:
    for item in st.session_state.open_items:
        if str(item.get("id") or "") == ticket_id:
            return item
    view = _case_view(rows)
    if view is None:
        return None
    for row in _complaint_ticket_rows(view) + _issue_ticket_rows(view):
        if row["id"] == ticket_id:
            return row
    return None


def _render_ticket(ticket_id: str, rows: list[tuple[Path, dict, str]]) -> None:
    st.session_state._jira_banner_shown = False
    # The week banner belongs to the week page. Opening a ticket clears it
    # so Back does not show it again.
    _clear_list_notice()
    if st.button("Back to the weeks", key="ticket-back"):
        st.query_params.pop("ticket", None)
        st.rerun()
    item = _ticket_record(ticket_id, rows)
    st.subheader(str(item.get("text") or ticket_id) if item else ticket_id)
    if item is None:
        st.markdown("That ticket is not open in this session.")
        return
    st.markdown(f"**Id.** {ticket_id}")
    st.markdown(f"**Company.** {item.get('company') or ''}")
    _jira_ticket_button(item)
    _show_ticket_banner(ticket_id)
    st.markdown(f"**Title.** {item.get('title') or ''}")
    st.markdown(f"**Status.** {_status_word(str(item.get('status') or 'To Do'))}")
    st.markdown(f"**Opened.** Week {int(item.get('week') or 0)}")
    evidence = str(item.get("evidence") or "").strip()
    if evidence:
        st.markdown(f"**Evidence.** {evidence}")
    message = str(item.get("message") or "").strip()
    if message:
        st.markdown(message)
    _render_jira_activity()


def _jira_ready() -> bool:
    return bool(load_settings().jira_enabled)


def _jira_write_allowed() -> bool:
    """Writes are on whenever the Jira secrets are set. The passcode marks the owner."""
    return bool(load_settings().jira_enabled)


def _jira_is_owner() -> bool:
    """The page has no owner mark. Every browser session is a visitor."""
    return False


def _jira_configured() -> bool:
    return _jira_write_allowed()


def _ledger_for(day: str):
    with checkout(_SRC):
        from invalid_agent.integrations.jira import DAILY_WRITE_LIMIT, DailyWriteLedger

    return DailyWriteLedger(find_repo_root() / "out" / "jira_write_ledger.json", day, DAILY_WRITE_LIMIT)


def _jira_board():
    with checkout(_SRC):
        from invalid_agent.integrations.jira import TicketBoard, utc_day

    settings = load_settings()
    if not settings.jira_enabled:
        return None
    return TicketBoard(
        settings,
        owner=False,
        visitor=True,
        session_id=str(st.session_state.get("jira_session_id") or ""),
        session_writes=int(st.session_state.get("jira_writes") or 0),
        ledger=_ledger_for(utc_day()),
    )


def _jira_board_href() -> str:
    """The INV Kanban board, not an issue page."""
    settings = load_settings()
    site = str(settings.jira_base_url or "").strip().rstrip("/")
    project = str(getattr(settings, "jira_project_key", "") or "INV").strip() or "INV"
    if not site:
        return ""
    return f"{site}/jira/software/c/projects/{project}/boards"


def _jira_key_link(key: str, url: str = "") -> str:
    text = str(key or "").strip()
    href = _jira_board_href() or str(url or "").strip()
    if text and href:
        return f"[{text}]({href})"
    return text or href


def _save_writes(board) -> None:
    if board is not None:
        st.session_state.jira_writes = int(getattr(board, "session_writes", 0) or 0)


def _jira_cache_id(ticket_id: str) -> str:
    return f"{st.session_state.get('scenario_id') or ''}:{ticket_id}"


def _ticket_description(item: dict) -> str:
    lines = [
        f"Case: {st.session_state.get('scenario_id') or ''}",
        f"Ticket: {item.get('id') or ''}",
        f"Company: {item.get('company') or ''}",
        f"Opened in week {int(item.get('week') or 0)}",
    ]
    if item.get("code"):
        lines.append(f"Code: {item.get('code')}")
    if item.get("branch"):
        lines.append(f"Fishbone branch: {item.get('branch')}")
    evidence = str(item.get("evidence") or "").strip()
    if evidence:
        lines.append(f"Evidence: {evidence}")
    message = str(item.get("message") or "").strip()
    if message:
        lines.append(message)
    return "\n".join(lines)


JIRA_SPINNER = "Sending to Jira..."
JIRA_OFF = (
    "Jira isn't connected in this session. Nothing was sent. These tickets stay in the app."
)
JIRA_NOT_UPDATED = "Jira was not updated. The ticket stays in the app."
NOTHING_SENT = "Nothing was sent to Jira."


def _notice_failed(text: str) -> bool:
    notice = str(text or "")
    return (
        "Nothing was sent" in notice
        or "could not be closed" in notice
        or "Jira isn't" in notice
        or "Jira was not updated" in notice
        or notice.startswith("Closed 0")
    )


def _open_tickets() -> list[dict]:
    """Tickets still in the app. Flags are not tickets. A Jira Done key is left out."""
    known = dict(st.session_state.get("jira_key_status") or {})
    saved = dict(st.session_state.get("jira_keys") or {})
    tickets = []
    for item in st.session_state.get("open_items") or []:
        if item.get("kind") != "ticket" or not str(item.get("text") or "").strip():
            continue
        if str(item.get("status") or "").casefold() == "done":
            continue
        cached = str(saved.get(_jira_cache_id(str(item.get("id") or ""))) or "")
        if cached and known.get(cached) == "Done":
            continue
        tickets.append(item)
    return tickets


def _open_ticket_count() -> int:
    return len(_open_tickets())


def _never_filed_resolve_notice() -> str:
    """Resolve cannot create. A daily cap with no filed tickets is a close of zero."""
    count = _open_ticket_count()
    if count == 0:
        return (
            f"{NOTHING_SENT} These tickets were never filed in Jira today "
            "because the daily limit was reached, so there is nothing to close."
        )
    noun = "ticket" if count == 1 else "tickets"
    verb = "is" if count == 1 else "are"
    return (
        f"Closed 0 of your {count} {noun}. {count} {verb} still open. "
        "These tickets were never filed in Jira today because the daily limit was reached, "
        "so there is nothing to close."
    )


def _nothing_sent_notice(source: str) -> str:
    """Only the not-configured and missing-board branches use this."""
    if source != "resolve":
        return JIRA_OFF
    count = _open_ticket_count()
    noun = "ticket" if count == 1 else "tickets"
    verb = "is" if count == 1 else "are"
    return f"Closed 0 of your {count} {noun}. {count} {verb} still open. {JIRA_OFF}"


def _step_phrase(task_id: str) -> str:
    text = str(task_id or "")
    if text.startswith("T") and text[1:].isdigit():
        return f"step {int(text[1:])}"
    return text
JIRA_PAUSED = (
    "Jira is paused for today (too many test tickets). "
    "Everything is still saved in the app and Jira will take new tickets again tomorrow."
)


def _progress_label(done: int, total: int, action: str = "") -> str:
    del done, total
    return action or JIRA_SPINNER


class _JiraPace:
    """Update the status line as each item starts."""

    def __init__(self, total: int, action: str = "") -> None:
        self.total = max(int(total), 1)
        self.done = 0
        self.action = _progress_label(0, self.total, action)
        self.box = st.status(self.action, expanded=True)
        self.line = st.empty()

    def tick(self, index: int = 0, total: int = 0) -> None:
        del index, total
        if self.done < self.total:
            self.done += 1
        self.box.update(label=self.action)
        self.line.markdown(f"{self.action} {self.done} of {self.total}.")

    def close(self, summary: str = "") -> None:
        failed = _notice_failed(summary)
        self.line.empty()
        if failed:
            self.box.update(label=summary or JIRA_OFF, state="error")
            return
        self.done = self.total
        self.line.markdown(f"{self.action} {self.done} of {self.total}.")
        self.box.update(label=summary or self.action, state="complete")

    def fail(self, summary: str = "") -> None:
        self.line.empty()
        self.box.update(label=summary or JIRA_NOT_UPDATED, state="error")


def _remember_notice(text: str, source: str, links: list | None = None, *, scope: str = "list") -> None:
    st.session_state.jira_notice = str(text or "")
    st.session_state.jira_notice_week = int(st.session_state.get("story_week") or 0)
    st.session_state.jira_notice_source = source
    st.session_state.jira_notice_scope = scope or "list"
    if links is None:
        if not text:
            st.session_state.jira_notice_links = []
    else:
        st.session_state.jira_notice_links = list(links)


def _remember_ticket_notice(ticket_id: str, text: str, links: list | None = None) -> None:
    st.session_state.jira_ticket_notice = {
        "id": str(ticket_id or ""),
        "text": str(text or ""),
        "links": list(links or []),
        "week": int(st.session_state.get("story_week") or 0),
    }


def _clear_list_notice() -> None:
    st.session_state.jira_notice = ""
    st.session_state.jira_notice_week = 0
    st.session_state.jira_notice_source = ""
    st.session_state.jira_notice_links = []
    st.session_state.jira_notice_scope = "list"


def _clear_jira_notice() -> None:
    _clear_list_notice()
    st.session_state.jira_ticket_notice = {}


def _drop_stale_notice(week: int) -> None:
    stored = int(st.session_state.get("jira_notice_week") or 0)
    if stored and stored != int(week):
        _clear_jira_notice()


def _take_key(bucket: list[tuple[str, str]], key: str, url: str) -> None:
    if key and all(existing != key for existing, _url in bucket):
        bucket.append((key, url))


_SESSION_CAP = (
    "Nothing else was sent. This practice session has reached its Jira updates, "
    "and the open tickets stay in the app."
)
_SESSION_CAP_ONLY = (
    "Nothing was sent to Jira. This practice session has reached its Jira updates, "
    "and these tickets stay in the app."
)


def _notice_from_results(
    results: list[dict],
    extras: list[str] | None = None,
    *,
    purpose: str = "",
) -> tuple[str, list[tuple[str, str]]]:
    """Summarize a Jira run. Each count is the number of keys listed for it."""
    created: list[tuple[str, str]] = []
    updated: list[tuple[str, str]] = []
    already: list[tuple[str, str]] = []
    closed: list[tuple[str, str]] = []
    failed = 0
    failed_named = 0
    still = 0
    calm = ""
    for result in results:
        if result.get("supported") is False or (result.get("supported") is True and not result.get("key")):
            continue
        action = str(result.get("action") or "")
        key = str(result.get("key") or "")
        url = str(result.get("url") or "")
        if action == "still-open":
            still += 1
            scope = str(result.get("scope") or "")
            limit = int(result.get("limit") or 0)
            if scope == "daily-writes":
                calm = JIRA_PAUSED
            elif scope == "session-writes":
                calm = _SESSION_CAP
            continue
        if action == "rate-limited":
            failed += 1
            if key:
                failed_named += 1
            scope = str(result.get("scope") or "")
            limit = int(result.get("limit") or 0)
            if scope == "daily-writes":
                calm = JIRA_PAUSED
            elif scope == "session-writes":
                calm = _SESSION_CAP
            elif scope == "daily":
                calm = f"Jira daily create limit is {limit or 150}. No further issues were filed."
            elif scope == "session":
                calm = f"Jira create limit for this session is {limit or 25}. No further issues were filed."
            continue
        if not result.get("ok") or not key:
            if not result.get("ok"):
                failed += 1
                if key:
                    failed_named += 1
            continue
        done = action == "transitioned" and str(result.get("to") or "") == "Done"
        if "moved to Done" in action:
            done = True
        if done and not str(result.get("ticket_id") or "").startswith("plan-week-"):
            _take_key(closed, key, url)
        elif action == "created":
            _take_key(created, key, url)
        elif action in {"skipped", "reused", "already"}:
            _take_key(already, key, url)
        else:
            _take_key(updated, key, url)
    if purpose == "resolve":
        done_n = len(closed)
        yours = done_n + still + failed_named
        if yours == 0:
            links = closed + created + updated + already
            filed_before = bool(
                _session_created_keys()
                or st.session_state.get("jira_keys")
                or st.session_state.get("jira_plan_keys")
            )
            if not links and not filed_before and str(calm).startswith("Jira daily create limit"):
                return _never_filed_resolve_notice(), links
            if not links and _is_create_cap(calm) and not _session_created_keys():
                return f"{NOTHING_SENT} {calm}", links
            if not links and calm == _SESSION_CAP:
                return _SESSION_CAP_ONLY, links
            if not links and calm:
                return calm, links
            if not links:
                return JIRA_NOT_UPDATED, links
        else:
            noun = "ticket" if yours == 1 else "tickets"
            open_word = "is" if still == 1 else "are"
            summary = f"Closed {done_n} of your {yours} {noun}. {still} {open_word} still open."
            if failed and not (calm and not _is_create_cap(calm)):
                summary = f"{summary} {failed} could not be closed."
            if calm and not _is_create_cap(calm):
                summary = f"{summary} {calm}"
            if extras:
                extra = " ".join(item for item in extras if item)
                if extra:
                    summary = f"{summary} {extra}".strip()
            return summary, closed
    parts = []
    if closed:
        names = " ".join(key for key, _url in closed)
        noun = "ticket" if len(closed) == 1 else "tickets"
        if purpose == "plan":
            verb = "is" if len(closed) == 1 else "are"
            pronoun = "it" if len(closed) == 1 else "them"
            task_noun = "plan task" if len(closed) == 1 else "plan tasks"
            parts.append(
                f"{len(closed)} {task_noun} {verb} Done because the story had already finished {pronoun}. "
                "Complaint tickets stay open until Resolve."
            )
        else:
            verb = "is" if len(closed) == 1 else "are"
            parts.append(f"{len(closed)} {noun} {verb} Done: {names}.")
    rest = []
    if created:
        rest.append(f"Created {len(created)}")
    if updated:
        rest.append(f"Updated {len(updated)}")
    if already:
        rest.append(f"{len(already)} already in Jira")
    if still:
        rest.append(f"{still} still open")
    if failed and not calm:
        rest.append(f"{failed} not updated")
    if rest:
        parts.append(", ".join(rest) + ".")
    worked = bool(created or updated or closed or already)
    if calm and not parts:
        if _is_create_cap(calm) and not worked and not _session_created_keys():
            summary = f"{NOTHING_SENT} {calm}"
        else:
            summary = _SESSION_CAP_ONLY if calm == _SESSION_CAP else calm
    else:
        summary = " ".join(parts) or JIRA_NOT_UPDATED
        if calm:
            summary = f"{summary} {calm}"
    if extras:
        extra = " ".join(item for item in extras if item)
        if summary and extra and not summary.endswith((".", "!", "?")):
            summary = f"{summary}."
        if extra:
            summary = f"{summary} {extra}".strip()
    links = closed + created + updated + already
    return summary, links


def _delete_run_issues() -> str:
    """Delete only the issues this run created. A second call deletes nothing new."""
    keys = _session_created_keys()
    if not keys:
        return "No Jira issues were created in this run."
    board = _jira_board()
    if board is None:
        return "Jira is not connected, so nothing was deleted."
    epics = {
        str(row.get("key") or "")
        for row in (st.session_state.get("jira_activity") or [])
        if row.get("epic")
    }
    ordered = [key for key in keys if key not in epics] + [key for key in keys if key in epics]
    deleted = 0
    failed = 0
    removed_keys: list[str] = []
    try:
        for key in ordered:
            result = board.delete_issue(key)
            action = str(result.get("action") or "")
            error = str(result.get("error") or "")
            detail = str(result.get("detail") or "")
            lowered = f"{error} {detail}".casefold()
            if result.get("ok") and action == "deleted":
                deleted += 1
                removed_keys.append(key)
            elif result.get("ok") and action == "already":
                removed_keys.append(key)
            elif any(mark in lowered for mark in ("404", "not found", "keyerror", "missing ")):
                removed_keys.append(key)
            else:
                failed += 1
    finally:
        _save_writes(board)
    gone = set(removed_keys)
    if failed == 0:
        for item in st.session_state.open_items:
            if item.get("kind") in {"ticket", "flag"}:
                item["status"] = "done"
        st.session_state.jira_still_open = []
    else:
        saved = dict(st.session_state.get("jira_keys") or {})
        for item in st.session_state.open_items:
            if item.get("kind") not in {"ticket", "flag"}:
                continue
            key = str(saved.get(_jira_cache_id(str(item.get("id") or ""))) or "")
            if key and key in gone:
                item["status"] = "done"
        st.session_state.jira_still_open = [
            key for key in (st.session_state.get("jira_still_open") or []) if str(key) not in gone
        ]
    if deleted == 0 and failed == 0:
        return "Nothing new was removed."
    noun = "issue" if deleted == 1 else "issues"
    text = f"Removed {deleted} Jira {noun} from this run."
    if failed:
        text = f"{text} {failed} could not be deleted."
    return text


def _session_created_keys() -> list[str]:
    """Keys this session actually created, in the same order as the activity log."""
    seen: list[str] = []
    for row in st.session_state.get("jira_activity") or []:
        if str(row.get("action") or "") not in {"created", "filed"}:
            continue
        key = str(row.get("key") or "")
        if key and key not in seen:
            seen.append(key)
    return seen


def _resolve_against_session(summary: str, links: list[tuple[str, str]]) -> str:
    """Count every ticket this session created, not only the ones this click moved."""
    created = _session_created_keys()
    if not created:
        return summary
    known = dict(st.session_state.get("jira_key_status") or {})
    closed_now = {key for key, _url in links}
    done = [key for key in created if known.get(key) == "Done" or key in closed_now]
    yours = len(created)
    done_n = len(done)
    still = yours - done_n
    noun = "ticket" if yours == 1 else "tickets"
    open_word = "is" if still == 1 else "are"
    text = f"Closed {done_n} of your {yours} {noun}. {still} {open_word} still open."
    failed = re.search(r"\d+ could not be closed\.", summary)
    if failed:
        text = f"{text} {failed.group(0)}"
    for marker in ("Jira daily create limit", "Jira create limit for this session"):
        cap_at = summary.find(marker)
        if cap_at >= 0:
            text = f"{text} {summary[cap_at:]}"
            break
    if summary == _SESSION_CAP_ONLY or summary.startswith("Jira was not updated") or summary == JIRA_OFF:
        text = f"{text} {summary}"
    else:
        if _SESSION_CAP in summary:
            text = f"{text} {_SESSION_CAP}"
        if JIRA_PAUSED in summary:
            text = f"{text} {JIRA_PAUSED}"
    return text


def _is_create_cap(calm: str) -> bool:
    return calm.startswith("Jira daily create limit") or calm.startswith("Jira create limit for this session")


def _finish_jira(
    results: list[dict],
    source: str,
    extras: list[str] | None = None,
    *,
    ticket_id: str = "",
) -> None:
    summary, links = _notice_from_results(results, extras, purpose=source)
    if source == "resolve":
        known = st.session_state.setdefault("jira_key_status", {})
        done_now: list[tuple[str, str]] = []
        for result in results:
            action = str(result.get("action") or "")
            key = str(result.get("key") or "")
            moved = (action == "transitioned" and str(result.get("to") or "") == "Done") or "moved to Done" in action
            if moved and key and result.get("ok") and not str(result.get("ticket_id") or "").startswith("plan-week-"):
                known[key] = "Done"
                done_now.append((key, str(result.get("url") or "")))
        summary = _resolve_against_session(summary, done_now)
    if ticket_id:
        _remember_ticket_notice(ticket_id, summary, links)
        return
    _remember_notice(summary, source, links, scope="list")


def _arm_jira(job: str) -> None:
    if not st.session_state.get("jira_running"):
        st.session_state.jira_busy = job
        st.session_state.jira_running = job


def _jira_click(label: str, key: str, job: str) -> bool:
    """Arm this Jira job on the click, then run it with every Jira button disabled.

    Streamlit runs ``on_click`` before the next script, so this run draws the
    buttons disabled and then does the work. ``st.rerun`` after the job paints
    the notice. ``jira_running`` refuses a second start if a send is already
    in flight.
    """
    busy = str(st.session_state.get("jira_busy") or "")
    st.button(label, key=key, disabled=bool(busy), on_click=_arm_jira, args=(job,))
    running = str(st.session_state.get("jira_running") or "")
    return bool(busy) and busy == job and running == job


def _end_jira_job() -> None:
    st.session_state.jira_busy = ""
    st.session_state.jira_running = ""


def _sandbox_paused() -> bool:
    """True when creates and syncs have used the daily budget."""
    if _jira_is_owner():
        return False
    with checkout(_SRC):
        from invalid_agent.integrations.jira import utc_day

    return not _ledger_for(utc_day()).allow()


def _mark_carried_done(results: list[dict]) -> None:
    """Hide carried tickets whose Jira issue this resolve moved to Done."""
    closed: set[str] = set()
    for result in results:
        key = str(result.get("key") or "")
        action = str(result.get("action") or "")
        if not key or not result.get("ok"):
            continue
        if result.get("error") in {"visitor-scope", "protected"}:
            continue
        if result.get("to") == "Done" or "moved to Done" in action:
            closed.add(key)
            known = st.session_state.setdefault("jira_key_status", {})
            known[key] = "Done"
    still = [key for key in (st.session_state.get("jira_still_open") or []) if key not in closed]
    st.session_state.jira_still_open = still
    if not closed:
        return
    saved = st.session_state.get("jira_keys") or {}
    for item in st.session_state.open_items:
        item_id = str(item.get("id") or "")
        cached = str(saved.get(_jira_cache_id(item_id)) or "")
        if cached and cached in closed and item.get("kind") in {"ticket", "flag"}:
            item["status"] = "done"


def _refresh_carried_statuses(board) -> None:
    """Read Jira status for tickets still shown from earlier weeks."""
    saved = dict(st.session_state.get("jira_keys") or {})
    seen: set[str] = set()
    for item in st.session_state.open_items:
        if str(item.get("status") or "").casefold() == "done":
            continue
        if item.get("kind") not in {"ticket", "flag"}:
            continue
        key = str(saved.get(_jira_cache_id(str(item.get("id") or ""))) or "")
        if not key or key in seen:
            continue
        seen.add(key)
        read = board.issue_status(key)
        name = _status_word(str(read.get("status") or ""))
        if not read.get("ok") or not name:
            continue
        known = st.session_state.setdefault("jira_key_status", {})
        known[key] = name
        if name == "Done":
            item["status"] = "done"


def _show_jira_banner(source: str) -> None:
    if st.session_state.get("_jira_banner_shown"):
        return
    notice = str(st.session_state.get("jira_notice") or "").strip()
    week = int(st.session_state.get("story_week") or 0)
    stored = int(st.session_state.get("jira_notice_week") or 0)
    scope = str(st.session_state.get("jira_notice_scope") or "list")
    if scope not in {"", "list"}:
        return
    if not notice or st.session_state.get("jira_notice_source") != source:
        return
    if stored and stored != week:
        return
    if "did not match" in notice:
        st.info(notice)
        st.session_state._jira_banner_shown = True
        return
    if _notice_failed(notice):
        st.warning(notice)
    else:
        st.success(notice)
    st.session_state._jira_banner_shown = True
    links = list(st.session_state.get("jira_notice_links") or [])
    if not links:
        return
    lines = [_jira_key_link(key, url) for key, url in links]
    label = {"resolve": "Tickets closed", "plan": "Plan tasks"}.get(source, "Tickets in Jira")
    st.markdown(f"**{label}.** " + ", ".join(lines))


def _show_ticket_banner(ticket_id: str) -> None:
    notice = st.session_state.get("jira_ticket_notice") or {}
    if not isinstance(notice, dict) or str(notice.get("id") or "") != str(ticket_id):
        return
    text = str(notice.get("text") or "").strip()
    if not text:
        return
    week = int(st.session_state.get("story_week") or 0)
    stored = int(notice.get("week") or 0)
    if stored and stored != week:
        return
    if _notice_failed(text):
        st.warning(text)
    else:
        st.success(text)
    links = list(notice.get("links") or [])
    if not links:
        return
    lines = [_jira_key_link(key, url) for key, url in links]
    st.markdown(", ".join(lines))


def _blank_preview(rows: list) -> list:
    cleaned = []
    for row in rows:
        if not isinstance(row, dict):
            cleaned.append(row)
            continue
        out = {}
        for key, value in row.items():
            text = "" if value is None else str(value)
            if text in {"NaT", "nan", "NaN", "None", "<NA>"}:
                out[key] = "—"
            else:
                out[key] = value
        cleaned.append(out)
    return cleaned


def _record_jira(result: dict, phrase: str) -> str:
    st.session_state.jira_creates = int(st.session_state.get("jira_creates") or 0) + int(result.get("creates") or 0)
    key = str(result.get("key") or "")
    url = str(result.get("url") or "")
    ticket_id = str(result.get("ticket_id") or "")
    if key and ticket_id:
        st.session_state.jira_keys[_jira_cache_id(ticket_id)] = key
        if ticket_id.startswith("plan-") and ticket_id.count("-") == 1:
            task_id = ticket_id.removeprefix("plan-")
            plan_keys = st.session_state.setdefault("jira_plan_keys", {})
            plan_keys[task_id] = key
            if "sim_week" in result:
                weeks = st.session_state.setdefault("jira_plan_weeks", {})
                weeks[task_id] = int(result["sim_week"])
    if result.get("action") == "rate-limited":
        limit = int(result.get("limit") or 25)
        scope = str(result.get("scope") or "session")
        if scope == "daily":
            return f"Jira daily create limit is {limit}. No further issues were filed."
        if scope == "daily-writes":
            return JIRA_PAUSED
        if scope == "session-writes":
            return _SESSION_CAP_ONLY
        return f"Jira create limit for this session is {limit}. No further issues were filed."
    if not result.get("ok"):
        return "Jira was not updated. The ticket stays in the app."
    if result.get("action") in {"skipped", "reused", "already"}:
        if key:
            return f"Jira already up to date: {_jira_key_link(key, url)}"
        return "Jira already up to date."
    if key:
        action = str(result.get("action") or "")
        if action.startswith("commented"):
            phrase = action
        row = {"key": key, "action": phrase, "url": url}
        activity = st.session_state.jira_activity
        if row not in activity:
            activity.append(row)
        epic = str(result.get("epic_key") or "")
        if epic and epic != key and phrase in {"filed", "created"}:
            epic_row = {"key": epic, "action": "filed", "url": _jira_board_href(), "epic": True}
            if not any(str(item.get("key") or "") == epic for item in activity):
                activity.append(epic_row)
        return f"Jira updated: {_jira_key_link(key, url)} {phrase}"
    return "Jira was not updated. The ticket stays in the app."


def _file_tickets(items: list[dict], *, notice_for: str = "") -> None:
    if not _jira_write_allowed():
        _remember_notice(JIRA_OFF, "file")
        return
    if _sandbox_paused():
        if notice_for:
            _remember_ticket_notice(notice_for, JIRA_PAUSED, [])
        else:
            _remember_notice(JIRA_PAUSED, "file", [])
        return
    board = _jira_board()
    if board is None:
        _remember_notice(JIRA_OFF, "file")
        return
    pace = _JiraPace(len(items) or 1, "Sending to Jira...")
    try:
        _file_tickets_body(board, items, pace, notice_for=notice_for)
        pace.close(str(st.session_state.get("jira_notice") or st.session_state.get("jira_ticket_notice", {}).get("text") or ""))
    except Exception:
        pace.fail(JIRA_NOT_UPDATED)
        _remember_notice(JIRA_NOT_UPDATED, "file", [])


def _file_tickets_body(board, items: list[dict], pace: _JiraPace | None = None, *, notice_for: str = "") -> None:
    results = []
    case_id = str(st.session_state.get("scenario_id") or "")
    for item in items:
        ticket_id = str(item.get("id") or "")
        cached = str(st.session_state.jira_keys.get(_jira_cache_id(ticket_id)) or "")
        if cached:
            result = {"ok": True, "action": "reused", "key": cached, "creates": 0, "url": board.browse(cached)}
        else:
            result = board.file_ticket(
                ticket_id=ticket_id,
                case_id=case_id,
                summary=str(item.get("text") or item.get("title") or ticket_id),
                description=_ticket_description(item),
                creates_used=int(st.session_state.jira_creates),
            )
        result["ticket_id"] = ticket_id
        _record_jira(result, "filed")
        results.append(result)
        if pace:
            pace.tick()
    _save_writes(board)
    _finish_jira(results, "file", ticket_id=notice_for)


def _jira_file_button(item: dict) -> None:
    if not _jira_configured():
        return
    ticket_id = str(item.get("id") or "")
    if _jira_click("File in Jira", f"jira-file-{ticket_id}", f"file:{ticket_id}"):
        try:
            _file_tickets([item])
        finally:
            _end_jira_job()
        st.rerun()


def _jira_ticket_button(item: dict) -> None:
    if not _jira_configured():
        return
    ticket_id = str(item.get("id") or "")
    if _jira_click("File in Jira", f"jira-ticket-{ticket_id}", f"file:{ticket_id}"):
        try:
            _file_tickets([item], notice_for=ticket_id)
        finally:
            _end_jira_job()
        st.rerun()


def _held(view: dict) -> dict:
    return (view.get("explore") or {}).get("_held") or {}


def _company_items(view: dict) -> list[dict]:
    _ensure_tickets(_complaint_ticket_rows(view))
    return [
        item
        for item in st.session_state.open_items
        if item.get("kind") == "ticket" and int(item.get("week") or 0) == 1
    ]


def _cause_items(view: dict) -> list[dict]:
    _ensure_tickets(_issue_ticket_rows(view))
    return [
        item
        for item in st.session_state.open_items
        if item.get("kind") == "ticket" and int(item.get("week") or 0) == 2
    ]


def _ensure_filed(board, item: dict) -> dict:
    ticket_id = str(item.get("id") or "")
    cache_id = _jira_cache_id(ticket_id)
    cached = str(st.session_state.jira_keys.get(cache_id) or "")
    if cached and not board._visitor_may_write(cached):
        st.session_state.jira_keys.pop(cache_id, None)
        cached = ""
    if cached:
        return {
            "ok": True,
            "action": "reused",
            "key": cached,
            "creates": 0,
            "url": board.browse(cached),
            "ticket_id": ticket_id,
        }
    result = board.file_ticket(
        ticket_id=ticket_id,
        case_id=str(st.session_state.get("scenario_id") or ""),
        summary=str(item.get("text") or item.get("title") or ticket_id),
        description=_ticket_description(item),
        creates_used=int(st.session_state.jira_creates),
    )
    result["ticket_id"] = ticket_id
    return result


def _sync_drafts(view: dict) -> None:
    if not _jira_write_allowed():
        _remember_notice(JIRA_OFF, "drafts")
        return
    board = _jira_board()
    if board is None:
        _remember_notice(JIRA_OFF, "drafts")
        return
    if _sandbox_paused():
        _remember_notice(JIRA_PAUSED, "drafts", [])
        return
    companies = _company_items(view)
    pace = _JiraPace(len(companies) or 1, "Syncing drafts to Jira...")
    try:
        _sync_drafts_body(board, view, pace)
        pace.close(str(st.session_state.get("jira_notice") or ""))
    except Exception:
        pace.fail(JIRA_NOT_UPDATED)
        _remember_notice(JIRA_NOT_UPDATED, "drafts", [])


def _sync_drafts_body(board, view: dict, pace: _JiraPace | None = None) -> None:
    results = []
    causes = _cause_items(view)
    for item in _company_items(view):
        if pace:
            pace.tick()
        filed = _ensure_filed(board, item)
        _record_jira(filed, "filed")
        results.append(filed)
        key = str(filed.get("key") or "")
        if not key:
            continue
        stepped = board.sync_step(
            ticket_id=str(item.get("id") or ""),
            key=key,
            step="week2",
            body=str(item.get("message") or ""),
            status="In Progress",
        )
        stepped["ticket_id"] = item.get("id")
        _record_jira(stepped, "commented and moved to In Progress")
        results.append(stepped)
        for cause in causes:
            if str(cause.get("company") or "") != str(item.get("company") or ""):
                continue
            child = _ensure_filed(board, cause)
            _record_jira(child, "filed")
            results.append(child)
            child_key = str(child.get("key") or "")
            if not child_key:
                continue
            linked = board.link(key, child_key)
            linked["ticket_id"] = cause.get("id")
            _record_jira(linked, f"linked to {key}")
            results.append(linked)
    _save_writes(board)
    _refresh_carried_statuses(board)
    _finish_jira(results, "drafts")


def _sync_findings(view: dict) -> None:
    if not _jira_write_allowed():
        _remember_notice(JIRA_OFF, "findings")
        return
    board = _jira_board()
    if board is None:
        _remember_notice(JIRA_OFF, "findings")
        return
    if _sandbox_paused():
        _remember_notice(JIRA_PAUSED, "findings", [])
        return
    items = _cause_items(view)
    pace = _JiraPace(len(items) or 1, "Syncing findings to Jira...")
    try:
        _sync_findings_body(board, view, pace)
        pace.close(str(st.session_state.get("jira_notice") or ""))
    except Exception:
        pace.fail(JIRA_NOT_UPDATED)
        _remember_notice(JIRA_NOT_UPDATED, "findings", [])


def _sync_findings_body(board, view: dict, pace: _JiraPace | None = None) -> None:
    results = []
    for item in _cause_items(view):
        if pace:
            pace.tick()
        filed = _ensure_filed(board, item)
        _record_jira(filed, "filed")
        results.append(filed)
        key = str(filed.get("key") or "")
        if not key:
            continue
        code = str(item.get("code") or "")
        branch = str(item.get("branch") or "")
        body = (
            f"Root cause: {item.get('title') or code}. "
            f"Fishbone branch: {branch}. "
            f"Evidence: {item.get('message') or ''}"
        )
        stepped = board.sync_step(
            ticket_id=str(item.get("id") or ""),
            key=key,
            step="week3",
            body=body,
            status="In Progress",
            labels=[f"root-cause-{code}"] if code else [],
        )
        stepped["ticket_id"] = item.get("id")
        _record_jira(stepped, "commented and moved to In Progress")
        results.append(stepped)
    _save_writes(board)
    _refresh_carried_statuses(board)
    _finish_jira(results, "findings")


def _sync_resolution(view: dict) -> None:
    if not _jira_write_allowed():
        _remember_notice(_nothing_sent_notice("resolve"), "resolve")
        return
    board = _jira_board()
    if board is None:
        _remember_notice(_nothing_sent_notice("resolve"), "resolve")
        return
    targets = _company_items(view) + _cause_items(view)
    pace = None if _sandbox_paused() else _JiraPace(len(targets) or 1, "Resolving in Jira...")
    try:
        _sync_resolution_body(board, view, pace)
        if pace:
            pace.close(str(st.session_state.get("jira_notice") or ""))
    except Exception:
        notice = JIRA_NOT_UPDATED
        if _session_created_keys():
            notice = _resolve_against_session(notice, [])
        if pace:
            pace.fail(notice)
        _remember_notice(notice, "resolve", [])


def _close_plan(board, view: dict, pace: _JiraPace | None = None) -> tuple[list[dict], set[str]]:
    """File the week's plan if needed, mark every plan task done, and leave the epic open."""
    scenario = _scenario_for_session()
    if not scenario:
        return [], set()
    with checkout(_SRC):
        from invalid_agent.artifacts.controls import go_no_go
        from invalid_agent.integrations.agile import close_remaining, sync_plan, week_notes
        from invalid_agent.nodes.planner import build_plan, build_risks
        from invalid_agent.ui.chrome import plain_gate

    story_week = int(view.get("story_week") or st.session_state.get("story_week") or 4)
    top = {
        "cause": str(view.get("cause") or "no_single_cause"),
        "level": str(view.get("level") or ""),
    }
    plan = build_plan(scenario, top, story_week)
    risks = build_risks(top, story_week)
    written = week_notes(plan, risks, story_week)
    results = sync_plan(
        board,
        case_id=str(scenario.get("id") or ""),
        tasks=list(plan["tasks"]),
        week=story_week,
        review=written["review"],
        retro=written["retro"],
        creates_used=int(st.session_state.get("jira_creates") or 0),
    )
    kept: list[dict] = []
    keys = dict(st.session_state.get("jira_plan_keys") or {})
    epic_key = ""
    for result in results:
        _record_jira(result, str(result.get("action") or "updated"))
        kept.append(result)
        ticket_id = str(result.get("ticket_id") or "")
        key = str(result.get("key") or "")
        if ticket_id.startswith("plan-") and ticket_id.count("-") == 1 and key:
            keys[ticket_id.removeprefix("plan-")] = key
        epic_key = epic_key or str(result.get("epic_key") or "")
    recommendation = (
        "Final recommendation. This is a practice investigation, not a medical decision.\n"
        + plain_gate(go_no_go(plan, risks, story_week))
    )
    done_keys: set[str] = set()
    for result in close_remaining(
        board,
        tasks=list(plan["tasks"]),
        keys_by_id=keys,
        epic_key=epic_key,
        recommendation=recommendation,
        week=story_week,
    ):
        _record_jira(result, str(result.get("action") or "updated"))
        kept.append(result)
        key = str(result.get("key") or "")
        action = str(result.get("action") or "")
        if key and result.get("ok") and (action == "already" or result.get("to") == "Done" or "moved to Done" in action):
            done_keys.add(key)
    return kept, done_keys


def _scenario_for_session() -> dict:
    public = load_settings().data_backend == "openfda"
    for path in _scenarios(public):
        scenario = load_scenario(path)
        if str(scenario.get("id") or "") == str(st.session_state.get("scenario_id") or ""):
            return scenario
    return {}


def _sync_resolution_body(board, view: dict, pace: _JiraPace | None = None) -> None:
    results: list[dict] = []
    closeouts = {str(row.get("company") or ""): str(row.get("statement") or "") for row in (_held(view).get("closeouts") or [])}
    if not closeouts:
        closeouts = {
            str(row.get("company") or ""): str(row.get("statement") or "")
            for row in ((view.get("explore") or {}).get("closeouts") or [])
        }
    targets = _company_items(view) + _cause_items(view)
    done_keys: set[str] = set()
    for item in targets:
        if pace:
            pace.tick()
        filed = _ensure_filed(board, item)
        _record_jira(filed, "filed")
        results.append(filed)
        key = str(filed.get("key") or "")
        if not key:
            continue
        statement = closeouts.get(str(item.get("company") or ""), "")
        stepped = board.sync_step(
            ticket_id=str(item.get("id") or ""),
            key=key,
            step="week4",
            body=statement or "Resolution recorded from the week-4 close-out.",
            status="Done",
        )
        stepped["ticket_id"] = item.get("id")
        _record_jira(stepped, "commented and moved to Done")
        results.append(stepped)
        action = str(stepped.get("action") or "")
        if stepped.get("ok") and ("moved to Done" in action or stepped.get("to") == "Done" or action == "already"):
            done_keys.add(key)
    if pace:
        pace.action = "Closing the plan in Jira..."
        pace.box.update(label=pace.action)
        pace.line.empty()
    plan_results, plan_done = _close_plan(board, view, None)
    results.extend(plan_results)
    done_keys.update(plan_done)
    created = [
        str(key)
        for key in list((st.session_state.get("jira_keys") or {}).values())
        + list((st.session_state.get("jira_plan_keys") or {}).values())
        if key
    ]
    still_open: list[str] = []
    for closed in board.close_session_issues(
        skip_keys=done_keys,
        also_keys=created,
    ):
        if closed.get("action") == "still-open":
            key = str(closed.get("key") or "")
            if key and key not in still_open:
                still_open.append(key)
            results.append(closed)
            continue
        _record_jira(closed, "moved to Done")
        results.append(closed)
    st.session_state.jira_still_open = still_open
    _save_writes(board)
    _mark_carried_done(results)
    _refresh_carried_statuses(board)
    _finish_jira(results, "resolve")


def _jira_sync_button(view: dict, step_id: str, week: int) -> None:
    if not _jira_configured() or not _part_shown(int(week), step_id):
        return
    if step_id == "pareto" and _jira_click("Sync drafts to Jira", "jira-sync-drafts", "drafts"):
        try:
            _sync_drafts(view)
        finally:
            _end_jira_job()
        st.rerun()
    elif step_id == "responses" and _jira_click("Sync findings to Jira", "jira-sync-findings", "findings"):
        try:
            _sync_findings(view)
        finally:
            _end_jira_job()
        st.rerun()
    elif step_id == "closeout" and _jira_click("Resolve in Jira", "jira-resolve", "resolve"):
        try:
            _sync_resolution(view)
        finally:
            _end_jira_job()
        st.rerun()
    source = {"pareto": "drafts", "responses": "findings", "closeout": "resolve"}.get(step_id, "")
    if source:
        _show_jira_banner(source)


def _render_jira_activity() -> None:
    notice = str(st.session_state.get("jira_notice") or "").strip()
    if not _jira_write_allowed():
        if not notice:
            st.caption(JIRA_OFF)
        else:
            st.info(notice)
        return
    with checkout(_SRC):
        from invalid_agent.ui.chrome import SANDBOX_CAPTION

    st.caption(SANDBOX_CAPTION)
    _show_jira_banner("passcode")
    statuses = dict(st.session_state.get("jira_plan_status") or {})
    if st.session_state.get("jira_status_error"):
        st.caption("Jira status could not be read.")
    elif statuses:
        with checkout(_SRC):
            from invalid_agent.integrations.agile import visible_statuses

        shown = visible_statuses(
            statuses,
            dict(st.session_state.get("jira_plan_weeks") or {}),
            int(st.session_state.get("story_week") or 0),
        )
        if shown:
            st.caption(
                "Ticket status from Jira. "
                + ", ".join(
                    f"{_step_phrase(task_id)} is {_status_word(name)}"
                    for task_id, name in shown.items()
                )
            )
    if st.session_state.get("jira_plan_keys") and st.button(
        "Refresh from Jira",
        key="jira-refresh-status",
        disabled=bool(st.session_state.get("jira_busy")),
    ):
        _refresh_plan_status(force=True)
        shown = dict(st.session_state.get("jira_plan_status") or {})
        if shown:
            st.session_state.jira_refresh_note = "Statuses updated. " + ", ".join(
                f"{_step_phrase(str(task_id))} is {_status_word(name)}"
                for task_id, name in shown.items()
            )
        else:
            st.session_state.jira_refresh_note = "Jira did not return a status for these tasks."
        st.rerun()
    if st.session_state.get("jira_refresh_note"):
        st.caption(str(st.session_state.get("jira_refresh_note") or ""))
    rows = list(st.session_state.get("jira_activity") or [])
    if rows and not st.session_state.get("finished"):
        filed = len(_session_created_keys())
        st.markdown(f"**Jira activity.** This session sent {len(rows)} updates. {filed} were new tickets.")
        st.markdown("**Technical log**")
        for row in rows:
            st.markdown(
                f"- {row.get('action') or 'updated'}: "
                f"{_jira_key_link(str(row.get('key') or ''), str(row.get('url') or ''))}"
            )


def _render_action_items(view: dict, week: int, step_id: str) -> None:
    if week != 1 or step_id != "eda" or not _part_shown(week, step_id):
        return
    _ensure_tickets(_complaint_ticket_rows(view))
    items = [
        item
        for item in st.session_state.open_items
        if item.get("kind") == "ticket" and int(item.get("week") or 0) == 1
    ]
    if not items:
        return
    st.subheader("Action Items")
    for item in items:
        _show_ticket_link(item, key=f"ticket-action-{item['id']}")
        _jira_file_button(item)
    if _jira_configured() and _jira_click("File all in Jira", "jira-file-all", "file-all"):
        try:
            _file_tickets(items)
        finally:
            _end_jira_job()
        st.rerun()
    _show_jira_banner("file")


def _render_carried(week: int) -> None:
    if week <= 1:
        return
    carried = [
        item
        for item in st.session_state.open_items
        if int(item["week"]) < week
        and item.get("kind") in {"ticket", "flag"}
        and str(item.get("text") or "").strip()
        and str(item.get("status") or "") != "done"
    ]
    known = dict(st.session_state.get("jira_key_status") or {})
    saved = dict(st.session_state.get("jira_keys") or {})
    carried = [
        item
        for item in carried
        if known.get(str(saved.get(_jira_cache_id(str(item.get("id") or ""))) or "")) != "Done"
    ]
    ours = set(_session_created_keys())
    ours.update(str(key) for key in (st.session_state.get("jira_plan_keys") or {}).values() if key)
    still = [
        key
        for key in (st.session_state.get("jira_still_open") or [])
        if str(key).strip() and str(key) in ours and known.get(str(key)) != "Done"
    ]
    if not carried and not still:
        return
    st.subheader("Still to do from earlier weeks")
    notice = str(st.session_state.get("jira_notice") or "")
    if "Nothing was sent" in notice and not st.session_state.get("jira_keys"):
        st.caption("Nothing was filed, so these are still to do.")
    for item in carried:
        st.markdown(_say(_item_line(item)))
    for key in still:
        st.markdown(key)


def _render_insights(week: int) -> None:
    st.subheader(f"Week {week} insights")
    items = [
        item
        for item in st.session_state.open_items
        if int(item["week"]) == week and str(item.get("text") or "").strip()
    ]
    if not items:
        st.markdown("No confirmed insight yet. Tell the agent what you see. A confirmed insight will land here.")
        return
    for item in items:
        if item.get("kind") == "ticket":
            continue
        st.markdown(_say(_item_line(item)))


def _render_talk(view: dict, beat_id: str, week: int, rules_only: bool) -> None:
    st.subheader("Talk to the agent")
    if beat_id == "done":
        st.caption("Ask about the four weeks. There is no current week on this page.")
    else:
        st.caption("Type a question, or type what you think is going on. The reply uses this week's counts.")
    talk_key = f"talk_text_{int(st.session_state.get('talk_nonce') or 0)}"
    with st.form("talk-form", clear_on_submit=True):
        message = st.text_input("Your question or insight", key=talk_key)
        submitted = st.form_submit_button("Tell the agent")
    if submitted:
        _apply_talk(str(message or ""), view, beat_id, week, rules_only)
        st.rerun()
    prompts = example_prompts(view, beat_id)
    st.caption("Or try one of these.")
    for index, prompt in enumerate(prompts):
        if st.button(_hide_codes(prompt), key=f"ex-{beat_id}-{index}"):
            _apply_talk(prompt, view, beat_id, week, rules_only)
            st.rerun()
    last = st.session_state.get("last_reply") or {}
    if last and int(last.get("week") or 0) == week and str(last.get("beat") or "") == beat_id:
        if last.get("user_text") and str(last.get("user_text")) != "Show me":
            st.markdown("**You said.** " + str(last["user_text"]))
        st.markdown(_say(str(last.get("text") or "")))


def _offer_deck(view: dict, scenario: dict) -> None:
    if int(view["story_week"]) < 4:
        return
    st.caption("The slide deck uses the same numbers as this wrap-up.")
    if st.button("Prepare the slides", key="prepare-deck"):
        payload = _deck_bytes(view, scenario)
        st.session_state.deck_bytes = payload
        st.session_state.deck_error = payload is None
        st.rerun()
    if st.session_state.get("deck_error"):
        st.error("The slide file did not build. Try again. This page does not show the error detail.")
    payload = st.session_state.get("deck_bytes")
    if payload:
        st.download_button(
            "Download the slides",
            data=payload,
            file_name="exec_deck.pptx",
            mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            key="download-deck",
        )


def _deck_bytes(view: dict, scenario: dict) -> bytes | None:
    with checkout(_SRC):
        from invalid_agent.artifacts.deck import write_deck
    facts = {
        "scenario_id": str(scenario.get("id") or "case"),
        "device": str(scenario.get("device") or "device"),
        "banner": PUBLIC_BANNER if not view.get("estimable") else PRACTICE_BANNER,
        "estimable": bool(view.get("estimable")),
        "rate_pct": float(view["rate"]) * 100.0,
        "k": int(view["k"]),
        "n": int(view["n"]),
        "ci_low_pct": float(view["ci_low"]) * 100.0,
        "ci_high_pct": float(view["ci_high"]) * 100.0,
        "spec_pct": float(scenario.get("spec_invalid_rate", 0.02)) * 100.0,
        "promised_pct": float(scenario.get("promised_validity", 0.98)) * 100.0,
        "cause": str(view.get("cause") or "no_single_cause"),
        "level": str(view.get("level") or "the leading group"),
        "category": "Leading group" if view.get("single") else "Unresolved",
        "recommendation": str(view.get("decision") or ""),
        "after_pct": float(view.get("after_rate") or 0.0) * 100.0,
        "label": str(view.get("projection_sentence") or ""),
        "single": bool(view.get("single")),
        "cost": int(view.get("cost") or 0),
        "unit": int(view.get("unit") or 0),
        "held_runs": int(view.get("held_runs") or 0),
        "quality_lines": list(view.get("quality_lines") or []),
        "d7": str(view.get("decision") or ""),
        "chart": view.get("chart"),
    }
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "exec_deck.pptx"
            write_deck(path, facts)
            return path.read_bytes()
    except Exception as exc:
        _LOG.error("deck build failed: %s", type(exc).__name__)
        return None



def _reveal(view: dict, beat_id: str, week: int) -> None:
    """Log this part's key insight. The reader asked to be shown the point."""
    finding, body = part_fact(view, beat_id)
    body = str(body or "").strip()
    if not body:
        _mark_done(week, beat_id)
        _mark_shown(week, beat_id)
        return
    existing = next(
        (
            item
            for item in st.session_state.open_items
            if item.get("signature") == finding and int(item.get("week") or 0) == int(week)
        ),
        None,
    )
    if existing is None:
        text = f"Here is the point of this part. {body}"
        st.session_state.open_items.append(
            {
                "week": week,
                "key": "Insight",
                "text": body,
                "kind": "insight",
                "signature": finding,
            }
        )
        st.session_state.last_reply = {
            "week": week,
            "beat": beat_id,
            "user_text": "Show me",
            "text": text,
        }
        st.session_state.talk_nonce = int(st.session_state.get("talk_nonce") or 0) + 1
    _mark_done(week, beat_id)
    _mark_shown(week, beat_id)


def _log_week_tickets(view: dict, week: int) -> None:
    if week == 1:
        _ensure_tickets(_complaint_ticket_rows(view))
    elif week == 2:
        _ensure_tickets(_issue_ticket_rows(view))


def _render_closeout_charts(view: dict, scenario: dict, week: int) -> None:
    """Practice close-out draws the weekly rate chart and the plan bars.

    A file that counts problem reports (the public MAUDE case) does not get
    an invalid-rate chart. The deck PNG is unchanged.
    """
    chart = view.get("chart") or {}
    points = chart.get("points") or []
    if view.get("estimable") and points:
        st.caption(
            "Weekly rate chart on this practice file. The file counts test runs. "
            "The center line is all invalids divided by all runs. "
            "For a week with count n, the spread is the square root of center times (1 minus center) divided by n. "
            "The high line is the center plus 3 times that spread. "
            "The low line is the larger of 0 and the center minus 3 times that spread. "
            "A red X is a rule-1 point, one week outside those lines. "
            "These numbers are synthetic. They are not a clinical result."
        )
        st.plotly_chart(
            p_chart_figure(chart),
            use_container_width=True,
            key=_widget_key(week, "closeout", "rate"),
        )
        after = view.get("after_chart") or {}
        if after.get("points"):
            st.caption("The second line is a what-if on this same file. It is not a new test.")
            st.plotly_chart(
                before_after_figure(chart, after),
                use_container_width=True,
                key=_widget_key(week, "closeout", "whatif"),
            )
    elif not view.get("estimable"):
        st.caption(
            "This file counts problem reports, not test runs. "
            "The page does not draw a weekly invalid-rate chart here."
        )
    with checkout(_SRC):
        from invalid_agent.artifacts.controls import (
            critical_path,
            downloads,
            schedule,
            swimlane_markdown,
        )
        from invalid_agent.integrations.agile import (
            burndown_csv,
            burndown_from_statuses,
            burndown_rows,
            overlay_jira,
        )
        from invalid_agent.artifacts.gantt import gantt_figure
        from invalid_agent.nodes.planner import build_plan, build_risks

    story_week = int(view.get("story_week") or week)
    top = {
        "cause": str(view.get("cause") or "no_single_cause"),
        "level": str(view.get("level") or ""),
    }
    history = [
        (cursor, build_plan(scenario, top, cursor), build_risks(top, cursor))
        for cursor in range(0, story_week + 1)
    ]
    _cursor, plan, risks = history[-1]
    chain = ", ".join(_step_phrase(task_id) for task_id in critical_path(schedule(plan)))
    st.markdown('<div id="plan-chart"></div>', unsafe_allow_html=True)
    st.caption(
        "Each bar is one task on the investigation plan, across days. "
        "The plan is computed for this file. It is not a clinical timeline."
    )
    st.plotly_chart(
        gantt_figure(plan),
        use_container_width=True,
        key=_widget_key(week, "closeout", "plan"),
    )
    st.caption(
        f"The longest chain is {chain}. A task is on it when it has no spare days. "
        "Owners by week sit next to those bars. "
        "Responsible does the task. Accountable owns the result. Consulted was asked. Informed is told."
    )
    st.markdown(swimlane_markdown(plan, story_week, full_names=True))
    st.markdown('<div id="closeout-downloads"></div>', unsafe_allow_html=True)
    st.markdown("**Project files**")
    for _label, filename, _mime, payload in downloads(plan, risks, story_week, history):
        text = payload.decode("utf-8", errors="replace") if isinstance(payload, bytes) else str(payload)
        st.markdown(f"**{filename}**")
        if filename.endswith(".md"):
            st.markdown(text)
        else:
            st.code(text, language="xml" if filename.endswith(".xml") else None)
    rows = burndown_rows([(cursor, item) for cursor, item, _risks in history])
    statuses = dict(st.session_state.get("jira_plan_status") or {})
    rows = overlay_jira(rows, burndown_from_statuses(plan, statuses, story_week))
    open_tasks = [
        _step_phrase(str(task_id))
        for task_id, name in statuses.items()
        if _status_word(str(name)) != "Done"
    ]
    if statuses and open_tasks:
        chart_line = (
            f"The plan chart is not the ticket list. Still to do on the plan: {', '.join(open_tasks)}. "
            "Tickets from earlier weeks are listed separately."
        )
    elif statuses:
        chart_line = "Every synced plan task is Done. Tickets from earlier weeks are listed separately."
    else:
        chart_line = (
            "This chart is the investigation plan, not a count of tickets. "
            "Tickets still to do are listed separately. Nothing here has been read from Jira."
        )
    st.caption(chart_line)
    st.markdown("**burndown.csv**")
    st.code(burndown_csv(rows), language=None)


def _company_order(name: str) -> tuple[int, str]:
    """Roche, then Abbott, then Siemens, then any other company by name."""
    folded = str(name or "").casefold()
    for index, token in enumerate(("roche", "abbott", "siemens")):
        if token in folded:
            return (index, folded)
    return (3, folded)


def _render_audit(view: dict, step_id: str, scenario: dict, week: int) -> None:
    with checkout(_SRC):
        from invalid_agent.ui.audit import closeout_card, hints_for
        from invalid_agent.ui.plain import code_phrase
    facts = view.get("explore") or {}
    for line in hints_for(step_id):
        st.markdown(_say(line))
    st.caption(str(facts.get("share_line") or "invalid share of field problem reports"))
    mart_line = str(view.get("mart_sentence") or "").strip()
    if mart_line:
        st.caption(mart_line)
    if step_id == "eda":
        st.markdown(
            "Note: companies with fewer than 100 reports are marked too few reports to judge and are not flagged."
        )
        st.markdown("**First 10 rows of the dataset**")
        preview = _blank_preview(list(facts.get("preview") or []))
        if preview:
            st.dataframe(preview, use_container_width=True, key=_widget_key(week, step_id, "preview"))
        st.markdown("**Aggregated invalid data by company**")
        companies = facts.get("companies") or []
        if companies:
            st.dataframe(
                [
                    {
                        "company": row["name"],
                        "complaints": f"{int(row['total']):,}",
                        "invalid complaints": f"{int(row['invalid']):,}",
                        "invalid share": f"{float(row['share']) * 100:.2f}%",
                        "note": row.get("note") or "",
                    }
                    for row in companies
                ],
                use_container_width=True,
                key=_widget_key(week, step_id, "companies"),
            )
            st.subheader("All companies")
            st.plotly_chart(
                company_share_figure(companies),
                use_container_width=True,
                key=_widget_key(week, step_id, "share"),
            )
        if not _part_shown(week, step_id):
            st.caption("Which companies are over 1% stays off this page until Show me.")
        else:
            st.markdown("**Invalid by company exceeding 1% and has enough N**")
            flagged = facts.get("flagged") or []
            if flagged:
                st.dataframe(
                    [
                        {
                            "company": row["name"],
                            "invalid": row["invalid"],
                            "total": row["total"],
                            "rate": f"{float(row['share']) * 100:.2f}%",
                        }
                        for row in flagged
                    ],
                    use_container_width=True,
                    key=_widget_key(week, step_id, "flagged"),
                )
        return
    if step_id == "pareto":
        st.markdown("**Which problems show up most**")
        st.markdown(
            "These are the problem types, largest first. "
            "The smallest set at the top is enough to bring the company under 1%. "
            "A tie means any one of those types."
        )
        bundles = sorted(
            list(facts.get("cause_sets") or []),
            key=lambda bundle: _company_order(str(bundle.get("name") or "")),
        )
        for bundle in bundles:
            st.subheader(str(bundle["name"]))
            chart_rows = [
                {
                    **row,
                    "code": code_phrase(str(row.get("code") or "")),
                    "cumulative_share": row.get("cumulative") or 0,
                }
                for row in bundle.get("pareto") or []
            ]
            if chart_rows:
                st.plotly_chart(
                    pareto_figure(chart_rows, count_title="Invalid reports"),
                    use_container_width=True,
                    key=_widget_key(week, step_id, "pareto", bundle.get("name")),
                )
            if _part_shown(week, step_id):
                tied = bundle.get("tied") or []
                if tied:
                    note = f"tied at {int(bundle.get('tie_count') or 0)}"
                    causes = " or ".join(f"{code_phrase(str(code))} ({note})" for code in tied)
                else:
                    causes = ", ".join(
                        f"{code_phrase(str(cause['code']))} ({int(cause['count'])})" for cause in bundle["causes"]
                    )
                st.markdown(
                    _say(
                        f"Smallest set that gets under 1%: {causes or 'none'}. "
                        f"Projected share {float(bundle.get('projected') or 0) * 100:.2f}%."
                    )
                )
        if not _part_shown(week, step_id):
            st.caption("The smallest set and the projected share stay off this page until Show me.")
        codes = []
        for bundle in facts.get("cause_sets") or []:
            for row in list(bundle.get("pareto") or []) + list(bundle.get("causes") or []):
                code = str(row.get("code") or "")
                if code and code not in codes:
                    codes.append(code)
        if codes:
            st.caption(_say("Problem types on this chart: " + ", ".join(code_phrase(code) for code in codes) + "."))
        requests = list(facts.get("requests") or [])
        if requests and _part_shown(week, step_id):
            _ensure_tickets(_complaint_ticket_rows(view))
            st.subheader("Draft requests to manufacturers (from the independent data reviewer, not sent)")
            st.markdown(
                "These are draft requests from us, the independent reviewer of the public field data, "
                "to each manufacturer. They are not sent."
            )
            for request in requests:
                item = _find_ticket(1, str(request.get("company") or ""))
                if item:
                    _show_ticket_link(item, key=f"ticket-draft-{item['id']}")
                else:
                    st.markdown(f"**{request.get('summary') or ''}**")
                st.markdown(_say(str(request.get("message") or "")))
            _jira_sync_button(view, step_id, week)
        return
    if step_id == "responses":
        st.markdown(
            "On this page: [Company notes](#company-notes) · "
            "[Cause diagrams](#cause-diagrams) · [Jira](#jira-findings)"
        )
        st.markdown('<div id="company-notes"></div>', unsafe_allow_html=True)
        st.markdown("**Company notes and cause diagrams**")
        st.markdown(
            "Note: each note is simulated and was not sent. "
            "The fishbone (possible causes sorted into groups) marks the branch the note points at."
        )
        shown = _part_shown(week, step_id)
        if facts.get("issues") and shown:
            _ensure_tickets(_issue_ticket_rows(view))
        grouped: dict[str, list] = {}
        for issue in facts.get("issues") or []:
            grouped.setdefault(str(issue.get("company") or ""), []).append(issue)
        st.markdown('<div id="cause-diagrams"></div>', unsafe_allow_html=True)
        for company in sorted(grouped, key=_company_order):
            group = grouped[company]
            st.subheader(company or "Company")
            for issue in group:
                code = str(issue.get("code") or "")
                item = _find_ticket(2, company, code) if shown else None
                if item:
                    _show_ticket_link(item, key=f"ticket-issue-{item['id']}")
                else:
                    heading = _review_title(2, company, _cause_plain(code))
                    st.markdown(f"**{_hide_codes(heading)}**")
                st.markdown(_say(issue["testimonial"]))
                st.plotly_chart(
                    fishbone_figure(issue["branch"]),
                    use_container_width=True,
                    key=_widget_key(week, step_id, "fishbone", company, code, issue.get("branch")),
                )
        st.markdown('<div id="jira-findings"></div>', unsafe_allow_html=True)
        _jira_sync_button(view, step_id, week)
        return
    st.markdown(
        "On this page: [Close-out statements](#closeout-statements) · "
        "[Plan chart](#plan-chart) · [Project files](#closeout-downloads)"
    )
    st.markdown('<div id="closeout-statements"></div>', unsafe_allow_html=True)
    st.markdown("**Close-out statements**")
    st.markdown(
        "Note: each close-out is simulated and was not sent. "
        "The projected share is what remains after the cause set is removed."
    )
    for line in view.get("quality_lines") or []:
        st.markdown(_say(str(line)))
    rows = list(facts.get("closeouts") or [])
    if not _part_shown(week, step_id):
        st.caption("Each company's projected share stays off this page until Show me.")
    elif not rows:
        st.markdown("No close-out is available for this case.")
    else:
        for row in sorted(rows, key=lambda row: _company_order(str(row.get("company") or ""))):
            st.subheader(str(row.get("company") or "Company"))
            with st.container(border=True):
                st.markdown(_say(f"**{closeout_card(row)}**"))
                st.markdown(_say(str(row.get("statement") or "")))
    _render_closeout_charts(view, scenario, week)
    _jira_sync_button(view, step_id, week)
    _offer_deck(view, scenario)


def _nav(week: int, beat: int, finished: bool, view: dict) -> None:
    del beat
    step = GUIDE_STEPS[week - 1]
    back, forward = st.columns(2)
    with back:
        if week == 1 and not finished and not _part_done(week, "eda"):
            st.caption("Week 1 is the start of the story.")
        elif st.button("Back", key="back"):
            leaving = False
            if finished:
                st.session_state.finished = False
            elif week > 1:
                st.session_state.story_week = week - 1
                st.session_state.beat = 0
                leaving = True
            if leaving:
                _clear_jira_notice()
            st.rerun()
    with forward:
        if finished:
            return
        ready = _part_done(week, step.id)
        shown = _part_shown(week, step.id)
        if not shown:
            st.caption("Press Show me to see this week's finding.")
        if st.button("Show me", key="show-me", type="primary" if not shown else "secondary", disabled=shown):
            _reveal(view, step.id, week)
            st.rerun()
        if week >= 4:
            label = "Finish the story"
        else:
            nxt = GUIDE_STEPS[week]
            label = f"Next: Week {week + 1} — {nxt.title}"
        if st.button(label, key="next", type="primary" if ready else "secondary", disabled=not ready):
            if not _part_done(week, step.id):
                return
            _log_week_tickets(view, week)
            if week < 4:
                _clear_jira_notice()
                st.session_state.story_week = week + 1
                st.session_state.beat = 0
                st.session_state.unlocked_week = max(int(st.session_state.unlocked_week), week + 1)
            else:
                notice = ""
                if _jira_configured():
                    st.session_state.jira_busy = "finish"
                    try:
                        notice = _delete_run_issues()
                    finally:
                        _end_jira_job()
                _clear_jira_notice()
                if notice:
                    _remember_notice(notice, "finish")
                st.session_state.finished = True
            st.rerun()


def _scroll_to_week(week: int) -> None:
    """Scroll the main pane to the top once per week change, not on later reruns."""
    week = int(week)
    if st.session_state.get("_scroll_week") == week:
        return
    st.session_state._scroll_week = week
    import streamlit.components.v1 as components

    components.html(
        "<script>(function(){"
        "var doc=window.parent.document;"
        "var main=doc.querySelector('section.main')||doc.querySelector('[data-testid=\"stMain\"]');"
        "if(main){main.scrollTo(0,0);}else{window.parent.scrollTo(0,0);}"
        "})();</script>",
        height=0,
        width=0,
    )


def _status_word(name: str) -> str:
    """One status name: To Do, In Progress, or Done."""
    folded = str(name or "").casefold()
    if folded in {"backlog", "open", "to do", "todo"}:
        return "To Do"
    if folded in {"closed", "done"}:
        return "Done"
    if folded in {"in progress", "in-progress"}:
        return "In Progress"
    return str(name or "")


def _plan_statuses_from_results(
    results: list[dict],
    planned: dict[str, str],
    previous: dict[str, str] | None = None,
) -> dict[str, str]:
    """Statuses for the burndown. A move wins. A create or reuse with no move is To Do."""
    statuses = dict(previous or {})
    for result in results:
        ticket_id = str(result.get("ticket_id") or "")
        if not ticket_id.startswith("plan-") or ticket_id.count("-") != 1:
            continue
        task_id = ticket_id.removeprefix("plan-")
        moved_to = str(result.get("to") or "")
        action = str(result.get("action") or "")
        if moved_to:
            statuses[task_id] = moved_to
        elif action == "already":
            statuses[task_id] = planned.get(task_id) or statuses.get(task_id) or "To Do"
        elif action == "skipped":
            prior = dict(previous or {})
            if task_id in prior:
                statuses[task_id] = prior[task_id]
            else:
                statuses.pop(task_id, None)
        elif action in {"created", "reused"} and task_id not in statuses and action != "skipped":
            statuses[task_id] = "To Do"
    return statuses


def _sync_plan(view: dict, scenario: dict, week: int) -> None:
    if not _jira_write_allowed():
        _remember_notice(JIRA_OFF, "plan")
        return
    board = _jira_board()
    if board is None:
        _remember_notice(JIRA_OFF, "plan")
        return
    with checkout(_SRC):
        from invalid_agent.integrations.agile import sync_plan, week_notes
        from invalid_agent.nodes.planner import build_plan, build_risks

    story_week = int(week)
    top = {
        "cause": str(view.get("cause") or "no_single_cause"),
        "level": str(view.get("level") or ""),
    }
    plan = build_plan(scenario, top, story_week)
    risks = build_risks(top, story_week)
    notes = week_notes(plan, risks, story_week)
    if _sandbox_paused():
        _remember_notice(JIRA_PAUSED, "plan", [])
        return
    tasks = list(plan["tasks"])
    pace = _JiraPace(len(tasks) or 1, "Syncing the plan to Jira...")
    try:
        results = sync_plan(
            board,
            case_id=str(scenario.get("id") or st.session_state.get("scenario_id") or ""),
            tasks=tasks,
            week=story_week,
            review=notes["review"],
            retro=notes["retro"],
            creates_used=int(st.session_state.get("jira_creates") or 0),
            on_progress=pace.tick,
        )
    except Exception:
        pace.fail(JIRA_NOT_UPDATED)
        _remember_notice(JIRA_NOT_UPDATED, "plan", [])
        return
    for result in results:
        _record_jira(result, str(result.get("action") or "updated"))
        moved_to = str(result.get("to") or "")
        if moved_to and result.get("key"):
            known = st.session_state.setdefault("jira_key_status", {})
            known[str(result.get("key"))] = moved_to
    _mark_carried_done(results)
    sprint = results[-1] if results else {}
    _save_writes(board)
    planned = {str(task.get("id") or ""): str(task.get("status") or "To Do") for task in tasks}
    previous = dict(st.session_state.get("jira_plan_status") or {})
    statuses = _plan_statuses_from_results(results, planned, previous)
    needed = {str(task.get("id") or "") for task in tasks}
    if not needed <= set(statuses):
        _refresh_plan_status(force=True)
        live = dict(st.session_state.get("jira_plan_status") or {})
        for task_id, name in live.items():
            if task_id in needed and name:
                statuses[task_id] = _status_word(str(name))
    st.session_state.jira_plan_status = statuses
    st.session_state.jira_status_at = time.time()
    extras = []
    covered = needed <= set(statuses)
    if sprint.get("supported") is False and not covered:
        extras.append("This Jira site has no sprint, so the chart stays on the plan.")
    elif sprint.get("supported") is False:
        extras.append("This Jira site has no sprint. The chart uses the statuses from this sync.")
    elif sprint.get("supported") is True:
        st.session_state.jira_sprint_name = str(sprint.get("sprint_name") or "")
    _refresh_carried_statuses(board)
    _finish_jira(results, "plan", extras)
    pace.close(str(st.session_state.get("jira_notice") or ""))


def _render_plan_sync(view: dict, scenario: dict, week: int, plan: dict | None) -> None:
    """Draw the week-1 plan and its one sync button, only after Show me."""
    if week != 1 or plan is None or not _jira_write_allowed() or not _part_shown(1, "eda"):
        return
    story_week = int(view.get("story_week") or week)
    tasks = [
        task
        for task in (plan.get("tasks") or [])
        if int(task.get("sim_week") or 0) <= story_week
    ]
    st.markdown("**Summary plan**")
    st.caption("These are the tasks for this week. The button under the list sends them to Jira.")
    for task in tasks:
        name = str(task.get("name") or task.get("id") or "").strip()
        if name:
            st.markdown(f"- {name}")
    if _jira_click("Sync the plan to Jira", "jira-sync-plan", "plan"):
        try:
            _sync_plan(view, scenario, week)
        finally:
            _end_jira_job()
        st.rerun()
    _show_jira_banner("plan")


def _refresh_plan_status(*, force: bool = False) -> None:
    keys = dict(st.session_state.get("jira_plan_keys") or {})
    if not keys or not _jira_write_allowed():
        return
    cached_at = float(st.session_state.get("jira_status_at") or 0)
    if (
        not force
        and isinstance(st.session_state.get("jira_plan_status"), dict)
        and time.time() - cached_at < 60
    ):
        return
    board = _jira_board()
    if board is None:
        return
    statuses: dict[str, str] = {}
    for task_id, key in keys.items():
        result = board.issue_status(str(key))
        if not result.get("ok"):
            st.session_state.jira_status_error = True
            return
        statuses[str(task_id)] = str(result.get("status") or "")
    st.session_state.jira_plan_status = statuses
    st.session_state.jira_status_error = False
    st.session_state.jira_status_at = time.time()


def _story_plan(view: dict, scenario: dict, week: int):
    with checkout(_SRC):
        from invalid_agent.nodes.planner import build_plan, build_risks

    story_week = int(view.get("story_week") or week)
    top = {
        "cause": str(view.get("cause") or "no_single_cause"),
        "level": str(view.get("level") or ""),
    }
    return build_plan(scenario, top, story_week), build_risks(top, story_week)


def _gate_headline(view: dict, plan: dict, risks: list, week: int) -> str:
    """Week 4 follows the projected share. Earlier weeks keep the plan gate."""
    if not _part_shown(int(week), GUIDE_STEPS[int(week) - 1].id):
        return "Read the table, then press Show me. This page does not state the finding until then."
    with checkout(_SRC):
        from invalid_agent.artifacts.controls import go_no_go
        from invalid_agent.ui.chrome import plain_gate

    sentence = plain_gate(go_no_go(plan, risks, int(week)))
    flagged = [str(row.get("name") or "") for row in ((view.get("explore") or {}).get("flagged") or []) if row.get("name")]
    if int(week) == 1 and flagged:
        if len(flagged) == 1:
            names = flagged[0]
        elif len(flagged) == 2:
            names = f"{flagged[0]} and {flagged[1]}"
        else:
            names = ", ".join(flagged[:-1]) + f", and {flagged[-1]}"
        return f"{names} are over 1%. That is the week-1 finding, not a clearance to proceed."
    if int(week) in {2, 3}:
        with checkout(_SRC):
            from invalid_agent.ui.audit import show_me_fact

        _signature, body = show_me_fact(view, GUIDE_STEPS[int(week) - 1].id)
        return body
    if int(week) < 4:
        if not view.get("estimable"):
            if len(flagged) == 1:
                names = flagged[0]
            elif len(flagged) == 2:
                names = f"{flagged[0]} and {flagged[1]}"
            elif flagged:
                names = ", ".join(flagged[:-1]) + f", and {flagged[-1]}"
            else:
                names = "The companies"
            return f"{names} were over 1% in week 1. This page is still about those companies."
        return sentence
    rows = list(((view.get("explore") or {}).get("closeouts")) or [])
    if not rows or not all(row.get("under") for row in rows):
        if not view.get("estimable"):
            return "The cards on this page are the projection. This file does not include a lab-test result."
        return sentence
    shares = ", ".join(
        f"{row.get('company')} {float(row.get('projected') or 0) * 100:.2f}%" for row in rows
    )
    return (
        f"Proceed. The projected invalid share is under 1%: {shares}. "
        "The cards on this page are where those shares come from."
    )


def _render_week_gate(view: dict, scenario: dict, week: int, plan: dict | None, risks: list | None) -> None:
    del scenario
    story_week = int(view.get("story_week") or week)
    if plan is None or risks is None:
        st.caption("Read the table, then press Show me. This page does not state the finding until then.")
        return
    st.caption(_gate_headline(view, plan, risks, story_week))


def _render_guided(rows: list[tuple[Path, dict, str]], rules_only: bool) -> None:
    st.session_state._jira_banner_shown = False
    _fresh_gloss()
    by_id = {str(scenario.get("id")): (path, scenario) for path, scenario, _label in rows}
    scenario_path, scenario = by_id[st.session_state.scenario_id]
    week = int(st.session_state.story_week)
    _scroll_to_week(week)
    beat = int(st.session_state.beat)
    finished = bool(st.session_state.finished)
    try:
        view = _week_view(str(scenario_path), week, _VIEW_SCHEMA)
    except Exception as exc:
        _LOG.error("week view failed: %s", type(exc).__name__)
        st.error(
            "The public report table is not connected, so this case cannot load. "
            "Pick a practice case. This page does not show a connection string."
        )
        st.stop()

    if finished:
        rows = list(((view.get("explore") or {}).get("closeouts")) or [])
        if rows and all(row.get("under") for row in rows):
            outlook = "The projected invalid share falls under 1%."
        elif rows:
            outlook = "The projected invalid share does not fall under 1% for every company."
        else:
            outlook = "The week-4 cards carry the projected share."
        st.subheader("You finished the four weeks")
        st.markdown(
            "Week 1 named the companies over 1%. Week 2 named the causes that would bring them under. "
            "Week 3 checked those causes. Week 4 is the projection. "
            f"{outlook} Next, a person takes that recommendation to the lab. This page does not send it."
        )
        tickets = _open_tickets()
        if tickets:
            count = len(tickets)
            verb = "is" if count == 1 else "are"
            st.markdown(f"**Tickets on this page.** {count} {verb} still in the app.")
            for item in tickets:
                st.markdown(_say(f"- {_ticket_label(item)}"))
            if not st.session_state.get("jira_keys"):
                st.caption("None of these were sent to Jira.")
        finish_note = str(st.session_state.get("jira_notice") or "").strip()
        if finish_note:
            if "could not" in finish_note:
                st.warning(finish_note)
            else:
                st.success(finish_note)
        _render_talk(view, "done", week, rules_only)
        if st.button("Start over", key="start-over"):
            st.session_state.story_week = 1
            st.session_state.unlocked_week = 1
            st.session_state.beat = 0
            st.session_state.finished = False
            st.session_state.done_parts = []
            st.session_state.shown_parts = []
            st.session_state.open_items = []
            st.session_state.ask_cache = {}
            st.session_state.insight_serial = 0
            st.session_state.flag_serial = 0
            st.session_state.last_reply = None
            st.session_state.stratum_for_week = None
            st.session_state.deck_bytes = None
            st.session_state.deck_error = False
            st.session_state._scroll_week = None
            _clear_jira_notice()
            st.rerun()
        if _jira_configured():
            board = _jira_board_href()
            if board:
                st.link_button("Open the practice Jira board", board)
        _nav(week, beat, True, view)
        return

    step = GUIDE_STEPS[week - 1]
    _drop_stale_notice(week)
    with checkout(_SRC):
        from invalid_agent.ui.chrome import week_intro

    st.progress(week / 4)
    st.subheader(f"{progress_label(week, 0)} — {step.title}")
    st.markdown(week_intro(step.id))
    st.markdown(plain_case_label(str(scenario.get("title") or "")))
    plan, risks = (None, None)
    if _part_shown(week, step.id):
        plan, risks = _story_plan(view, scenario, week)
    _render_week_gate(view, scenario, week, plan, risks)
    _render_carried(week)
    _render_action_items(view, week, step.id)
    _render_audit(view, step.id, scenario, week)
    _render_talk(view, step.id, week, rules_only)
    _render_insights(week)
    _render_plan_sync(view, scenario, week, plan)
    _render_jira_activity()
    _nav(week, beat, False, view)


def main() -> None:
    with checkout(_SRC):
        from invalid_agent.config import load_dotenv
    load_dotenv()
    _apply_streamlit_secrets()
    settings = load_settings()
    public = settings.data_backend == "openfda"
    _page_chrome(PUBLIC_BANNER if public else PRACTICE_BANNER)

    files = _scenarios(public)
    if not files:
        st.error("No case files were found.")
        st.stop()
    rows = []
    for path in files:
        scenario = load_scenario(path)
        rows.append((path, scenario, f"{scenario.get('id')} — {scenario.get('title', '')}"))
    _init_state([str(scenario.get("id")) for _path, scenario, _label in rows])
    rules_only = bool(settings.rules_only)
    try:
        selected = _selected_ticket()
        if selected:
            _render_ticket(selected, rows)
        else:
            _render_guided(rows, rules_only)
    finally:
        # A finished or aborted run must not leave the buttons stuck.
        st.session_state.jira_busy = ""
        st.session_state.jira_running = ""
        # Lazy imports during the page run have to be stamped too, or the next
        # rerun treats them as leftovers from the previous release and reloads.
        note_imports()


if __name__ == "__main__":
    main()
