import re
from pathlib import Path

TRACE = Path("docs/ui/LOGIC_TRACE.md")
_COMMA = re.compile(r"`([A-Za-z_][\w.]*)(?:\(\))?`, `([\w./-]+\.(?:py|yaml|md|sql|toml|yml)):(\d+)`")
_CLASSIC = re.compile(r"`([A-Za-z_][\w.]*)(?:\(\))?` \(`([\w./-]+\.(?:py|yaml|md|sql|toml|yml)):(\d+)`\)")
_MAIN = re.compile(r'`if __name__ == "__main__"` \(`app/streamlit_app.py:(\d+)`\)')


def test_every_logic_trace_symbol_pin_lands_on_the_named_symbol():
    text = TRACE.read_text()
    refs = _COMMA.findall(text) + _CLASSIC.findall(text)
    assert refs
    stale = []
    for name, path, line in refs:
        lines = Path(path).read_text().splitlines()
        i = int(line) - 1
        if i < 0 or i >= len(lines) or name.split(".")[-1] not in lines[i]:
            stale.append((name, f"{path}:{line}"))
    assert not stale, stale
    match = _MAIN.search(text)
    assert match
    assert "if __name__" in Path("app/streamlit_app.py").read_text().splitlines()[int(match.group(1)) - 1]
