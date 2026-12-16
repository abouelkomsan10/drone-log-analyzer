"""Page 2 - Log Upload: PX4 ULog and CSV (with column mapping)."""

from pathlib import Path

import pandas as pd
import streamlit as st

from components.state import MAX_FLIGHTS, add_demo_flights, add_flight, flight_label, remove_flight, tr
from components.ui import md_escape, page_header, show_df
from core.csv_loader import (ACCEL_UNITS, ALT_UNITS, CSV_TARGETS, GYRO_UNITS, REMAINING_UNITS, SPEED_UNITS,
                             TIME_UNITS, VSPEED_SIGN, CsvMapping, csv_to_flight, guess_time_unit,
                             read_csv_bytes, suggest_mapping)
from core.ulog_parser import parse_ulog
from core.validation import LogValidationError, detect_format, sha256_bytes

ROOT = Path(__file__).resolve().parent.parent
t = tr()
page_header(t("upload.title"), t("upload.subtitle"))
st.info("🔒 " + t("upload.privacy"))



def _imported(flight) -> None:
    """Register the flight, then rerun so the sidebar shows it as active."""
    add_flight(flight)
    # a fresh uploader key gives an empty uploader for the next file
    st.session_state.uploader_gen = st.session_state.get("uploader_gen", 0) + 1
    st.session_state.flash = (t("upload.imported", name=flight.name, n=len(flight.available_signals())),
                              list(flight.preprocessing))
    st.rerun()


flash = st.session_state.pop("flash", None)
if flash:
    st.success(md_escape(flash[0]))
    for note in flash[1]:
        st.caption("• " + md_escape(note))
    st.page_link("views/overview.py", label=t("nav.overview"), icon=":material/dashboard:")

tab_up, tab_demo, tab_lib = st.tabs([t("upload.tab_upload"), t("upload.tab_demo"), t("upload.tab_library")])

with tab_up:
    up = st.file_uploader(t("upload.choose"), type=["ulg", "csv", "gz", "txt"], accept_multiple_files=False,
                          help=t("upload.choose_help"),
                          key=f"log_uploader_{st.session_state.get('uploader_gen', 0)}")
    if up is not None:
        data = up.getvalue()
        try:
            kind = detect_format(up.name, data)
        except LogValidationError as exc:
            st.error(f"❌ {md_escape(exc)}")
            st.stop()
        sha = sha256_bytes(data)
        st.caption(f"{md_escape(up.name)} · {len(data) / 1e6:.2f} MB · {kind.upper()} · SHA-256 {sha[:16]}…")

        if kind == "ulog":
            if st.button(t("upload.import_ulog"), type="primary", icon=":material/flight_takeoff:"):
                with st.spinner(t("upload.parsing")):
                    try:
                        flight = parse_ulog(data, up.name)
                    except LogValidationError as exc:
                        st.error(f"❌ {md_escape(exc)}")
                        st.stop()
                _imported(flight)
        else:
            cache = st.session_state.setdefault("csv_cache", {})
            if sha not in cache:
                try:
                    cache.clear()  # keep at most one raw CSV in memory
                    cache[sha] = read_csv_bytes(data, up.name)
                except LogValidationError as exc:
                    st.error(f"❌ {md_escape(exc)}")
                    st.stop()
            df = cache[sha]
            st.markdown(f"**{t('upload.preview')}** ({len(df):,} × {df.shape[1]})")
            st.dataframe(df.head(8), hide_index=True, width="stretch")
            guess = suggest_mapping(list(df.columns))
            st.markdown(f"#### {t('upload.mapping')}")
            st.caption(t("upload.mapping_help"))
            none = "—"
            options = [none] + list(df.columns)
            cols = st.columns(4)
            chosen: dict[str, str] = {}
            for i, target in enumerate(CSV_TARGETS):
                default = guess.get(target, none)
                with cols[i % 4]:
                    sel = st.selectbox(t(f"csv.{target}"), options, index=options.index(default),
                                       key=f"map_{sha[:8]}_{target}")
                if sel != none:
                    chosen[target] = sel
            st.markdown(f"#### {t('upload.units')}")
            u = st.columns(4)
            tdef = guess_time_unit(df[chosen["time"]], chosen["time"]) if "time" in chosen else "s"
            tunits = list(TIME_UNITS)
            time_unit = u[0].selectbox(t("upload.time_unit"), tunits, index=tunits.index(tdef))
            alt_unit = u[1].selectbox(t("upload.alt_unit"), list(ALT_UNITS))
            speed_unit = u[2].selectbox(t("upload.speed_unit"), list(SPEED_UNITS))
            vsign = u[3].selectbox(t("upload.vspeed_sign"), VSPEED_SIGN, format_func=lambda x: t(f"upload.{x}"))
            u2 = st.columns(4)
            accel_unit = u2[0].selectbox(t("upload.accel_unit"), list(ACCEL_UNITS))
            gyro_unit = u2[1].selectbox(t("upload.gyro_unit"), list(GYRO_UNITS))
            rem_unit = u2[2].selectbox(t("upload.remaining_unit"), REMAINING_UNITS,
                                       format_func=lambda x: t(f"upload.rem_{x}"))
            dup = [c for c in set(chosen.values()) if list(chosen.values()).count(c) > 1]
            if dup:
                st.warning(md_escape(t("upload.duplicate_mapping", cols=", ".join(dup))))
            if st.button(t("upload.import_csv"), type="primary", icon=":material/table_view:",
                         disabled="time" not in chosen):
                mapping = CsvMapping(columns=chosen, time_unit=time_unit, alt_unit=alt_unit, speed_unit=speed_unit,
                                     accel_unit=accel_unit, gyro_unit=gyro_unit, remaining_unit=rem_unit,
                                     vspeed_sign=vsign)
                try:
                    with st.spinner(t("upload.parsing")):
                        flight = csv_to_flight(df, mapping, up.name, sha)
                except LogValidationError as exc:
                    st.error(f"❌ {md_escape(exc)}")
                    st.stop()
                st.session_state.csv_cache.clear()
                _imported(flight)
            if "time" not in chosen:
                st.caption(t("upload.need_time"))

with tab_demo:
    st.markdown(t("upload.demo_text"))
    if st.button(t("upload.load_demo"), icon=":material/science:"):
        add_demo_flights()
        st.success(t("upload.demo_loaded"))
    c1, c2, c3 = st.columns(3)
    tpl = ROOT / "data" / "templates" / "telemetry_template.csv"
    c1.download_button(t("upload.template"), tpl.read_bytes(), file_name=tpl.name, mime="text/csv",
                       icon=":material/download:")
    for col, key in ((c2, "A"), (c3, "B")):
        p = ROOT / "data" / "sample" / f"SYNTHETIC_flight_{key}.csv.gz"
        col.download_button(t("upload.download_demo", key=key), p.read_bytes(), file_name=p.name,
                            mime="application/gzip", icon=":material/download:")
    st.caption(t("upload.formats_note"))

with tab_lib:
    flights = st.session_state.flights
    st.caption(t("upload.library_help", n=MAX_FLIGHTS))
    if not flights:
        st.info(t("common.no_flight"))
    rows = []
    for fid, entry in flights.items():
        f = entry["flight"]
        rows.append({t("upload.col_name"): flight_label(fid), t("upload.col_format"): f.source_type.upper(),
                     t("upload.col_duration"): round(f.t_end - f.t_start, 1),
                     t("upload.col_signals"): len(f.available_signals()),
                     t("upload.col_active"): "✔" if fid == st.session_state.active else ""})
    if rows:
        show_df(pd.DataFrame(rows))
        labels = {fid: flight_label(fid) for fid in flights}  # resolved now, not in the widget callback
        sel = st.selectbox(t("upload.select_flight"), list(flights), format_func=labels.__getitem__)
        b1, b2 = st.columns(2)
        if b1.button(t("upload.make_active"), icon=":material/check_circle:"):
            st.session_state.active = sel
            st.rerun()
        if b2.button(t("upload.remove"), icon=":material/delete:"):
            remove_flight(sel)
            st.rerun()
