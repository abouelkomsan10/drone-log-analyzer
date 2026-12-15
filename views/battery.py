"""Page 4 - Battery Analysis."""

import streamlit as st

from components.state import analysis_for, theme, tr
from components.ui import (PLOTLY_CONFIG, flight_badges, fmt, md_escape, metric_grid, page_header, require_flight,
                           show_df, signal_labels)
from core import charts
from core.battery import power_series, remaining_increases, voltage_steps

t = tr()
page_header(t("battery.title"), t("battery.subtitle"))
fid, flight = require_flight(t)
flight_badges(flight, t)
a = analysis_for(fid)
b, e, cfg = a.battery, a.energy, a.config
th = theme()

if not any(flight.has(s) for s in ("voltage_v", "current_a", "remaining_pct")):
    st.info(t("battery.none"))
    st.stop()

metric_grid([
    (t("battery.vmin"), fmt(b["voltage_min"], 2, "V"), None),
    (t("battery.vrange"), f"{fmt(b['voltage_start'], 2)} → {fmt(b['voltage_end'], 2, 'V')}", t("battery.vrange_help")),
    (t("battery.imax"), fmt(b["current_max"], 1, "A"), None),
    (t("battery.pmax"), fmt(b["power_max"], 0, "W"), "P = V · I"),
    (t("metric.battery_start"), fmt(b["remaining_start"], 0, "%"), None),
    (t("metric.battery_end"), fmt(b["remaining_end"], 0, "%"), None),
    (t("battery.consumed"), fmt(b["remaining_consumed"], 1, "%"), t("battery.consumed_help")),
    (t("metric.energy"), fmt(e.energy_wh, 2, "Wh"), t("battery.energy_help")),
], columns=4)
c1, c2, c3 = st.columns(3)
c1.metric(t("metric.charge"), fmt(e.charge_mah, 0, "mAh"), help="Q = ∫ I dt", border=True)
c2.metric(t("battery.integrated"), fmt(e.integrated_s, 1, "s"), border=True)
c3.metric(t("battery.excluded"), fmt(e.excluded_gap_s, 1, "s"), help=t("battery.excluded_help"), border=True)
for n in e.notes:
    st.caption("ℹ️ " + md_escape(n))

labels = signal_labels(t)
p = power_series(flight)
rows = [[s] for s in ("voltage_v", "current_a", "remaining_pct") if flight.has(s)]
fig = charts.stacked_signals(flight, rows, th, labels=labels, airborne=a.airborne,
                             messages_label=t("common.warnings"), row_titles=[labels[r[0]] for r in rows],
                             height_per_row=180)
st.plotly_chart(fig, width="stretch", config=PLOTLY_CONFIG)
if len(p):
    st.plotly_chart(charts.series_chart(p, "t", [("power_w", t("battery.power"))], th, y_title="W", height=260,
                                        title=t("battery.power")), width="stretch", config=PLOTLY_CONFIG)

st.subheader(t("battery.checks"))
c1, c2 = st.columns(2)
with c1:
    st.markdown(f"**{t('kind.voltage_step')}**")
    vs = voltage_steps(flight, cfg.voltage_window_s, cfg.voltage_min_step_v, cfg.voltage_mad_k)
    st.caption(t("battery.vstep_rule", w=cfg.voltage_window_s, v=cfg.voltage_min_step_v, k=cfg.voltage_mad_k))
    show_df(vs, height=220)
with c2:
    st.markdown(f"**{t('kind.remaining_increase')}**")
    ri = remaining_increases(flight, cfg.remaining_increase_pct)
    st.caption(t("battery.rem_rule", tol=cfg.remaining_increase_pct))
    show_df(ri, height=220)
st.info(t("battery.method"))
st.warning(t("battery.no_soh"))
