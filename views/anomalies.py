"""Page 5 - Anomaly Detection (rules + Isolation Forest), with synthetic ground-truth evaluation."""

import html

import pandas as pd
import streamlit as st

from components.state import analysis_for, theme, tr
from components.ui import PLOTLY_CONFIG, flight_badges, fmt, md_escape, page_header, require_flight, show_df
from core import charts
from core.anomalies import CATEGORIES, ML_FEATURES, DetectionConfig, per_event_detection
from core.explain import describe
from core.reporting import anomalies_export, to_csv_bytes

t = tr()
page_header(t("anom.title"), t("anom.subtitle"))
fid, flight = require_flight(t)
flight_badges(flight, t)
cfg: DetectionConfig = st.session_state.det_cfg

with st.expander(t("anom.settings"), icon=":material/tune:"):
    with st.form("det_cfg_form"):  # must not reuse the session-state key "det_cfg"
        st.markdown(f"**{t('anom.rules')}**")
        r1, r2, r3, r4 = st.columns(4)
        v_step = r1.number_input(t("anom.cfg_vstep"), 0.05, 10.0, cfg.voltage_min_step_v, 0.05)
        v_win = r1.number_input(t("anom.cfg_vwin"), 0.2, 10.0, cfg.voltage_window_s, 0.1)
        gap_f = r2.number_input(t("anom.cfg_gapf"), 2.0, 50.0, cfg.gap_factor, 0.5)
        gap_min = r2.number_input(t("anom.cfg_gapmin"), 0.05, 10.0, cfg.min_gap_s, 0.05)
        vib_f = r3.number_input(t("anom.cfg_vibf"), 1.2, 20.0, cfg.vib_factor, 0.1)
        alt_tol = r3.number_input(t("anom.cfg_alttol"), 0.2, 20.0, cfg.alt_rate_tolerance_mps, 0.1)
        rem_tol = r4.number_input(t("anom.cfg_remtol"), 0.5, 50.0, cfg.remaining_increase_pct, 0.5)
        st.markdown(f"**{t('anom.ml')}**")
        m1, m2, m3, m4 = st.columns(4)
        ml_on = m1.toggle(t("anom.cfg_ml_on"), cfg.ml_enabled)
        air_only = m1.toggle(t("anom.cfg_air"), cfg.ml_airborne_only)
        feats = m2.multiselect(t("anom.cfg_features"), list(ML_FEATURES), default=list(cfg.ml_features),
                               format_func=lambda f: t(f"feat.{f}"))
        cont = m3.slider(t("anom.cfg_cont"), 0.005, 0.2, cfg.ml_contamination, 0.005, format="%.3f")
        ntree = m3.select_slider(t("anom.cfg_trees"), [50, 100, 200, 400], value=cfg.ml_n_estimators)
        mwin = m4.select_slider(t("anom.cfg_mlwin"), [0.5, 1.0, 2.0, 5.0], value=cfg.ml_window_s)
        seed = m4.number_input(t("anom.cfg_seed"), 0, 2**31 - 1, cfg.ml_random_state, 1)
        c_apply, c_reset = st.columns(2)
        apply = c_apply.form_submit_button(t("anom.apply"), type="primary")
        reset = c_reset.form_submit_button(t("anom.reset"))
    if apply:
        st.session_state.det_cfg = DetectionConfig(
            voltage_window_s=v_win, voltage_min_step_v=v_step, gap_factor=gap_f, min_gap_s=gap_min,
            vib_factor=vib_f, alt_rate_tolerance_mps=alt_tol, remaining_increase_pct=rem_tol,
            ml_enabled=ml_on, ml_window_s=mwin, ml_features=tuple(feats) or cfg.ml_features,
            ml_contamination=cont, ml_n_estimators=ntree, ml_random_state=int(seed), ml_airborne_only=air_only)
        st.rerun()
    if reset:
        st.session_state.det_cfg = DetectionConfig()
        st.rerun()

with st.spinner(t("common.analyzing")):
    a = analysis_for(fid)
det = a.detection
adf = det.frame()

counts = {c: int((adf["category"] == c).sum()) if len(adf) else 0 for c in CATEGORIES}
cols = st.columns(4)
for col, c in zip(cols, CATEGORIES):
    col.metric(t(f"cat_{c}"), counts[c], help=t(f"cat_{c}_help"), border=True)
st.info(t("anom.distinction"))

kind_labels = {k: t(f"kind.{k}") for k in (adf["kind"].unique() if len(adf) else [])}
kind_labels.update({f"cat_{c}": t(f"cat_{c}") for c in CATEGORIES})
if len(adf) or flight.ground_truth is not None:
    st.plotly_chart(charts.anomaly_timeline(adf, flight.t_end, theme(), kind_labels, flight.ground_truth,
                                            t("anom.ground_truth")), width="stretch", config=PLOTLY_CONFIG)

st.subheader(t("anom.findings"))
if not len(adf):
    st.success(t("anom.none"))
else:
    f1, f2 = st.columns([3, 1])
    cats = f1.multiselect(t("anom.filter_cat"), list(CATEGORIES), default=list(CATEGORIES),
                          format_func=lambda c: t(f"cat_{c}"))
    max_show = f2.number_input(t("anom.max_show"), 5, 500, 40, 5)
    shown = [x for x in det.anomalies if x.category in cats]
    pill = {"recorded": "dla-rec", "statistical": "dla-stat", "data_quality": "dla-dq", "ml": "dla-ml"}
    for an in shown[: int(max_show)]:
        d = describe(an, t)
        head = f"{an.t_start:.1f}–{an.t_end:.1f} s · {d['kind']} · {md_escape(an.signal)}"
        with st.expander(head):
            st.markdown(f"<span class='dla-pill {pill[an.category]}'>{html.escape(d['category'])}</span>"
                        f"<span class='dla-pill'>{html.escape(d['method'])}</span>", unsafe_allow_html=True)
            g1, g2 = st.columns(2)
            g1.markdown(f"**{t('anom.time')}:** {an.t_start:.2f} – {an.t_end:.2f} s ({an.duration_s:.2f} s)  \n"
                        f"**{t('col.signal')}:** `{an.signal}`  \n"
                        f"**{t('anom.observed')}:** {fmt(an.observed, 3, an.unit)}")
            g2.markdown(f"**{t('anom.threshold')}:** {d['threshold']}")
            st.markdown(f"**{t('anom.evidence')}:** {md_escape(d['evidence'])}")
            st.markdown(f"**{t('anom.suggestion')}:** {d['suggestion']}")
            st.caption(f"{t('anom.limitation')}: {d['limitation']}")
    if len(shown) > max_show:
        st.caption(t("anom.more", n=len(shown) - int(max_show)))
    st.download_button(t("anom.export"), to_csv_bytes(anomalies_export(a, t)),
                       file_name=f"{flight.name}_anomalies.csv", mime="text/csv", icon=":material/download:")

st.subheader(t("anom.ml_section"))
info = det.ml_info
if info.get("status") == "ok" and not det.ml_windows.empty:
    w = det.ml_windows
    st.caption(t("anom.ml_info", used=info["windows_used"], total=info["windows_total"],
                 dropped=info["windows_dropped_missing"], scope=info.get("scope", ""),
                 feats=", ".join(t(f"feat.{f}") for f in info["features_used"]),
                 cont=info["contamination"], trees=info["n_estimators"], seed=info["random_state"]))
    fig = charts.series_chart(w.assign(t=(w["t_start"] + w["t_end"]) / 2), "t", [("score", t("anom.score"))],
                              theme(), y_title=t("anom.score"), height=280,
                              hlines=[(info.get("score_threshold"), t("anom.ml_cut"))])
    st.plotly_chart(fig, width="stretch", config=PLOTLY_CONFIG)
    st.caption(t("anom.ml_explain"))
    if info.get("features_unavailable"):
        st.caption(t("anom.ml_unavail", feats=", ".join(info["features_unavailable"])))
else:
    st.caption(t(f"anom.ml_status_{info.get('status', 'disabled')}"))

if a.evaluation is not None:
    st.subheader(t("eval.title"))
    st.warning(t("eval.caveat"))
    ev = a.evaluation.copy()
    ev["method"] = ev["method"].map(lambda m: t(f"eval.m_{m}"))
    show_df(ev, digits=3)
    st.markdown(f"**{t('eval.per_event')}**")
    pe = per_event_detection(det, flight.ground_truth)
    pe["detected_by_rules"] = pe["detected_by_rules"].map(lambda ks: ", ".join(t(f"kind.{k}") for k in ks) or "—")
    pe["detected_by_ml"] = pe["detected_by_ml"].map(lambda b: "✔" if b else "—")
    show_df(pe, digits=2)
    st.caption(t("eval.definitions"))
