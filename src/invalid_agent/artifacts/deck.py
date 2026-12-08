"""Eight-slide exec deck. Navy and teal. No model writes the numbers."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

from invalid_agent.metrics.coq import quality_cost
from invalid_agent.ui.plain import cause_plain, format_percent

NAVY = RGBColor(0x0B, 0x3A, 0x5B)
TEAL = RGBColor(0x1F, 0x7A, 0x8C)
INK = RGBColor(0x1C, 0x28, 0x30)
PAPER = RGBColor(0xF7, 0xF5, 0xF2)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
RED = RGBColor(0xB2, 0x3A, 0x48)

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)


def _box(slide, left, top, width, height, text, size=18, color=INK, bold=False, fill=None, align=PP_ALIGN.LEFT):
    shape = slide.shapes.add_textbox(left, top, width, height)
    if fill is not None:
        shape.fill.solid()
        shape.fill.fore_color.rgb = fill
        shape.line.fill.background()
    frame = shape.text_frame
    frame.word_wrap = True
    paragraph = frame.paragraphs[0]
    paragraph.alignment = align
    run = paragraph.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    run.font.name = "Calibri"
    return shape


def _blank(prs: Presentation):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = PAPER
    _box(slide, 0, 0, SLIDE_W, Inches(0.18), "", fill=NAVY)
    return slide


def _reports_only(facts: dict[str, Any]) -> bool:
    if "estimable" in facts:
        return not bool(facts["estimable"])
    return facts.get("spec_estimable") is False


def _shown_percent(facts: dict[str, Any], pct_key: str) -> str:
    return format_percent(float(facts[pct_key]) / 100.0)


def _chart_png(facts: dict[str, Any], path: Path) -> Path | None:
    chart = facts.get("chart") or {}
    points = chart.get("points") or []
    if not points:
        return None
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    xs = list(range(len(points)))
    rate = [point["p"] * 100 for point in points]
    ucl = [point["ucl"] * 100 for point in points]
    center = [chart["p_bar"] * 100 for _ in points]
    figure, axis = plt.subplots(figsize=(8.4, 3.2), dpi=120)
    reports = _reports_only(facts)
    axis.plot(xs, ucl, color="#B23A48", linestyle=":", label="High line")
    axis.plot(xs, center, color="#8AA0B2", linestyle="--", label="Average")
    series = "Share of reports" if reports else "Invalid %"
    axis.plot(xs, rate, color="#0B3A5B", marker="o", label=series)
    axis.set_ylabel("Share of reports (%)" if reports else "Invalid rate (%)")
    axis.set_title("Weekly share of reports" if reports else "Observed weekly invalid rate")
    axis.legend(frameon=False, fontsize=8)
    figure.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path)
    plt.close(figure)
    return path


def _quality_lines(facts: dict[str, Any]) -> list[str]:
    stored = facts.get("quality_lines") or []
    if stored:
        return [str(line) for line in stored]
    quality = quality_cost(
        runs=int(facts.get("n") or 0),
        invalids=int(facts.get("k") or 0),
        spec_rate=float(facts.get("spec_pct") or 0.0) / 100.0,
        held_runs=int(facts.get("held_runs") or 0),
        internal_per_invalid_usd=int(facts.get("unit") or 85),
        priced=not _reports_only(facts),
    )
    return list(quality.lines)


def slide_cards(facts: dict[str, Any]) -> list[dict[str, str]]:
    """One card per exec slide. The words match the deck this module writes."""
    banner = str(facts.get("banner") or "Simulation. Synthetic data. Not for clinical use. Not a medical device.")
    reports = _reports_only(facts)
    device = str(facts.get("device") or "")
    scenario_id = str(facts.get("scenario_id") or "")
    if reports:
        summary = (
            f"Share of reports {_shown_percent(facts, 'rate_pct')} "
            f"on {facts['k']} of {facts['n']} reports.\n"
            f"Likely range {_shown_percent(facts, 'ci_low_pct')} to {_shown_percent(facts, 'ci_high_pct')}.\n"
            "This file cannot measure the 2% promise. There is no spec line.\n"
            f"Call: {cause_plain(str(facts['cause']))} / {facts['level']} ({facts['category']}).\n"
            f"{facts['recommendation']}"
        )
        impact = (
            f"{facts['k']} invalids of {facts['n']} reports.\n"
            "This file counts problem reports. It does not price each invalid."
        )
        cause = (
            f"{cause_plain(str(facts['cause']))} / {facts['level']}.\n"
            f"Observed {_shown_percent(facts, 'rate_pct')}. Projected {_shown_percent(facts, 'after_pct')}.\n"
            f"{facts['label']}"
        )
        contain = (
            f"Watch {facts['level']}. Cost of invalids so far: ${facts['cost']}. "
            "Risk: a second group that also stood out would remain in the file."
            if facts["single"]
            else "Do not single out one group. No leading group stood out."
        )
    else:
        summary = (
            f"Observed invalid rate {facts['rate_pct']:.2f}% "
            f"on {facts['k']} of {facts['n']} runs.\n"
            f"Likely range {facts['ci_low_pct']:.2f}% to {facts['ci_high_pct']:.2f}%.\n"
            f"Spec is {facts['spec_pct']:.2f}% invalid "
            f"(promised validity {facts['promised_pct']:.2f}%).\n"
            f"Call: {facts['cause']} / {facts['level']} ({facts['category']}).\n"
            f"{facts['recommendation']}"
        )
        impact = (
            f"{facts['k']} invalids of {facts['n']} runs.\n"
            f"${facts['unit']} per invalid, from the scenario file.\n"
            f"Cost of invalids on this file: ${facts['cost']}.\n"
            "That product is computed. It is not a quote from a customer invoice."
        )
        cause = (
            f"{facts['cause']} / {facts['level']}.\n"
            f"Observed {facts['rate_pct']:.2f}%. Projected {facts['after_pct']:.2f}%.\n"
            f"{facts['label']}"
        )
        contain = (
            f"Contain {facts['level']}. Cost of invalids so far: ${facts['cost']}. "
            "Risk: a second stratum that also cleared the bar would remain in the field."
            if facts["single"]
            else "Do not contain a stratum. No leading stratum cleared the evidence bar."
        )
    option_b = (
        "Widen the pull before a field action. No second cost is estimated in this file. "
        "Risk: invalids continue while the team waits."
    )
    return [
        {"title": "Invalid Bot", "body": f"{device}\nWeek-4 recommendation for {scenario_id}\n{banner}"},
        {"title": "Executive summary", "body": summary},
        {"title": "Impact", "body": impact},
        {"title": "Quality cost", "body": "\n".join(_quality_lines(facts))},
        {"title": "Root cause and effectiveness", "body": cause},
        {"title": "Options", "body": f"Option A\n{contain}\n\nOption B\n{option_b}"},
        {"title": "Recommendation", "body": f"{facts['recommendation']}\n{facts['d7']}"},
        {
            "title": "The ask",
            "body": (
                "Approve the recommendation this week, or send the case back for the wider pull.\n"
                "Do not treat the projected rate as observed follow-up.\n"
                + banner
            ),
        },
    ]


def _headline(title: str, facts: dict[str, Any]) -> tuple[str, str]:
    """A large figure for the slide, plus an optional graphic. The card body stays underneath."""
    reports = _reports_only(facts)
    if title == "Executive summary":
        return _shown_percent(facts, "rate_pct"), _interval_bar(facts)
    if title == "Impact":
        unit = "reports" if reports else "runs"
        return str(int(facts.get("k") or 0)), f"of {int(facts.get('n') or 0)} {unit}"
    if title == "Quality cost":
        if reports:
            return "Not priced", ""
        return f"${int(facts.get('cost') or 0):,}", ""
    if title == "Root cause and effectiveness":
        if reports:
            return _shown_percent(facts, "rate_pct"), ""
        return f"{float(facts.get('rate_pct') or 0):.2f}%", ""
    if title == "Options":
        return "A / B", ""
    if title == "Recommendation":
        text = str(facts.get("recommendation") or "").strip()
        head = text.split(".")[0].strip() or "Recommendation"
        return head, ""
    if title == "The ask":
        return "Approve", ""
    return str(facts.get("device") or "Invalid Bot"), ""


def _interval_bar(facts: dict[str, Any]) -> str:
    low = float(facts.get("ci_low_pct") or 0)
    high = float(facts.get("ci_high_pct") or 0)
    rate = float(facts.get("rate_pct") or 0)
    span = high - low
    pos = 50.0 if span <= 0 else max(0.0, min(100.0, (rate - low) / span * 100.0))
    return (
        '<div style="position:relative;height:14px;margin:10px 0 6px;background:#E3E8EC;border-radius:7px;">'
        '<div style="position:absolute;inset:0;background:#1F7A8C;opacity:0.45;border-radius:7px;"></div>'
        f'<div style="position:absolute;left:{pos:.1f}%;top:-5px;width:4px;height:24px;'
        'background:#0B3A5B;transform:translateX(-2px);"></div>'
        "</div>"
        '<div style="display:flex;justify-content:space-between;font-size:0.85rem;color:#5C6B73;">'
        f"<span>{html.escape(_shown_percent(facts, 'ci_low_pct'))}</span>"
        f"<span>{html.escape(_shown_percent(facts, 'ci_high_pct'))}</span>"
        "</div>"
    )


def slide_html(card: dict[str, Any], index: int, total: int, facts: dict[str, Any]) -> str:
    """One 16:9 slide. The title, body, and numbers are the same card the deck writes."""
    title = str(card.get("title") or "")
    headline, graphic = _headline(title, facts)
    size = "1.5rem" if len(headline) > 28 else "clamp(2rem, 5vw, 3.6rem)"
    bullets = []
    for line in str(card.get("body") or "").splitlines():
        cleaned = line.strip()
        if not cleaned:
            continue
        bullets.append(
            '<li style="margin:0 0 4px;">' + html.escape(cleaned) + "</li>"
        )
    body = (
        '<ul style="margin:12px 0 0;padding-left:1.1rem;font-size:0.95rem;line-height:1.35;">'
        + "".join(bullets)
        + "</ul>"
    )
    if graphic.startswith("<"):
        caption = graphic
    elif graphic:
        caption = (
            '<div style="margin-top:6px;color:#5C6B73;font-size:1rem;">'
            + html.escape(graphic)
            + "</div>"
        )
    else:
        caption = ""
    return (
        '<div style="width:100%;max-width:960px;margin:0 auto;">'
        '<div style="position:relative;width:100%;padding-top:56.25%;">'
        '<div style="position:absolute;inset:0;display:flex;flex-direction:column;'
        'background:#F7F5F2;border:1px solid #0B3A5B;overflow:hidden;box-sizing:border-box;">'
        '<div style="background:#0B3A5B;color:#FFFFFF;padding:14px 28px;font-size:1.35rem;font-weight:700;">'
        + html.escape(title)
        + "</div>"
        '<div style="flex:1;padding:18px 32px 8px;color:#1C2830;overflow:auto;">'
        f'<div style="font-size:{size};font-weight:700;color:#0B3A5B;line-height:1.05;">'
        + html.escape(headline)
        + "</div>"
        + caption
        + body
        + "</div>"
        '<div style="background:#0B3A5B;color:#FFFFFF;padding:8px 28px;display:flex;'
        'justify-content:space-between;font-size:0.95rem;">'
        "<span>Invalid Bot</span>"
        f"<span>{int(index) + 1} / {int(total)}</span>"
        "</div></div></div></div>"
    )


def write_deck(path: Path, facts: dict[str, Any]) -> Path:
    """Write the exec deck. Slide text is the close-out facts, not a new estimate."""
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H
    prs.core_properties.title = f"Invalid Bot — {facts['scenario_id']}"
    banner = str(facts.get("banner") or "Simulation. Synthetic data. Not for clinical use. Not a medical device.")
    prs.core_properties.subject = banner[:255]

    title = _blank(prs)
    _box(title, Inches(0.6), Inches(1.4), Inches(12), Inches(1.2), "Invalid Bot", size=40, color=NAVY, bold=True)
    _box(
        title,
        Inches(0.6),
        Inches(2.7),
        Inches(12),
        Inches(1.2),
        f"{facts['device']}\nWeek-4 recommendation for {facts['scenario_id']}",
        size=22,
        color=INK,
    )
    _box(
        title,
        Inches(0.6),
        Inches(5.4),
        Inches(12),
        Inches(1.2),
        banner,
        size=16,
        color=WHITE,
        bold=True,
        fill=NAVY,
    )

    summary = _blank(prs)
    _box(summary, Inches(0.5), Inches(0.4), Inches(12), Inches(0.6), "Executive summary", size=28, color=NAVY, bold=True)
    reports = _reports_only(facts)
    if reports:
        summary_text = (
            f"Share of reports {_shown_percent(facts, 'rate_pct')} "
            f"on {facts['k']} of {facts['n']} reports.\n"
            f"Likely range {_shown_percent(facts, 'ci_low_pct')} to {_shown_percent(facts, 'ci_high_pct')}.\n"
            "This file cannot measure the 2% promise. There is no spec line.\n"
            f"Call: {cause_plain(str(facts['cause']))} / {facts['level']} ({facts['category']}).\n"
            f"{facts['recommendation']}"
        )
    else:
        summary_text = (
            f"Observed invalid rate {facts['rate_pct']:.2f}% "
            f"on {facts['k']} of {facts['n']} runs.\n"
            f"Likely range {facts['ci_low_pct']:.2f}% to {facts['ci_high_pct']:.2f}%.\n"
            f"Spec is {facts['spec_pct']:.2f}% invalid "
            f"(promised validity {facts['promised_pct']:.2f}%).\n"
            f"Call: {facts['cause']} / {facts['level']} ({facts['category']}).\n"
            f"{facts['recommendation']}"
        )
    _box(summary, Inches(0.5), Inches(1.4), Inches(12), Inches(4.5), summary_text, size=22)

    impact = _blank(prs)
    _box(impact, Inches(0.5), Inches(0.4), Inches(12), Inches(0.6), "Impact", size=28, color=NAVY, bold=True)
    if _reports_only(facts):
        impact_text = (
            f"{facts['k']} invalids of {facts['n']} reports.\n"
            "This file counts problem reports. It does not price each invalid."
        )
    else:
        impact_text = (
            f"{facts['k']} invalids of {facts['n']} runs.\n"
            f"${facts['unit']} per invalid, from the scenario file.\n"
            f"Cost of invalids on this file: ${facts['cost']}.\n"
            "That product is computed. It is not a quote from a customer invoice."
        )
    _box(
        impact,
        Inches(0.5),
        Inches(1.6),
        Inches(12),
        Inches(3.5),
        impact_text,
        size=24,
    )

    quality = _blank(prs)
    _box(quality, Inches(0.5), Inches(0.4), Inches(12), Inches(0.6), "Quality cost", size=28, color=NAVY, bold=True)
    _box(
        quality,
        Inches(0.5),
        Inches(1.2),
        Inches(12),
        Inches(5.6),
        "\n".join(_quality_lines(facts)),
        size=16,
    )

    cause = _blank(prs)
    _box(cause, Inches(0.5), Inches(0.35), Inches(12), Inches(0.5), "Root cause and effectiveness", size=28, color=NAVY, bold=True)
    _box(
        cause,
        Inches(0.5),
        Inches(1.0),
        Inches(12),
        Inches(1.3),
        (
            f"{cause_plain(str(facts['cause'])) if _reports_only(facts) else facts['cause']} / {facts['level']}.\n"
            + (
                f"Observed {_shown_percent(facts, 'rate_pct')}. Projected {_shown_percent(facts, 'after_pct')}.\n"
                if _reports_only(facts)
                else f"Observed {facts['rate_pct']:.2f}%. Projected {facts['after_pct']:.2f}%.\n"
            )
            + f"{facts['label']}"
        ),
        size=18,
    )
    image = _chart_png(facts, path.parent / "closeout_pchart.png")
    if image is not None:
        cause.shapes.add_picture(str(image), Inches(0.7), Inches(2.6), Inches(8.2), Inches(4.2))

    options = _blank(prs)
    _box(options, Inches(0.5), Inches(0.4), Inches(12), Inches(0.6), "Options", size=28, color=NAVY, bold=True)
    if _reports_only(facts):
        contain = (
            f"Watch {facts['level']}. Cost of invalids so far: ${facts['cost']}. "
            "Risk: a second group that also stood out would remain in the file."
            if facts["single"]
            else "Do not single out one group. No leading group stood out."
        )
    else:
        contain = (
            f"Contain {facts['level']}. Cost of invalids so far: ${facts['cost']}. "
            "Risk: a second stratum that also cleared the bar would remain in the field."
            if facts["single"]
            else "Do not contain a stratum. No leading stratum cleared the evidence bar."
        )
    _box(options, Inches(0.5), Inches(1.4), Inches(6), Inches(4.5), "Option A\n\n" + contain, size=18, fill=WHITE)
    _box(
        options,
        Inches(6.8),
        Inches(1.4),
        Inches(6),
        Inches(4.5),
        "Option B\n\nWiden the pull before a field action. No second cost is estimated in this file. "
        "Risk: invalids continue while the team waits.",
        size=18,
        fill=WHITE,
    )

    recommend = _blank(prs)
    _box(recommend, Inches(0.5), Inches(0.4), Inches(12), Inches(0.6), "Recommendation", size=28, color=TEAL, bold=True)
    _box(recommend, Inches(0.5), Inches(1.6), Inches(12), Inches(2.2), facts["recommendation"], size=26, color=NAVY, bold=True)
    _box(recommend, Inches(0.5), Inches(4.2), Inches(12), Inches(1.6), facts["d7"], size=18)

    ask = _blank(prs)
    _box(ask, Inches(0.5), Inches(0.4), Inches(12), Inches(0.6), "The ask", size=28, color=NAVY, bold=True)
    _box(
        ask,
        Inches(0.5),
        Inches(1.6),
        Inches(12),
        Inches(2.4),
        "Approve the recommendation this week, or send the case back for the wider pull.",
        size=26,
        color=NAVY,
        bold=True,
    )
    _box(
        ask,
        Inches(0.5),
        Inches(4.4),
        Inches(12),
        Inches(1.6),
        "Do not treat the projected rate as observed follow-up.\n" + banner,
        size=18,
        color=RED,
    )

    path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(path))
    return path
