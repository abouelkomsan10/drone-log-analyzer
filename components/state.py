"""Session state: language, theme, flight library and per-session analysis cache.

Privacy: uploaded flights and their analyses live only in ``st.session_state`` (one
browser session, memory only). Only the public SYNTHETIC demo flights use
``st.cache_resource``, which is shared across sessions.
"""

from __future__ import annotations

import streamlit as st

from core import anomalies as an
from core.analysis import FlightAnalysis, analyze
from core.demo import load_demo
from core.i18n import LANGUAGES, Translator
from core.telemetry import FlightLog

MAX_FLIGHTS = 4  # memory guard for the free cloud tier


def tr() -> Translator:
    lang = st.session_state.get("lang", "en")
    return Translator(lang)


def theme() -> str:
    try:
        t = st.context.theme.type
    except Exception:  # pragma: no cover - older Streamlit
        t = None
    return "light" if t == "light" else "dark"


def init_state() -> None:
    ss = st.session_state
    if "lang" not in ss:
        q = st.query_params.get("lang")
        ss.lang = q if q in LANGUAGES else "en"
    ss.setdefault("flights", {})
    ss.setdefault("active", None)
    ss.setdefault("analyses", {})
    ss.setdefault("det_cfg", an.DetectionConfig())
    if not ss.get("demo_loaded_once"):
        add_demo_flights()
        ss.demo_loaded_once = True


@st.cache_resource(show_spinner=False)
def _demo(key: str) -> FlightLog:
    return load_demo(key)


@st.cache_resource(show_spinner=False)
def _demo_analysis(key: str, cfg_key: str, _cfg: an.DetectionConfig) -> FlightAnalysis:
    return analyze(_demo(key), _cfg)


def add_demo_flights() -> None:
    for key in ("A", "B"):
        f = _demo(key)
        add_flight(f, demo_key=key, make_active=st.session_state.get("active") is None)


def add_flight(flight: FlightLog, demo_key: str | None = None, make_active: bool = True) -> str:
    ss = st.session_state
    fid = f"demo:{demo_key}" if demo_key else flight.log_id
    if fid not in ss.flights and len(ss.flights) >= MAX_FLIGHTS:
        # drop the oldest non-active flight to bound memory
        for old in list(ss.flights):
            if old != ss.active:
                remove_flight(old)
                break
    ss.flights[fid] = {"flight": flight, "demo_key": demo_key}
    if make_active:
        ss.active = fid
    return fid


def remove_flight(fid: str) -> None:
    ss = st.session_state
    ss.flights.pop(fid, None)
    for k in [k for k in ss.analyses if k[0] == fid]:
        ss.analyses.pop(k)
    if ss.active == fid:
        ss.active = next(iter(ss.flights), None)


def flight_label(fid: str) -> str:
    entry = st.session_state.flights[fid]
    f = entry["flight"]
    return ("🧪 " if f.is_synthetic else "📄 ") + f.name


def active_flight() -> tuple[str | None, FlightLog | None]:
    ss = st.session_state
    fid = ss.get("active")
    if fid and fid in ss.flights:
        return fid, ss.flights[fid]["flight"]
    return None, None


def analysis_for(fid: str) -> FlightAnalysis:
    ss = st.session_state
    cfg: an.DetectionConfig = ss.det_cfg
    entry = ss.flights[fid]
    if entry["demo_key"]:
        return _demo_analysis(entry["demo_key"], cfg.key(), cfg)
    key = (fid, cfg.key())
    if key not in ss.analyses:
        # keep only the latest analysis per flight (memory)
        for k in [k for k in ss.analyses if k[0] == fid]:
            ss.analyses.pop(k)
        ss.analyses[key] = analyze(entry["flight"], cfg)
    return ss.analyses[key]
