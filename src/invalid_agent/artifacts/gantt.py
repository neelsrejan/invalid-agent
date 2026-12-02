"""4-week investigation Gantt.

HTML comes from plotly. The PNG is drawn with matplotlib so a machine
without kaleido (the usual case on a laptop and in CI) still gets a file
that can sit in the executive deck later.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd
import plotly.express as px

_OWNERS = {
    "PM": "#0B3A5B",
    "QA": "#1F7A8C",
    "R&D": "#3D5A40",
    "Manufacturing": "#8C5A2A",
    "Regulatory": "#5C4B51",
    "Customer Support": "#6B3A4A",
}


def _frame(plan: dict) -> pd.DataFrame:
    rows = []
    for task in plan["tasks"]:
        name = str(task["name"])
        if "5 Whys" in name and "asking why five times" not in name.casefold():
            name = name.replace("5 Whys", "5 Whys (asking why five times)")
        rows.append(
            {
                "task": f"{int(task['id'][1:])}. {name}" if str(task["id"]).startswith("T") and str(task["id"])[1:].isdigit() else name,
                "owner": task["owner"],
                "start": task["start"],
                "end": task["end"],
            }
        )
    frame = pd.DataFrame(rows)
    frame["start"] = pd.to_datetime(frame["start"])
    frame["end"] = pd.to_datetime(frame["end"])
    return frame


_STATUS_COLOR = {
    "done": "#1F7A8C",
    "in progress": "#0B3A5B",
    "to do": "#8AA0B2",
}


def dependency_figure(plan: dict):
    """Directed task graph. An edge runs from a predecessor to the task that waits on it."""
    import plotly.graph_objects as go

    tasks = list(plan.get("tasks") or [])
    figure = go.Figure()
    if not tasks:
        figure.update_layout(title="Dependencies")
        return figure
    deps = {str(task["id"]): [str(pred) for pred in (task.get("depends_on") or [])] for task in tasks}
    depth = {task_id: 0 for task_id in deps}
    for _guard in range(len(deps) + 1):
        changed = False
        for task_id, preds in deps.items():
            known = [depth[pred] for pred in preds if pred in depth]
            if not known:
                continue
            nxt = 1 + max(known)
            if nxt != depth[task_id]:
                depth[task_id] = nxt
                changed = True
        if not changed:
            break
    layers: dict[int, list[str]] = {}
    for task_id, level in depth.items():
        layers.setdefault(level, []).append(task_id)
    pos: dict[str, tuple[float, float]] = {}
    for level, members in layers.items():
        for index, task_id in enumerate(members):
            pos[task_id] = (float(level), index - (len(members) - 1) / 2)
    by_id = {str(task["id"]): task for task in tasks}
    for task_id, preds in deps.items():
        x1, y1 = pos[task_id]
        for pred in preds:
            if pred not in pos:
                continue
            x0, y0 = pos[pred]
            figure.add_trace(
                go.Scatter(
                    x=[x0, x1],
                    y=[y0, y1],
                    mode="lines",
                    line={"color": "#0B3A5B", "width": 2},
                    hoverinfo="skip",
                    showlegend=False,
                )
            )
    labels = []
    colors = []
    xs = []
    ys = []
    for task_id, (x_pos, y_pos) in pos.items():
        task = by_id[task_id]
        status = str(task.get("status") or "To Do")
        name = str(task.get("name") or task_id)
        xs.append(x_pos)
        ys.append(y_pos)
        labels.append(f"{task_id} {name}")
        colors.append(_STATUS_COLOR.get(status.casefold(), "#8AA0B2"))
    figure.add_trace(
        go.Scatter(
            x=xs,
            y=ys,
            mode="markers+text",
            text=labels,
            textposition="top center",
            marker={"size": 18, "color": colors, "line": {"color": "#0B3A5B", "width": 1}},
            hovertext=labels,
            hoverinfo="text",
            showlegend=False,
        )
    )
    figure.update_layout(
        title="Dependencies",
        paper_bgcolor="#F7F5F2",
        plot_bgcolor="#FFFFFF",
        xaxis={"visible": False},
        yaxis={"visible": False},
        margin={"l": 20, "r": 20, "t": 40, "b": 20},
        height=480,
    )
    return figure


def gantt_figure(plan: dict):
    """Plotly timeline of the investigation plan. The same figure is written to HTML."""
    frame = _frame(plan)
    title = "Investigation plan — simulation, not for clinical use"
    figure = px.timeline(
        frame,
        x_start="start",
        x_end="end",
        y="task",
        color="owner",
        color_discrete_map=_OWNERS,
        title=title,
    )
    figure.update_xaxes(tickformat="%b %d, %Y")
    figure.update_yaxes(autorange="reversed")
    figure.update_layout(margin={"l": 20, "r": 20, "t": 60, "b": 20}, height=max(360, 36 * len(frame)))
    return figure


def write_gantt(plan: dict, html_path: Path, png_path: Path) -> None:
    html_path.parent.mkdir(parents=True, exist_ok=True)
    figure = gantt_figure(plan)
    figure.write_html(str(html_path), include_plotlyjs="cdn")
    _write_png(_frame(plan), png_path, str(figure.layout.title.text))


def _write_png(frame: pd.DataFrame, path: Path, title: str) -> None:
    fig, ax = plt.subplots(figsize=(11, max(3.5, 0.42 * len(frame))))
    for index, row in frame.iloc[::-1].reset_index(drop=True).iterrows():
        start = mdates.date2num(row["start"])
        end = mdates.date2num(row["end"])
        width = max(end - start, 0.4)
        ax.barh(index, width, left=start, height=0.6, color=_OWNERS.get(row["owner"], "#0B3A5B"))
    labels = list(frame["task"].iloc[::-1])
    ax.set_yticks(range(len(labels)))
    ax.set_yticklabels(labels, fontsize=8)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
    ax.set_title(title, loc="left", fontsize=11)
    ax.grid(axis="x", linestyle=":", color="#C5CED6")
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)
