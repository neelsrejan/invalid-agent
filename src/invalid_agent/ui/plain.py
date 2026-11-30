"""Plain-language helpers for the guided page.

High-school wording lives here. A jargon check can import the same rules
the page uses, so a new sentence cannot ship a bare technical term.
"""

from __future__ import annotations

import re

# A term may appear only when the same text also contains one of the glosses.
# An empty gloss tuple means the word is banned on the page.
JARGON_RULES: tuple[tuple[re.Pattern[str], tuple[str, ...]], ...] = (
    (re.compile(r"\bestimable\b", re.I), ("cannot measure", "we cannot measure")),
    (re.compile(r"\bparetos?\b", re.I), ("biggest problems first", "ranks the biggest")),
    (re.compile(r"\bstrata\b", re.I), ("groups in the file",)),
    (re.compile(r"\bstratum\b", re.I), ("one group", "one slice")),
    (re.compile(r"\bfidelity\b", re.I), ()),
    (re.compile(r"\bpooled\b", re.I), ("average across",)),
    (re.compile(r"\bcontrol charts?\b", re.I), ("weekly rate chart",)),
    (re.compile(r"\bwestern electric\b", re.I), ("far above the usual rate", "far from the usual rate")),
    (re.compile(r"\blift\b", re.I), ("times the share", "times higher", "how many times")),
    (re.compile(r"\bucl\b", re.I), ()),
    (re.compile(r"\blcl\b", re.I), ()),
    (re.compile(r"\bp-charts?\b", re.I), ("weekly rate chart",)),
    (re.compile(r"\bp charts?\b", re.I), ("weekly rate chart",)),
    (re.compile(r"\bopenfda\b", re.I), ("fda's public download", "public download", "public files")),
    (re.compile(r"\bdenominators?\b", re.I), ("bottom of the fraction", "every report", "every row")),
    (re.compile(r"\bdeterministic\b", re.I), ()),
    (re.compile(r"\bnarrative\b", re.I), ("written note",)),
    (re.compile(r"\bMAUDE\b", re.I), ("fda's public database of device problem reports",)),
    (re.compile(r"\bOOI\b", re.I), ("nucleic-acid", "nucleic acid")),
    (re.compile(r"\bJJE\b", re.I), ("chemistry analyzer",)),
    (re.compile(r"\bIVD\b", re.I), ("lab test",)),
    (re.compile(r"\bfishbones?\b", re.I), ("possible causes",)),
    (re.compile(r"\bcontainment\b", re.I), ("stopping the bad units",)),
    (re.compile(r"\bwilson\b", re.I), ("likely range",)),
)

# Inserted into the same sentence as the term. The phrase is one of the glosses above.
_INLINE: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bMAUDE\b", re.I), "the FDA's public database of device problem reports"),
    (re.compile(r"\bOOI\b", re.I), "machines that run many nucleic-acid tests at once"),
    (re.compile(r"\bJJE\b", re.I), "clinical chemistry analyzers"),
    (re.compile(r"\bopenFDA\b", re.I), "the FDA's public download"),
    (re.compile(r"\bestimable\b", re.I), "we cannot measure it from this file"),
    (re.compile(r"\bdenominator\b", re.I), "the bottom of the fraction"),
    (re.compile(r"\bstrata\b", re.I), "groups in the file"),
    (re.compile(r"\bstratum\b", re.I), "one group"),
    (re.compile(r"\bp-chart\b", re.I), "weekly rate chart"),
    (re.compile(r"\bp chart\b", re.I), "weekly rate chart"),
    (re.compile(r"\bcontrol chart\b", re.I), "weekly rate chart"),
    (re.compile(r"\bWestern Electric\b", re.I), "far from the usual rate"),
    (re.compile(r"\blift\b", re.I), "how many times higher"),
    (re.compile(r"\bPareto\b", re.I), "biggest problems first"),
    (re.compile(r"\bpooled\b", re.I), "average across weeks"),
    (re.compile(r"\bnarrative\b", re.I), "written note"),
    (re.compile(r"\bIVD\b", re.I), "a lab test run on a sample"),
    (re.compile(r"\b6M\b"), "six cause groups"),
    (re.compile(r"\bfishbone\b", re.I), "possible causes sorted into groups"),
    (re.compile(r"\b5 Whys\b", re.I), "asking why five times"),
    (re.compile(r"\bcontainment\b", re.I), "stopping the bad units"),
    (re.compile(r"\bWilson\b", re.I), "likely range"),
)

# Artifact prose is rewritten so the raw term is gone. The "what this is" line teaches it.
_SOFTEN: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bWilson(?:\s+95%\s*CI|\s+interval)?\b", re.I), "likely range"),
    (re.compile(r"\bp-charts?\b", re.I), "weekly rate charts"),
    (re.compile(r"\bp charts?\b", re.I), "weekly rate charts"),
    (re.compile(r"\bcontrol charts?\b", re.I), "weekly rate charts"),
    (re.compile(r"\bWestern Electric(?:\s+rules?)?\b", re.I), "the far-from-usual check"),
    (re.compile(r"\bParetos?\b", re.I), "the ranking of the biggest problems"),
    (re.compile(r"\bstrata\b", re.I), "groups"),
    (re.compile(r"\bstratum\b", re.I), "group"),
    (re.compile(r"\blift\b", re.I), "times-higher share"),
    (re.compile(r"\bdenominator\b", re.I), "count of all rows"),
    (re.compile(r"\bestimable\b", re.I), "measurable from this file"),
    (re.compile(r"\bpooled\b", re.I), "averaged"),
    (re.compile(r"\bnarrative\b", re.I), "written note"),
    (re.compile(r"\bopenFDA\b", re.I), "the FDA public download"),
    (re.compile(r"\bfishbones?\b", re.I), "cause diagram"),
    (re.compile(r"\bcontainment\b", re.I), "the stop on bad units"),
    (re.compile(r"\bfidelity\b", re.I), ""),
    (re.compile(r"\bdeterministic\b", re.I), ""),
    (re.compile(r"\bUCL\b", re.I), "high line"),
    (re.compile(r"\bLCL\b", re.I), "low line"),
    (re.compile(r"\bMAUDE\b", re.I), "the FDA public database of device problem reports"),
    (re.compile(r"\bOOI\b", re.I), "machines that run many nucleic-acid tests at once"),
    (re.compile(r"\bJJE\b", re.I), "clinical chemistry analyzers"),
    (re.compile(r"\bRAG\b", re.I), "status color"),
    (re.compile(r"\bDMAIC\b", re.I), "the problem-solving steps"),
    (re.compile(r"\bCAPA\b", re.I), "the corrective-action record"),
    (re.compile(r"\bIVD\b", re.I), "a lab test"),
)

CODE_PLAIN: dict[str, str] = {
    "INV-NOR": "no usable result (INV-NOR)",
    "INV-MECH": "a mechanical problem (INV-MECH)",
    "INV-SW": "a software abort (INV-SW)",
    "INV-CAL": "a calibration problem (INV-CAL)",
    "INV-USR": "someone used it the wrong way (INV-USR)",
    "INV-IC": "an internal-control failure (INV-IC)",
    "INV-EXT": "an extraction failure (INV-EXT)",
    "INV-INH": "a blocked reaction (INV-INH)",
    "INV-HEM": "a sample-quality flag (INV-HEM)",
    "INV-VOL": "not enough sample (INV-VOL)",
    "INV-TMP": "a temperature flag (INV-TMP)",
    "UNSPECIFIED": "an unlabeled problem",
    "NOT_INVALID": "not an invalid type",
}

CAUSE_PLAIN: dict[str, str] = {
    "bad_reagent_lot": "a bad reagent lot",
    "drifting_instrument": "an instrument that is drifting",
    "site_temperature": "the temperature at a site",
    "software_version": "a software version",
    "preanalytical_hemolysis": "a sample-quality problem",
    "user_process_error": "how people ran the test",
    "reported_manufacturer": "the company that made the device",
    "reported_brand": "the brand name",
    "no_single_cause": "no single cause",
}

PUBLIC_BANNER = (
    "These rows are from MAUDE, the FDA's public database of device problem reports. "
    "They come from the FDA's public download of device reports (openFDA). "
    "The file contains only problem reports. "
    "Not for clinical use. Not a medical device."
)

PRACTICE_BANNER = (
    "This run uses practice cases because the public report table is not connected. "
    "The rows are simulated test runs, not a real hospital. "
    "Not for clinical use. Not a medical device."
)

CASE_GLOSSARY = (
    "MAUDE is the FDA's public database of device problem reports. "
    "OOI means machines that run many nucleic-acid tests at once. "
    "JJE means clinical chemistry analyzers, the machines that measure chemicals in blood."
)


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", str(text or "").strip())
    return [part for part in parts if part.strip()]


def _readable(text: str) -> str:
    """Drop markdown marks so `_Narrative_` and `**Wilson**` still count as the word.

    An underscore inside an id such as ``openfda_ooi`` stays, so the id is not
    read as the word openfda.
    """
    cleaned = re.sub(r"[*`#]", " ", str(text or ""))
    return re.sub(r"(?<![A-Za-z0-9])_+|_+(?![A-Za-z0-9])", " ", cleaned)


def unexplained_jargon(text: str) -> list[str]:
    """Jargon in a sentence that does not explain itself.

    A gloss in one sentence does not excuse the same word in another sentence.
    Call this once per rendered element (a caption, a cell, a chart title).
    """
    found: list[str] = []
    chunks = _sentences(text) or [str(text or "")]
    for sentence in chunks:
        readable = _readable(sentence)
        lowered = readable.casefold()
        if re.fullmatch(r"what is [a-z0-9-]+\??", lowered.strip()):
            continue
        if re.fullmatch(r"\(fda product code [a-z]{3}\)", lowered.strip()):
            continue
        for pattern, glosses in JARGON_RULES:
            if pattern.search(readable) is None:
                continue
            if not glosses or not any(gloss in lowered for gloss in glosses):
                found.append(pattern.pattern)
    return list(dict.fromkeys(found))


def gloss_seen_for_banner(public: bool) -> set[str]:
    """Tokens the banner already explained, so the page does not explain them again."""
    if public:
        return {"MAUDE"}
    return set()


def gloss_tail(code: str) -> str:
    """Short meaning, without a leading article and without the code."""
    phrase = code_phrase(code)
    return re.sub(r"^(?:a|an|the)\s+", "", phrase, count=1, flags=re.I)


def code_gloss(code: str) -> str:
    """The code, then its meaning: ``INV-MECH (mechanical problem)``."""
    key = str(code or "").strip()
    tail = gloss_tail(key)
    if not key or not tail or tail.casefold() == key.casefold():
        return key or tail
    return f"{key} ({tail})"


def _meaning_keys() -> set[str]:
    found = set()
    for code in CODE_PLAIN:
        tail = gloss_tail(code)
        if tail and tail.casefold() != code.casefold():
            found.add(tail.casefold())
    return found


def _bare_meaning(text: str) -> str:
    return re.sub(r"^(?:a|an|the)\s+", "", str(text or "").strip(), count=1, flags=re.I)


def correct_code_labels(text: str) -> str:
    """Pair each cause code with its own meaning.

    The gloss follows the code: ``INV-USR (someone used it the wrong way)``.
    A wrong pairing is rewritten so the code wins. A parenthetical that is
    not a code meaning, such as ``(tied at 4)`` or ``(12%)``, is left alone.
    A title that already says the right meaning before the code stays.
    """
    meanings = _meaning_keys()

    def code_first(match: re.Match[str]) -> str:
        code = match.group(1).upper()
        inside = _bare_meaning(match.group(2)).casefold()
        if code not in CODE_PLAIN or inside not in meanings:
            return match.group(0)
        return code_gloss(code)

    updated = re.sub(r"\b(INV-[A-Z0-9]+)\s*\(([^)]*)\)", code_first, str(text or ""), flags=re.I)
    phrases = sorted(meanings, key=len, reverse=True)
    if not phrases:
        return updated

    def phrase_first(match: re.Match[str]) -> str:
        code = match.group(2).upper()
        phrase = _bare_meaning(match.group(1)).casefold()
        if code not in CODE_PLAIN or phrase not in meanings:
            return match.group(0)
        if phrase == gloss_tail(code).casefold():
            return match.group(0)
        return code_gloss(code)

    alternation = "|".join(re.escape(phrase) for phrase in phrases)
    return re.sub(
        rf"((?:a |an |the )?(?:{alternation}))\s*\(\s*(INV-[A-Z0-9]+)\s*\)",
        phrase_first,
        updated,
        flags=re.I,
    )


def code_note(code: str, note: str = "") -> str:
    """Code, gloss, and one extra note in a single parenthetical.

    ``INV-SW`` with ``tied at 4`` is ``INV-SW (software abort, tied at 4)``.
    """
    key = str(code or "").strip()
    tail = gloss_tail(key)
    extra = str(note or "").strip().strip("()")
    if tail and extra:
        return f"{key} ({tail}, {extra})"
    if tail:
        return f"{key} ({tail})"
    if extra:
        return f"{key} ({extra})"
    return key


def _gloss_already(text: str, code: str) -> bool:
    tail = gloss_tail(code)
    if not tail:
        return False
    if re.search(
        rf"\b{re.escape(code)}\s*\(\s*(?:a |an |the )?{re.escape(tail)}\b",
        text,
        flags=re.I,
    ):
        return True
    for article in ("", "a ", "an ", "the "):
        if re.search(
            rf"\b{re.escape(article + tail)}\s*\(\s*{re.escape(code)}\s*\)",
            text,
            flags=re.I,
        ):
            return True
    return False


def gloss_once(text: str, seen: set[str]) -> str:
    """Explain each cause code the first time it appears in this block.

    The gloss follows the code and does not replace it. ``seen`` tracks short
    names such as MAUDE across the page. A cause code is explained again in
    the next block. A tie count or a percent stays, and a meaning that is
    already next to the code is not repeated.
    """
    pieces = _sentences(correct_code_labels(text))
    if not pieces:
        return str(text or "")
    explained: set[str] = set()
    return " ".join(_gloss_once_piece(piece, seen, explained) for piece in pieces)


def _gloss_once_piece(sentence: str, seen: set[str], explained: set[str]) -> str:
    updated = sentence
    for code in CODE_PLAIN:
        if re.search(rf"\b{re.escape(code)}\b", updated) is None:
            continue
        if code in explained:
            continue
        tail = gloss_tail(code)
        if tail and not _gloss_already(updated, code):
            updated = re.sub(
                rf"\b{re.escape(code)}\b(?:\s*\(([^)]*)\))?",
                lambda match, code=code, tail=tail: (
                    f"{code} ({tail}, {match.group(1).strip()})"
                    if match.group(1)
                    else f"{code} ({tail})"
                ),
                updated,
                count=1,
            )
        explained.add(code)
    shorts = (
        ("MAUDE", "the FDA's public database of device problem reports"),
        ("OOI", "machines that run many nucleic-acid tests at once"),
        ("JJE", "clinical chemistry analyzers"),
        ("5 Whys", "asking why five times"),
        ("fishbone", "possible causes sorted into groups"),
    )
    for token, gloss in shorts:
        if re.search(rf"\b{re.escape(token)}\b", updated) is None:
            continue
        if token not in seen:
            if gloss.casefold() not in updated.casefold():
                updated = re.sub(
                    rf"\b{re.escape(token)}\b",
                    f"{token} ({gloss})",
                    updated,
                    count=1,
                )
            seen.add(token)
        else:
            updated = updated.replace(f"{token} ({gloss})", token)
            lowered_gloss = gloss[0].lower() + gloss[1:]
            updated = updated.replace(f"{token} ({lowered_gloss})", token)
    return updated


def with_gloss(text: str) -> str:
    """Put the explanation in the same sentence as the term."""
    cleaned = str(text or "").strip()
    if not cleaned:
        return ""
    return " ".join(_gloss_sentence(sentence) for sentence in _sentences(cleaned))


def _gloss_sentence(sentence: str) -> str:
    updated = sentence
    for pattern, insertion in _INLINE:
        if pattern.search(updated) is None:
            continue
        lowered = updated.casefold()
        if insertion.casefold() in lowered:
            continue
        updated = pattern.sub(lambda match: f"{match.group(0)} ({insertion})", updated, count=1)
    return updated


def soften(text: str) -> str:
    """Rewrite agent prose so a raw term is a plain phrase. Drops empty leftovers."""
    updated = _readable(text)
    for pattern, replacement in _SOFTEN:
        updated = pattern.sub(replacement, updated)
    for key, phrase in CAUSE_PLAIN.items():
        updated = re.sub(rf"\b{re.escape(key)}\b", phrase, updated)
    updated = updated.replace("6M", "six cause groups")
    updated = updated.replace("metric:", "count ")
    updated = updated.replace("injection:", "note ")
    updated = re.sub(r"[ \t]{2,}", " ", updated)
    updated = re.sub(r" +([.,;:])", r"\1", updated)
    return updated.strip()


_HIDDEN = re.compile(
    r"(://|api_key|traceback|/home/|/opt/|/agent/|/var/|connection string|\w+Error:)",
    re.I,
)


def safe_prose(text: str) -> str:
    """Prose that can be shown. Sentences that still fail the jargon check are left out."""
    cleaned = soften(text)
    kept = [
        sentence
        for sentence in _sentences(cleaned)
        if not unexplained_jargon(sentence) and _HIDDEN.search(sentence) is None
    ]
    return " ".join(kept).strip()


def plain_case_label(label: str) -> str:
    """Case menu text. Product codes and the public database are named in place."""
    text = str(label or "")
    text = re.sub(r"\bstrata\b", "groups in the file", text, flags=re.I)
    text = re.sub(r"\bstratum\b", "one group", text, flags=re.I)
    if re.search(r"\bMAUDE\b", text) and "public database of device problem reports" not in text:
        text = text.replace("MAUDE", "MAUDE (the FDA's public database of device problem reports)")
    if re.search(r"\bOOI\b", text) and "nucleic-acid" not in text.casefold():
        text = text.replace("OOI", "OOI (machines that run many nucleic-acid tests at once)")
    if re.search(r"\bJJE\b", text) and "chemistry analyzer" not in text.casefold():
        text = text.replace("JJE", "JJE (clinical chemistry analyzers)")
    return text


def format_percent(rate: float) -> str:
    """A percent a person can read. Tiny rates are not shown as 0.00%."""
    pct = float(rate) * 100.0
    if pct <= 0.0:
        return "0%"
    if pct < 0.01:
        return "under 0.01%"
    return f"{pct:.2f}%"


def code_plain(code: str) -> str:
    key = str(code or "").strip()
    if key in CODE_PLAIN:
        return CODE_PLAIN[key]
    if not key:
        return "an unlabeled problem"
    return f"type {key}"


def code_phrase(code: str) -> str:
    """Meaning of a code, taken from ``code_plain``, without the code repeated."""
    key = str(code or "").strip()
    plain = code_plain(key)
    suffix = f" ({key})"
    if key and plain.endswith(suffix):
        return plain[: -len(suffix)]
    return plain


def cause_plain(cause: str) -> str:
    key = str(cause or "no_single_cause")
    return CAUSE_PLAIN.get(key, key.replace("_", " "))
