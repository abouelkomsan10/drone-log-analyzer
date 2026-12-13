"""Page 3 - Flight Telemetry: time series, signal/vibration analysis, states, data quality."""

import numpy as np
import pandas as pd
import streamlit as st

from components.state import analysis_for, theme, tr
from components.ui import (PLOTLY_CONFIG, flight_badges, fmt, page_header, require_flight, show_df,
                           signal_labels)
from core import charts
from core.flight_metrics import signal_stats, state_transitions
from core.reporting import telemetry_export, to_csv_bytes
from core.signal_analysis import AXES, STREAM_OF, UNIT_OF, axis_statistics, rolling_stats, welch_spectrum
from core.telemetry import SIGNALS, find_gaps

t = tr()
page_header(t("telemetry.title"), t("telemetry.subtitle"))
fid, flight = require_flight(t)
flight_badges(flight, t)
a = analysis_for(fid)
labels = signal_labels(t)
th = theme()

t_lo, t_hi = float(np.floor(flight.t_start)), float(np.ceil(flight.t_end))
t_range = st.slider(t("telemetry.time_range"), t_lo, t_hi, (t_lo, t_hi), step=0.5, format="%.1f s",
                    key=f"trange_{fid}")

tab_ts, tab_sig, tab_state, tab_q = st.tabs([t("telemetry.tab_series"), t("telemetry.tab_signal"),
                                             t("telemetry.tab_states"), t("telemetry.tab_quality")])

# ------------------------------------------------------------------ time series
with tab_ts:
    avail = [s for s in flight.available_signals() if s not in ("armed", "landed")]
    default = [s for s in ("alt_rel_m", "speed_h_mps", "speed_v_mps") if s in avail] or avail[:2]
    chosen = st.multiselect(t("telemetry.signals"), avail, default=default, format_func=lambda s: labels[s],
                            key=f"sigsel_{fid}")
    show_msgs = st.toggle(t("telemetry.show_warnings"), value=True)
    if chosen:
        groups: dict[str, list[str]] = {}
        for s in chosen:
            groups.setdefault(f"{SIGNALS[s].group}|{SIGNALS[s].unit}", []).append(s)
        rows = list(groups.values())
        titles = [", ".join(labels[s] for s in r) + f" [{SIGNALS[r[0]].unit}]" for r in rows]
        fig = charts.stacked_signals(flight, rows, th, labels=labels, t_range=t_range, airborne=a.airborne,
                                     messages_label=t("common.warnings") if show_msgs else "", row_titles=titles)
        fig.update_xaxes(range=list(t_range))
        st.plotly_chart(fig, width="stretch", config=PLOTLY_CONFIG)
        st.caption(t("telemetry.chart_caption"))

        st.markdown(f"#### {t('telemetry.stats')}")
        rows_out = []
        for s in chosen:
            ser = flight.series(s)
            spec = SIGNALS[s]
            full = flight.streams[spec.stream]
            sel = ser[(ser["t"] >= t_range[0]) & (ser["t"] <= t_range[1])]
            st_ = signal_stats(sel["t"].to_numpy(), sel[s].to_numpy(dtype=float))
            in_rng = full[(full["t"] >= t_range[0]) & (full["t"] <= t_range[1])]
            gaps = find_gaps(in_rng["t"].to_numpy(), a.config.gap_factor, a.config.min_gap_s)
            rows_out.append({t("col.signal"): labels[s], t("col.unit"): spec.unit, "n": st_["samples"],
                             t("col.min"): st_["min"], t("col.max"): st_["max"], t("col.median"): st_["median"],
                             t("col.std"): st_["std"], t("col.rate"): st_["rate_hz"],
                             t("col.missing"): int(in_rng[s].isna().sum()) if s in in_rng else 0,
                             t("col.gaps"): len(gaps)})
        show_df(pd.DataFrame(rows_out))
        st.caption(t("telemetry.stats_caption"))
        exp = telemetry_export(flight, chosen, t_range)
        st.download_button(t("telemetry.export"), to_csv_bytes(exp),
                           file_name=f"{flight.name}_telemetry_{t_range[0]:.0f}-{t_range[1]:.0f}s.csv",
                           mime="text/csv", icon=":material/download:")
    else:
        st.info(t("telemetry.pick_signal"))

# ------------------------------------------------------------------ signal analysis
with tab_sig:
    groups_avail = [g for g in ("accel", "gyro") if STREAM_OF[g] in flight.streams]
    if not groups_avail:
        st.info(t("signal.no_imu"))
    else:
        g = st.radio(t("signal.sensor"), groups_avail, horizontal=True, format_func=lambda x: t(f"signal.{x}"))
        unit = UNIT_OF[g]
        df = flight.streams[STREAM_OF[g]]
        sel = df[(df["t"] >= t_range[0]) & (df["t"] <= t_range[1])]
        stt = axis_statistics(flight, g, *t_range)
        rate = signal_stats(sel["t"].to_numpy(), np.zeros(len(sel)))["rate_hz"] if len(sel) > 1 else np.nan
        c1, c2, c3 = st.columns(3)
        c1.metric(t("signal.rate"), fmt(rate, 1, "Hz"), border=True)
        c2.metric(t("signal.samples"), f"{len(sel):,}", border=True)
        c3.metric(t("signal.nyquist"), fmt(rate / 2 if rate == rate else None, 1, "Hz"), border=True)
        st.markdown(f"#### {t('signal.axis_stats')} [{unit}]")
        show_df(stt, digits=4)
        if g == "accel":
            st.caption(t("signal.rms_gravity"))

        st.markdown(f"#### {t('signal.rolling')}")
        rc1, rc2 = st.columns([1, 3])
        axis = rc1.selectbox(t("signal.axis"), [x for x in AXES[g] if x in df], format_func=lambda s: labels[s])
        win = rc1.select_slider(t("signal.window"), [0.25, 0.5, 1.0, 2.0, 5.0], value=1.0,
                                format_func=lambda x: f"{x} s")
        stat = rc1.radio(t("signal.rolling_stat"), ["rms", "std", "mean"], horizontal=True)
        d = sel.dropna(subset=[axis])
        if len(d) > 10:
            rs = rolling_stats(d["t"].to_numpy(), d[axis].to_numpy(), win)
            fig = charts.series_chart(rs, "t", [(stat, f"{stat} ({win} s)")], th, y_title=unit, height=300)
            rc2.plotly_chart(fig, width="stretch", config=PLOTLY_CONFIG)

        if g == "accel" and not a.detection.vibration.empty:
            st.markdown(f"#### {t('signal.vibration')}")
            vib = a.detection.vibration.dropna()
            vib = vib[(vib["t"] >= t_range[0]) & (vib["t"] <= t_range[1])]
            base = a.detection.vib_baseline
            fig = charts.series_chart(vib, "t", [("vib_rms", t("signal.vib_rms"))], th, y_title="m/s²", height=300,
                                      hlines=[(base, t("signal.baseline")),
                                              (base * a.config.vib_factor if base else None, t("signal.threshold"))])
            st.plotly_chart(fig, width="stretch", config=PLOTLY_CONFIG)
            st.caption(t("signal.vibration_caption", w=a.config.vib_window_s, f=a.config.vib_factor))

        st.markdown(f"#### {t('signal.spectrum')}")
        sc1, sc2 = st.columns([1, 3])
        nper = sc1.select_slider(t("signal.nperseg"), [64, 128, 256, 512, 1024, 2048], value=256)
        axes_sel = sc1.multiselect(t("signal.axes"), [x for x in AXES[g] if x in df], default=[AXES[g][0]],
                                   format_func=lambda s: labels[s])
        results = {}
        for ax in axes_sel:
            dd = sel.dropna(subset=[ax])
            results[labels[ax]] = welch_spectrum(dd["t"].to_numpy(), dd[ax].to_numpy(), nperseg=nper)
        ok = {k: v for k, v in results.items() if v.ok}
        if ok:
            sc2.plotly_chart(charts.spectrum_chart(ok, th, f"PSD ({unit})²/Hz"), width="stretch",
                             config=PLOTLY_CONFIG)
            info = pd.DataFrame([{t("col.signal"): k, "fs (Hz)": v.fs, t("signal.peak"): v.peak_freq,
                                  "Δf (Hz)": v.fs / v.nperseg, t("signal.jitter"): v.jitter_cv,
                                  t("signal.resampled"): "✔" if v.resampled else "",
                                  t("signal.segment"): f"{v.segment[0]:.1f}–{v.segment[1]:.1f} s"}
                                 for k, v in ok.items()])
            show_df(info)
        warns = sorted({w for v in results.values() for w in v.warnings})
        for w in warns:
            sc1.caption("⚠️ " + w)
        st.caption(t("signal.no_failure_claim"))

# ------------------------------------------------------------------ states & messages
with tab_state:
    c1, c2 = st.columns(2)
    with c1:
        st.markdown(f"#### {t('overview.states')}")
        show_df(state_transitions(flight), digits=2)
        st.caption(t("telemetry.airborne_method", method=t(f"airborne.{a.airborne.method}")))
    with c2:
        st.markdown(f"#### {t('telemetry.messages')}")
        msgs = flight.messages
        if msgs is None or msgs.empty:
            st.caption(t("telemetry.no_messages"))
        else:
            lv = st.multiselect(t("telemetry.levels"), sorted(msgs["level_name"].unique()),
                                default=sorted(msgs["level_name"].unique()))
            show_df(msgs[msgs["level_name"].isin(lv)], height=300, digits=2)
    rows = [[s] for s in ("gps_sats", "gps_eph_m", "gps_fix", "temp_c", "battery_temp_c") if flight.has(s)]
    if rows:
        st.markdown(f"#### {t('telemetry.gps_temp')}")
        fig = charts.stacked_signals(flight, rows, th, labels=labels, t_range=t_range, airborne=a.airborne,
                                     row_titles=[labels[r[0]] for r in rows], height_per_row=150)
        st.plotly_chart(fig, width="stretch", config=PLOTLY_CONFIG)

# ------------------------------------------------------------------ data quality
with tab_q:
    st.markdown(f"#### {t('overview.quality')}")
    show_df(a.quality, digits=3)
    st.caption(t("telemetry.quality_caption", f=a.config.gap_factor, g=a.config.min_gap_s))
    gaps = a.detection.frame()
    gaps = gaps[gaps["kind"] == "telemetry_gap"] if len(gaps) else gaps
    st.markdown(f"#### {t('telemetry.gap_list')}")
    show_df(gaps[["t_start", "t_end", "signal", "observed"]].rename(
        columns={"signal": "stream", "observed": "duration_s"}) if len(gaps) else gaps, digits=2)
    if flight.source_type == "ulog":
        st.caption(t("telemetry.logger_dropouts", n=flight.metadata.get("logger_dropouts", "0"),
                     ms=flight.metadata.get("logger_dropout_total_ms", "0")))
