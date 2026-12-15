"""DroneLog Analyzer - Streamlit entry point.

Run locally:  streamlit run app.py --server.port 8502 --server.address 127.0.0.1
(or double-click Start_DroneLog_Analyzer.bat on Windows).
"""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from core.i18n import LANGUAGES, Translator  # light: JSON only

ROOT = Path(__file__).resolve().parent

st.set_page_config(page_title="DroneLog Analyzer", page_icon=str(ROOT / "assets" / "icon.svg"),
                   layout="wide", initial_sidebar_state="auto")  # auto: collapsed on phones

CSS = """
<style>
.block-container {padding-top: 2.2rem; max-width: 1400px;}
.dla-title {font-size: 1.85rem; font-weight: 700; letter-spacing: -0.01em; margin-bottom: 0.1rem;}
.dla-sub {opacity: 0.72; margin-bottom: 1.0rem; font-size: 0.98rem;}
[data-testid="stMetric"] {padding: 0.65rem 0.85rem;}
[data-testid="stMetricLabel"] p {font-size: 0.82rem; opacity: 0.85;}
[data-testid="stMetricValue"] {font-size: 1.45rem; font-variant-numeric: tabular-nums;}
.dla-card {border: 1px solid rgba(148,163,184,0.25); border-radius: 0.6rem; padding: 0.8rem 1rem; margin-bottom: 0.6rem;}
.dla-pill {display:inline-block; padding: 1px 9px; border-radius: 999px; font-size: 0.76rem; font-weight: 600;
           margin-right: 6px; border: 1px solid currentColor;}
.dla-rec {color: #ef4444;} .dla-stat {color: #f59e0b;} .dla-dq {color: #14b8a6;} .dla-ml {color: #3b82f6;}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)

# The first session after a server start imports pandas/SciPy/scikit-learn (~10 s on a cold
# disk). Show a notice before those imports so the page is never an empty skeleton.
_boot = st.empty()
if "flights" not in st.session_state:
    _q = st.query_params.get("lang")
    _boot.info("⏳ " + Translator(st.session_state.get("lang", _q if _q in LANGUAGES else "en"))("app.loading"))

from components.state import active_flight, flight_label, init_state, tr  # noqa: E402  (heavy imports)

init_state()
_boot.empty()
t = tr()

st.logo(str(ROOT / "assets" / "logo.svg"), size="large", icon_image=str(ROOT / "assets" / "icon.svg"))

with st.sidebar:
    langs = list(LANGUAGES)
    st.selectbox("🌐 " + t("sidebar.language"), langs,
                 format_func=lambda k: LANGUAGES[k], key="lang")
    t = tr()
    flights = st.session_state.flights
    if flights:
        ids = list(flights)
        fid, _ = active_flight()
        if fid not in ids:
            st.session_state.active = ids[0]
        # Options are unique display labels; the widget key differs from the stored id so
        # pages may change the active flight after the sidebar has been drawn.
        label_of: dict[str, str] = {}
        for i in ids:
            lab = flight_label(i)
            label_of[i] = lab if lab not in label_of.values() else f"{lab} [{i[-6:]}]"
        id_of = {v: k for k, v in label_of.items()}
        st.session_state.active_select = label_of[st.session_state.active]

        def _on_select() -> None:
            st.session_state.active = id_of[st.session_state.active_select]

        st.selectbox(t("sidebar.active_flight"), list(id_of), key="active_select", on_change=_on_select)
    st.caption(t("sidebar.privacy"))
    st.caption(t("sidebar.theme_hint"))

pages = {
    t("nav.section_analysis"): [
        st.Page("views/overview.py", title=t("nav.overview"), icon=":material/dashboard:", default=True,
                url_path="overview"),
        st.Page("views/upload.py", title=t("nav.upload"), icon=":material/upload_file:", url_path="upload"),
        st.Page("views/telemetry.py", title=t("nav.telemetry"), icon=":material/monitoring:", url_path="telemetry"),
        st.Page("views/battery.py", title=t("nav.battery"), icon=":material/battery_charging_full:",
                url_path="battery"),
        st.Page("views/anomalies.py", title=t("nav.anomalies"), icon=":material/troubleshoot:",
                url_path="anomalies"),
        st.Page("views/comparison.py", title=t("nav.comparison"), icon=":material/compare_arrows:",
                url_path="comparison"),
        st.Page("views/report.py", title=t("nav.report"), icon=":material/description:", url_path="report"),
    ],
}
nav = st.navigation(pages, position="sidebar", expanded=True)
nav.run()

st.divider()
st.caption(f"DroneLog Analyzer · {t('app.tagline')} · {t('common.disclaimer')}")
