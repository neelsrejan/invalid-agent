"""Reusable page chrome for a non-technical reader.

Copy this module into another investigation page. It has no Streamlit import.
The filled button is the one next step. Outlined keys are the Jira actions.
Colors match `.streamlit/config.toml`.
"""

from __future__ import annotations

# White on #0B3A5B is about 10:1. #1C2830 on #F7F5F2 is about 14:1. Both clear WCAG AA.
BANNER_BG = "#0B3A5B"
BANNER_FG = "#FFFFFF"
PAGE_BG = "#F7F5F2"
INK = "#1C2830"
ACCENT = "#0B3A5B"

OUTLINED_KEYS = (
    "jira-sync-plan",
    "jira-file-all",
    "jira-resolve",
    "jira-sync-drafts",
    "jira-sync-findings",
)
OUTLINED_PREFIXES = ("jira-file-", "jira-ticket-")

SANDBOX_CAPTION = (
    "Tickets sync to a live Jira sandbox. "
    "Tickets opened by a visitor are cleared weekly. "
    "This is a practice file, not a medical decision."
)

WEEK_INTRO = {
    "eda": (
        "This week asks which companies are over the 1% line. "
        "Read the table, then use the button at the bottom to continue."
    ),
    "pareto": (
        "This week asks which problem types make up the extra complaints. "
        "The largest types are listed first."
    ),
    "responses": (
        "This week shows what each company would say, and which part of the work they point at. "
        "The notes are simulated. They were not sent."
    ),
    "closeout": (
        "This week asks whether the plan would bring complaints back under 1%, "
        "and closes the practice tickets."
    ),
}


def week_intro(step_id: str) -> str:
    return WEEK_INTRO.get(step_id, "Read this page, then use the button at the bottom to continue.")


def progress_caption(week: int, step_title: str) -> str:
    """Unused by the guided page. The week title is the only heading."""
    return f"Week {int(week)} of 4. This step: {step_title}."


def plain_gate(sentence: str) -> str:
    """Replace an internal risk id with a sentence a recruiter can read."""
    if sentence.startswith("Hold. R4"):
        return (
            "Hold. Lab tests passed, but complaints in the field did not fall, "
            "and that gap is still growing."
        )
    return sentence


def accent_css() -> str:
    selectors = ",\n".join(
        [f'div[class*="st-key-{key}"] button' for key in OUTLINED_KEYS]
        + [f'div[class*="st-key-{prefix}"] button' for prefix in OUTLINED_PREFIXES]
    )
    return f"""
<style>
{selectors} {{
  border: 2px solid {ACCENT} !important;
  color: {ACCENT} !important;
  background: #FFFFFF !important;
  font-weight: 650 !important;
}}
.block-container {{
  padding-top: 1.2rem !important;
  padding-bottom: 6rem !important;
  max-width: 980px;
}}
[data-testid="stCaptionContainer"],
[data-testid="stCaptionContainer"] p,
[data-testid="stCaptionContainer"] span,
[data-testid="stCaptionContainer"] div,
.stCaption, .stCaption p, .stCaption span {{
  color: {INK} !important;
  font-size: 1rem !important;
  line-height: 1.5 !important;
  opacity: 1 !important;
}}
</style>
"""
