"""Page 7 - Diagnostic Report (HTML) and CSV exports."""

import streamlit as st

from components.state import analysis_for, tr
from components.ui import flight_badges, page_header, require_flight, show_df
from core.reporting import anomalies_export, build_html_report, metrics_export, to_csv_bytes

t = tr()
page_header(t("report.page_title"), t("report.page_subtitle"))
fid, flight = require_flight(t)
flight_badges(flight, t)
a = analysis_for(fid)

st.warning(t("common.disclaimer"))
st.markdown(t("report.contents"))
inc_charts = st.toggle(t("report.include_charts"), value=True, help=t("report.include_charts_help"))

key = (fid, a.config.key(), st.session_state.lang, inc_charts)
if st.button(t("report.generate"), type="primary", icon=":material/summarize:"):
    with st.spinner(t("report.generating")):
        st.session_state.report_html = (key, build_html_report(a, t, include_charts=inc_charts).encode("utf-8"))
cached = st.session_state.get("report_html")
if cached and cached[0] == key:
    st.success(t("report.ready", kb=len(cached[1]) / 1024))
    st.download_button(t("report.download_html"), cached[1], file_name=f"{flight.name}_diagnostic_report.html",
                       mime="text/html", icon=":material/download:", type="primary")

st.subheader(t("report.csv_exports"))
c1, c2, c3 = st.columns(3)
c1.download_button(t("report.csv_metrics"), to_csv_bytes(metrics_export(a, t)),
                   file_name=f"{flight.name}_metrics.csv", mime="text/csv", icon=":material/download:")
c2.download_button(t("report.csv_anomalies"), to_csv_bytes(anomalies_export(a, t)),
                   file_name=f"{flight.name}_anomalies.csv", mime="text/csv", icon=":material/download:")
c3.download_button(t("report.csv_quality"), to_csv_bytes(a.quality), file_name=f"{flight.name}_data_quality.csv",
                   mime="text/csv", icon=":material/download:")
st.caption(t("report.csv_note"))

st.subheader(t("report.preview"))
show_df(metrics_export(a, t), digits=2)
