"""Reusable Streamlit UI pieces (header, banners, metric grid, formatting)."""

from __future__ import annotations

import re

import numpy as np
import pandas as pd
import streamlit as st

from core.i18n import Translator
from core.telemetry import SIGNALS, FlightLog

PLOTLY_CONFIG = {"displaylogo": False, "scrollZoom": False,
                 "modeBarButtonsToRemove": ["lasso2d", "select2d"]}


_MD_SPECIAL = re.compile(r"([\\`*_{}\[\]()#+\-!|<>~$])")


def md_escape(text) -> str:
    """Escape Markdown/LaTeX control characters in text that comes from an uploaded file.

    st.markdown/st.caption/st.error render Markdown: without escaping, a crafted file name,
    CSV column or log message could render links, images (external requests) or formulas.
    """
    return _MD_SPECIAL.sub(r"\\\1", str(text))


def fmt(x, digits: int = 1, unit: str = "") -> str:
    if x is None:
        return "N/A"
    try:
        xf = float(x)
    except (TypeError, ValueError):
        return str(x)
    if not np.isfinite(xf):
        return "N/A"
    s = f"{xf:,.{digits}f}"
    return f"{s} {unit}".strip()


def page_header(title: str, subtitle: str = "") -> None:
    st.markdown(f"<div class='dla-title'>{title}</div>", unsafe_allow_html=True)
    if subtitle:
        st.markdown(f"<div class='dla-sub'>{subtitle}</div>", unsafe_allow_html=True)


def flight_badges(flight: FlightLog, tr: Translator) -> None:
    cols = st.columns([5, 2])
    with cols[0]:
        st.markdown(f"**{tr('common.active_flight')}:** {md_escape(flight.name)} · {flight.source_type.upper()}")
    with cols[1]:
        if flight.is_synthetic:
            st.badge(tr("common.synthetic_tag"), icon=":material/science:", color="orange")
        else:
            st.badge(tr("common.user_log_tag"), icon=":material/description:", color="blue")
    if flight.is_synthetic:
        st.caption("🧪 " + tr("common.synthetic_notice"))


def require_flight(tr: Translator):
    from components.state import active_flight
    fid, flight = active_flight()
    if flight is None:
        st.info(tr("common.no_flight"))
        st.page_link("views/upload.py", label=tr("nav.upload"), icon=":material/upload_file:")
        st.stop()
    return fid, flight


def metric_grid(items: list[tuple[str, str, str | None]], columns: int = 4) -> None:
    """items = [(label, value_text, help)]"""
    for i in range(0, len(items), columns):
        cols = st.columns(columns)
        for c, (label, value, help_) in zip(cols, items[i:i + columns]):
            c.metric(label, value, help=help_, border=True)


def signal_labels(tr: Translator) -> dict[str, str]:
    return {s: tr(f"sig.{s}") for s in SIGNALS}


def disclaimer(tr: Translator) -> None:
    st.caption("⚠️ " + tr("common.disclaimer"))


def show_df(df: pd.DataFrame, height: int | None = None, digits: int = 3) -> None:
    if df is None or df.empty:
        st.caption("—")
        return
    fmt_df = df.copy()
    cfg = {}
    for c in fmt_df.columns:
        if pd.api.types.is_float_dtype(fmt_df[c]):
            cfg[c] = st.column_config.NumberColumn(c, format=f"%.{digits}f")
    kwargs = {"hide_index": True, "column_config": cfg, "width": "stretch"}
    if height:
        kwargs["height"] = height
    st.dataframe(fmt_df, **kwargs)
