"""Page 6 - Flight Comparison."""

import html

import pandas as pd
import streamlit as st

from components.state import analysis_for, flight_label, theme, tr
from components.ui import PLOTLY_CONFIG, page_header, show_df
from core import charts
from core.anomalies import CATEGORIES
from core.comparison import aligned_series, comparison_table
from core.reporting import to_csv_bytes

t = tr()
page_header(t("cmp.title"), t("cmp.subtitle"))
flights = st.session_state.flights
if len(flights) < 2:
    st.info(t("cmp.need_two"))
    st.page_link("views/upload.py", label=t("nav.upload"), icon=":material/upload_file:")
    st.stop()

ids = list(flights)
c1, c2 = st.columns(2)
labels = {i: flight_label(i) for i in ids}  # resolved now, not in the widget callback
fa = c1.selectbox(t("cmp.flight_a"), ids, index=0, format_func=labels.__getitem__)
fb = c2.selectbox(t("cmp.flight_b"), ids, index=1, format_func=labels.__getitem__)
if fa == fb:
    st.warning(t("cmp.same"))
    st.stop()
st.warning(t("cmp.caveat"))

with st.spinner(t("common.analyzing")):
    A, B = analysis_for(fa), analysis_for(fb)
na, nb = A.flight.name, B.flight.name
# chart trace names: Plotly renders a subset of HTML in legends, so escape file-derived names
ca, cb = html.escape(na), html.escape(nb)
if A.flight.is_synthetic or B.flight.is_synthetic:
    st.caption("🧪 " + t("cmp.synthetic_note"))

tab = comparison_table(A, B)
tab_disp = tab.copy()
tab_disp["metric"] = tab_disp["metric"].map(lambda k: t(f"cmp.m_{k}"))
tab_disp = tab_disp.rename(columns={"metric": t("cmp.metric"), "unit": t("col.unit"), "a": f"A: {na}",
                                    "b": f"B: {nb}", "diff_b_minus_a": t("cmp.diff")})
show_df(tab_disp, digits=2, height=38 * (len(tab_disp) + 1) + 4)
st.caption(t("cmp.na_note"))

th = theme()
st.subheader(t("cmp.charts"))
for sig, unit in (("alt_rel_m", "m"), ("speed_h_mps", "m/s"), ("remaining_pct", "%"), ("voltage_v", "V")):
    if A.flight.has(sig) or B.flight.has(sig):
        fig = charts.comparison_overlay([(f"A: {ca}", aligned_series(A, sig)), (f"B: {cb}", aligned_series(B, sig))],
                                        sig, th, unit, title=t(f"sig.{sig}"))
        st.plotly_chart(fig, width="stretch", config=PLOTLY_CONFIG)

g1, g2 = st.columns(2)
axes = ["accel_x", "accel_y", "accel_z"]


def axis_std(a, ax):
    s = a.accel_stats
    r = s[s["signal"] == ax] if not s.empty else s
    return float(r["std"].iloc[0]) if len(r) else None


g1.plotly_chart(charts.grouped_bars([t(f"sig.{x}") for x in axes],
                                    {f"A: {ca}": [axis_std(A, x) for x in axes],
                                     f"B: {cb}": [axis_std(B, x) for x in axes]}, th, "m/s²",
                                    title=t("cmp.vib_std")), width="stretch", config=PLOTLY_CONFIG)
g1.caption(t("cmp.std_note"))


def cat_counts(a):
    df = a.detection.frame()
    return [int((df["category"] == c).sum()) if len(df) else 0 for c in CATEGORIES]


g2.plotly_chart(charts.grouped_bars([t(f"cat_{c}") for c in CATEGORIES],
                                    {f"A: {ca}": cat_counts(A), f"B: {cb}": cat_counts(B)}, th, t("cmp.count"),
                                    title=t("cmp.findings")), width="stretch", config=PLOTLY_CONFIG)
st.download_button(t("cmp.export"), to_csv_bytes(tab.assign(flight_a=na, flight_b=nb)),
                   file_name=f"comparison_{na}_vs_{nb}.csv", mime="text/csv", icon=":material/download:")
st.caption(t("cmp.no_safety"))
