"""Plotly figure builders shared by the Streamlit pages and the HTML report.

Colour roles (validated with the dataviz palette checker, all-pairs, both modes):
categorical slots 1-3 = blue / orange / aqua. Status colours (amber warning, red
recorded error) are reserved and always paired with a text label.
Charts never use two y-axes; different units go into stacked subplots.
"""

from __future__ import annotations

import html

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from .telemetry import SIGNALS, WARNING_LEVEL, FlightLog

THEMES = {
    "dark": {"bg": "#0f172a", "paper": "#0f172a", "grid": "#1e293b", "axis": "#334155",
             "text": "#e2e8f0", "muted": "#94a3b8",
             "series": ["#338ced", "#e76624", "#00a888"],
             "warning": "#f59e0b", "critical": "#ef4444", "air": "rgba(51,140,237,0.08)",
             "threshold": "#f59e0b"},
    "light": {"bg": "#ffffff", "paper": "#ffffff", "grid": "#e2e8f0", "axis": "#cbd5e1",
              "text": "#0f172a", "muted": "#475569",
              "series": ["#257de0", "#f47230", "#00b894"],
              "warning": "#b45309", "critical": "#dc2626", "air": "rgba(37,125,224,0.07)",
              "threshold": "#b45309"},
}
MAX_POINTS = 6000  # per trace for display; statistics always use full data


def palette(theme: str) -> dict:
    return THEMES.get(theme, THEMES["dark"])


def decimate(t: np.ndarray, v: np.ndarray, max_points: int = MAX_POINTS) -> tuple[np.ndarray, np.ndarray, bool]:
    """Min/max bucket decimation for display only (keeps peaks visible)."""
    n = len(t)
    if n <= max_points:
        return t, v, False
    buckets = max_points // 2
    edges = np.linspace(0, n, buckets + 1).astype(int)
    idx = []
    for a, b in zip(edges[:-1], edges[1:]):
        if b <= a:
            continue
        seg = v[a:b]
        if np.isfinite(seg).any():
            i_min, i_max = a + int(np.nanargmin(seg)), a + int(np.nanargmax(seg))
            idx.extend(sorted({i_min, i_max}))
        else:
            idx.append(a)
    idx = np.asarray(idx)
    return t[idx], v[idx], True


def style(fig: go.Figure, theme: str, height: int = 420, title: str | None = None) -> go.Figure:
    p = palette(theme)
    fig.update_layout(
        template="plotly_dark" if theme == "dark" else "plotly_white",
        paper_bgcolor=p["paper"], plot_bgcolor=p["bg"], height=height,
        font=dict(family="Inter, Segoe UI, system-ui, sans-serif", size=12, color=p["text"]),
        margin=dict(l=60, r=20, t=50 if title else 24, b=40),
        hovermode="x unified", legend=dict(orientation="h", yanchor="bottom", y=1.01, x=0,
                                           bgcolor="rgba(0,0,0,0)"),
        title=dict(text=title, x=0, font=dict(size=14)) if title else None,
    )
    fig.update_xaxes(gridcolor=p["grid"], linecolor=p["axis"], zeroline=False, showspikes=True,
                     spikemode="across", spikethickness=1, spikecolor=p["muted"])
    fig.update_yaxes(gridcolor=p["grid"], linecolor=p["axis"], zeroline=False)
    return fig


def _line(t, v, name, color, legend=True, decimated_note=False) -> go.Scattergl:
    td, vd, dec = decimate(np.asarray(t, float), np.asarray(v, float))
    return go.Scattergl(x=td, y=vd, mode="lines", name=name + (" (display-decimated)" if dec and decimated_note else ""),
                        line=dict(color=color, width=2), showlegend=legend,
                        hovertemplate="%{y:.3f}<extra>" + name + "</extra>")


def _airborne_shapes(fig: go.Figure, intervals, theme: str, rows: int) -> None:
    p = palette(theme)
    for a, b in intervals:
        for r in range(1, rows + 1):
            fig.add_vrect(x0=a, x1=b, fillcolor=p["air"], line_width=0, layer="below", row=r, col=1)


def _message_lines(fig: go.Figure, flight: FlightLog, theme: str, rows: int, label: str) -> None:
    p = palette(theme)
    m = flight.messages
    if m is None or m.empty:
        return
    w = m[m["level"] <= WARNING_LEVEL]
    for r in w.itertuples():
        color = p["critical"] if r.level <= 3 else p["warning"]
        for row in range(1, rows + 1):
            fig.add_vline(x=r.t, line=dict(color=color, width=1, dash="dot"), row=row, col=1)
    if len(w):
        # invisible markers on the first row carry the hover text
        fig.add_trace(go.Scatter(x=w["t"], y=[None] * len(w), mode="markers", name=label,
                                 marker=dict(color=p["warning"], symbol="triangle-down", size=10),
                                 # log text is file content: escape it, Plotly renders HTML in hover labels
                                 text=(w["level_name"] + ": " + w["text"].astype(str)).map(html.escape),
                                 hovertemplate="%{text}<extra></extra>", showlegend=False), row=1, col=1)


def stacked_signals(flight: FlightLog, rows: list[list[str]], theme: str, *, labels: dict[str, str],
                    t_range: tuple[float, float] | None = None, airborne=None, messages_label: str = "",
                    height_per_row: int = 190, row_titles: list[str] | None = None) -> go.Figure:
    """One subplot per row; each row holds signals sharing one unit."""
    p = palette(theme)
    fig = make_subplots(rows=len(rows), cols=1, shared_xaxes=True, vertical_spacing=0.06,
                        subplot_titles=row_titles)
    for i, sigs in enumerate(rows, start=1):
        unit = ""
        for j, sig in enumerate(sigs):
            if not flight.has(sig):
                continue
            s = flight.series(sig)
            if t_range is not None:
                s = s[(s["t"] >= t_range[0]) & (s["t"] <= t_range[1])]
            unit = SIGNALS[sig].unit
            fig.add_trace(_line(s["t"].to_numpy(), s[sig].to_numpy(), labels.get(sig, sig),
                                p["series"][j % 3], legend=len(sigs) > 1), row=i, col=1)
        fig.update_yaxes(title_text=unit, row=i, col=1)
    fig.update_xaxes(title_text="t (s)", row=len(rows), col=1)
    if airborne is not None and airborne.intervals:
        _airborne_shapes(fig, airborne.intervals, theme, len(rows))
    if messages_label:
        _message_lines(fig, flight, theme, len(rows), messages_label)
    height = max(260, height_per_row * len(rows) + 60)
    fig = style(fig, theme, height=height + 40)
    # Legend below the time axis: above the plot it collides with the first subplot title when it
    # wraps on narrow (phone) screens. Offset is fixed in pixels: y is a fraction of the plot height.
    plot_h = height + 40 - 56 - 80
    fig.update_layout(margin=dict(t=56, b=80),  # t: room for the Plotly toolbar above the first title
                      legend=dict(orientation="h", yanchor="top", x=0, y=-52 / plot_h))
    return fig


def series_chart(df: pd.DataFrame, x: str, ys: list[tuple[str, str]], theme: str, *, y_title: str,
                 x_title: str = "t (s)", height: int = 320, hlines: list[tuple[float, str]] | None = None,
                 log_y: bool = False, title: str | None = None) -> go.Figure:
    """Generic multi-line chart; ys = [(column, legend name)]. hlines = [(value, label)]."""
    p = palette(theme)
    fig = go.Figure()
    for j, (col, name) in enumerate(ys):
        fig.add_trace(_line(df[x].to_numpy(), df[col].to_numpy(), name, p["series"][j % 3], legend=len(ys) > 1))
    for val, label in hlines or []:
        if val is not None and np.isfinite(val):
            fig.add_hline(y=val, line=dict(color=p["threshold"], width=1.5, dash="dash"),
                          annotation_text=label, annotation_position="top left",
                          annotation_font_color=p["text"])
    fig.update_xaxes(title_text=x_title)
    fig.update_yaxes(title_text=y_title, type="log" if log_y else "linear")
    return style(fig, theme, height=height, title=title)


def anomaly_timeline(anoms: pd.DataFrame, t_end: float, theme: str, labels: dict[str, str],
                     ground_truth: pd.DataFrame | None = None, gt_label: str = "Ground truth") -> go.Figure:
    """Gantt-like chart: one row per detector kind, bars = flagged intervals."""
    p = palette(theme)
    fig = go.Figure()
    cat_color = {"recorded": p["critical"], "data_quality": p["series"][2],
                 "statistical": p["warning"], "ml": p["series"][0]}
    kinds = list(dict.fromkeys(anoms["kind"])) if len(anoms) else []
    for cat in ("recorded", "data_quality", "statistical", "ml"):
        sub = anoms[anoms["category"] == cat] if len(anoms) else anoms
        if sub is None or sub.empty:
            continue
        fig.add_trace(go.Bar(
            x=(sub["t_end"] - sub["t_start"]).clip(lower=max(t_end, 1) / 400), base=sub["t_start"],
            y=[labels.get(k, k) for k in sub["kind"]], orientation="h", name=labels.get(f"cat_{cat}", cat),
            marker=dict(color=cat_color[cat], line=dict(width=0)),
            customdata=np.stack([sub["t_start"], sub["t_end"], sub["signal"].astype(str)], axis=1),
            hovertemplate="%{y}<br>%{customdata[0]:.1f}–%{customdata[1]:.1f} s<br>%{customdata[2]}<extra></extra>"))
    if ground_truth is not None and len(ground_truth):
        fig.add_trace(go.Bar(x=ground_truth["t_end"] - ground_truth["t_start"], base=ground_truth["t_start"],
                             y=[gt_label] * len(ground_truth), orientation="h", name=gt_label,
                             marker=dict(color=p["muted"], pattern=dict(shape="/")),
                             customdata=np.stack([ground_truth["kind"]], axis=1),
                             hovertemplate="%{customdata[0]}<br>%{base:.1f} s<extra></extra>"))
        kinds.append(gt_label)
    fig.update_layout(barmode="overlay", bargap=0.35)
    fig.update_xaxes(title_text="t (s)", range=[0, t_end])
    fig.update_layout(hovermode="closest")
    n_rows = len({labels.get(k, k) for k in kinds}) + 1
    return style(fig, theme, height=max(220, 46 * n_rows + 90))


def spectrum_chart(results: dict[str, object], theme: str, y_title: str) -> go.Figure:
    p = palette(theme)
    fig = go.Figure()
    for j, (name, res) in enumerate(results.items()):
        if not getattr(res, "ok", False):
            continue
        fig.add_trace(go.Scatter(x=res.freq, y=res.psd, mode="lines", name=name,
                                 line=dict(color=p["series"][j % 3], width=2),
                                 hovertemplate="%{x:.2f} Hz: %{y:.3g}<extra>" + name + "</extra>"))
    fig.update_xaxes(title_text="Frequency (Hz)")
    fig.update_yaxes(title_text=y_title, type="log")
    fig = style(fig, theme, height=360)
    fig.update_layout(hovermode="closest")
    return fig


def comparison_overlay(series: list[tuple[str, pd.DataFrame]], col: str, theme: str, y_title: str,
                       height: int = 300, title: str | None = None) -> go.Figure:
    p = palette(theme)
    fig = go.Figure()
    for j, (name, df) in enumerate(series):
        if df.empty:
            continue
        fig.add_trace(_line(df["t_rel"].to_numpy(), df[col].to_numpy(), name, p["series"][j % 3]))
    fig.update_xaxes(title_text="t from take-off (s)")
    fig.update_yaxes(title_text=y_title)
    return style(fig, theme, height=height, title=title)


def grouped_bars(categories: list[str], values: dict[str, list[float | None]], theme: str, y_title: str,
                 height: int = 300, title: str | None = None) -> go.Figure:
    p = palette(theme)
    fig = go.Figure()
    for j, (name, vals) in enumerate(values.items()):
        fig.add_trace(go.Bar(x=categories, y=vals, name=name, marker=dict(color=p["series"][j % 3]),
                             hovertemplate="%{x}: %{y:.3f}<extra>" + name + "</extra>"))
    fig.update_layout(barmode="group", bargap=0.3, bargroupgap=0.06, hovermode="closest")
    fig.update_yaxes(title_text=y_title)
    return style(fig, theme, height=height, title=title)
