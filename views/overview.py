"""Page 1 - Flight Overview."""

import pandas as pd
import streamlit as st

from components.state import analysis_for, theme, tr
from components.ui import (PLOTLY_CONFIG, disclaimer, flight_badges, fmt, md_escape, metric_grid, page_header,
                           require_flight, show_df, signal_labels)
from core import charts
from core.flight_metrics import state_transitions

t = tr()
page_header(t("overview.title"), t("app.tagline"))
fid, flight = require_flight(t)
flight_badges(flight, t)

with st.spinner(t("common.analyzing")):
    a = analysis_for(fid)
m = a.metrics


def mv(key: str, digits: int = 1) -> str:
    return m[key].fmt(digits)


cov = a.coverage_pct()
items = [
    (t("metric.log_duration"), fmt(m["log_duration"].value / 60 if m["log_duration"].value else None, 2, "min"),
     m["log_duration"].note),
    (t("metric.airborne_duration"),
     fmt(m["airborne_duration"].value / 60 if m["airborne_duration"].value is not None else None, 2, "min"),
     m["airborne_duration"].note),
    (t("metric.max_altitude"), mv("max_altitude"), m["max_altitude"].note),
    (t("metric.avg_altitude"), mv("avg_altitude"), m["avg_altitude"].note),
    (t("metric.max_speed_h"), mv("max_speed_h"), None),
    (t("metric.avg_speed_h"), mv("avg_speed_h"), m["avg_speed_h"].note),
    (t("metric.battery_start"), mv("battery_start", 0), m["battery_start"].note),
    (t("metric.battery_end"), mv("battery_end", 0), m["battery_end"].note),
    (t("metric.energy"), mv("energy", 2), m["energy"].note),
    (t("metric.warnings"), mv("warnings"), m["warnings"].note),
    (t("metric.anomalies"), mv("anomalies"), m["anomalies"].note),
    (t("metric.coverage"), fmt(cov, 1, "%"), t("metric.coverage_help")),
]
metric_grid(items, columns=4)

if a.airborne.method == "altitude_threshold":
    st.warning(t("overview.airborne_estimated"))
elif a.airborne.method == "unavailable":
    st.info(t("overview.airborne_unavailable"))

st.subheader(t("overview.timeline"))
labels = signal_labels(t)
rows = [r for r in ([["alt_rel_m"], ["speed_h_mps", "speed_v_mps"], ["remaining_pct"], ["voltage_v"]]) if
        any(flight.has(s) for s in r)]
rows = [[s for s in r if flight.has(s)] for r in rows]
if rows:
    titles = [t(f"sig.{r[0]}") if len(r) == 1 else t("overview.speeds") for r in rows]
    fig = charts.stacked_signals(flight, rows, theme(), labels=labels, airborne=a.airborne,
                                 messages_label=t("common.warnings"), row_titles=titles, height_per_row=170)
    st.plotly_chart(fig, width="stretch", config=PLOTLY_CONFIG)
    st.caption(t("overview.timeline_caption"))
else:
    st.info(t("overview.no_timeline"))

c1, c2 = st.columns(2)
with c1:
    st.subheader(t("overview.quality"))
    q = a.quality[["stream", "samples", "rate_hz", "gaps", "gap_time_s", "coverage_pct", "missing_values_pct"]]
    show_df(q, digits=2)
with c2:
    st.subheader(t("overview.states"))
    show_df(state_transitions(flight), height=260, digits=2)

with st.expander(t("overview.available_signals")):
    avail = flight.available_signals()
    st.write(", ".join(f"`{s}`" for s in avail) or "—")
    from core.telemetry import SIGNALS
    missing = [s for s in SIGNALS if s not in avail]
    st.caption(t("overview.missing_signals") + ": " + (", ".join(missing) or "—"))
with st.expander(t("overview.field_map")):
    show_df(pd.DataFrame([vars(x) for x in flight.field_map]))
    if flight.preprocessing:
        st.markdown("\n".join(f"- {md_escape(n)}" for n in flight.preprocessing))
    if flight.metadata:
        show_df(pd.DataFrame({"key": list(flight.metadata), "value": list(flight.metadata.values())}))
disclaimer(t)
