# UX review

Bar: a recruiter can read each week without the project vocabulary. One filled button moves the story. Jira actions are outlined.

| Issue | Fix | File |
|---|---|---|
| The week header used SPI and CPI, which a recruiter cannot read | Removed that caption from the page. The math stays in the controls module | `app/streamlit_app.py` |
| A week-note download sat next to the story and repeated the Jira review | Removed the download. The review still posts on the epic | `app/streamlit_app.py` |
| The week number was a heading with no sense of how far along the story is | A progress bar and a "Week N of 4" line sit above a one-sentence intro | `app/streamlit_app.py`, `src/invalid_agent/ui/chrome.py` |
| "Pareto of product problems" is jargon | The heading is "Which problems show up most" | `app/streamlit_app.py` |
| "Hold. R4 is trending up." names an internal risk id | The page says lab tests passed and field complaints did not fall | `src/invalid_agent/ui/chrome.py` |
| File, Sync, and Resolve looked like every other button | Those keys get a navy outline. Next stays the only filled button | `src/invalid_agent/ui/chrome.py` |
| The owner passcode competed with the story | It sits in an optional expander. A wrong passcode does not turn writes off | `app/streamlit_app.py` |
| The public caption said the demo was read-only | It now says tickets sync to a sandbox and visitor tickets are cleared weekly | `src/invalid_agent/ui/chrome.py` |

Theme tokens stay in `.streamlit/config.toml`. White on `#0B3A5B` and `#1C2830` on `#F7F5F2` both clear WCAG AA. `chrome.py` has no Streamlit import so another project can copy it.
