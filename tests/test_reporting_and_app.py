"""Reports/exports, translations, synthetic data determinism and page rendering."""

from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
import pytest

from core.analysis import analyze
from core.i18n import LANGUAGES, Translator, missing_keys
from core.reporting import (anomalies_export, build_html_report, metrics_export, sanitize_cell, telemetry_export,
                            to_csv_bytes)
from core.synthetic import FLIGHT_A, generate
from core.ulog_parser import parse_ulog

ROOT = Path(__file__).resolve().parent.parent


# ----------------------------------------------------------------------------- CSV safety
@pytest.mark.parametrize("value,expected", [
    ("=HYPERLINK(\"x\")", "'=HYPERLINK(\"x\")"), ("+1+1", "'+1+1"), ("-2+3", "'-2+3"), ("@SUM(A1)", "'@SUM(A1)"),
    ("\tcmd", "'\tcmd"), ("normal text", "normal text"), (-5.0, -5.0), (3, 3),
])
def test_formula_injection_sanitized(value, expected):
    assert sanitize_cell(value) == expected


def test_csv_export_roundtrip_and_injection():
    df = pd.DataFrame({"t": [0.0, 1.0], "text": ["=cmd|' /C calc'!A0", "ok"], "v": [-1.5, 2.0]})
    out = pd.read_csv(io.BytesIO(to_csv_bytes(df)), encoding="utf-8-sig")
    assert out["text"][0].startswith("'=")
    assert out["v"].tolist() == [-1.5, 2.0]  # numbers untouched


def test_telemetry_export_original_samples(ulog_bytes):
    f = parse_ulog(ulog_bytes, "k.ulg")
    ex = telemetry_export(f, ["alt_rel_m", "voltage_v"], (0.0, 1.0))
    assert "alt_rel_m [m]" in ex.columns and "voltage_v [V]" in ex.columns
    # position at 0.0..1.0 (11 samples) and battery at 0.05..0.95 (10) -> 21 distinct timestamps, no interpolation
    assert len(ex) == 21
    assert ex["voltage_v [V]"].isna().sum() == 11


# ----------------------------------------------------------------------------- report
def test_html_report_matches_analysis_and_escapes(ulog_bytes):
    f = parse_ulog(ulog_bytes, "<script>alert(1)</script>.ulg")
    a = analyze(f)
    tr = Translator("en")
    html = build_html_report(a, tr, include_charts=False)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html
    assert tr("common.disclaimer") in html
    assert a.metrics["energy"].fmt() in html  # same value as the app shows
    assert "Test warning: high wind" in html


def test_html_report_with_charts_and_russian(demo_a):
    a = analyze(demo_a)
    html = build_html_report(a, Translator("ru"), include_charts=True)
    assert html.count("plotly.js") >= 1 or "Plotly" in html
    assert "СИНТЕТИЧЕСКИЕ ДАННЫЕ" in html
    assert "<html lang='ru'>" in html


def test_exports_have_rows(demo_b):
    a = analyze(demo_b)
    tr = Translator("en")
    ex = anomalies_export(a, tr)
    assert len(ex) == len(a.detection.anomalies)
    assert {"evidence", "suggested_investigation", "limitations"} <= set(ex.columns)
    m = metrics_export(a, tr).set_index("key")
    assert m.loc["energy", "value"] == pytest.approx(a.energy.energy_wh)


# ----------------------------------------------------------------------------- i18n
@pytest.mark.parametrize("lang", list(LANGUAGES))
def test_translations_complete(lang):
    assert missing_keys(lang) == set()


def test_translator_fallback_and_format():
    tr = Translator("xx")
    assert tr.lang == "en"
    assert tr("no.such.key") == "no.such.key"
    assert "3" in Translator("ru")("anom.more", n=3)


# ----------------------------------------------------------------------------- synthetic data
def test_synthetic_generation_is_deterministic():
    d1, g1 = generate(FLIGHT_A)
    d2, g2 = generate(FLIGHT_A)
    pd.testing.assert_frame_equal(d1, d2)
    pd.testing.assert_frame_equal(g1, g2)


def test_synthetic_sample_files_match_generator():
    from core.csv_loader import read_csv_bytes
    d1, _ = generate(FLIGHT_A)
    disk = read_csv_bytes((ROOT / "data/sample/SYNTHETIC_flight_A.csv.gz").read_bytes())
    assert len(disk) == len(d1)
    assert disk["voltage_v"].sum() == pytest.approx(d1["voltage_v"].sum(), rel=1e-9)


# ----------------------------------------------------------------------------- pages
PAGES = ["views/overview.py", "views/upload.py", "views/telemetry.py", "views/battery.py",
         "views/anomalies.py", "views/comparison.py", "views/report.py"]


@pytest.mark.parametrize("lang", ["en", "ru"])
@pytest.mark.parametrize("page", PAGES)
def test_page_renders_without_exception(page, lang):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.session_state["lang"] = lang
    at.run()
    assert not at.exception, at.exception
    at.switch_page(page)
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    text = " ".join(m.value for m in at.markdown)
    assert "SYNTHETIC" in text or "СИНТЕТИЧ" in text or page.endswith(("upload.py", "comparison.py"))


def test_widget_keys_do_not_collide_with_state_keys():
    """Regression: st.form("det_cfg") clashed with st.session_state.det_cfg (AppTest bare mode misses it)."""
    import re
    state_keys = {"det_cfg", "flights", "active", "analyses", "lang", "csv_cache", "report_html", "flash"}
    for f in (ROOT / "views").glob("*.py"):
        src = f.read_text(encoding="utf-8")
        form_keys = set(re.findall(r"st\.form\(\"([^\"]+)\"", src))
        widget_keys = set(re.findall(r"key=\"([^\"]+)\"", src))
        assert not (form_keys | widget_keys) & state_keys, f.name


def test_streamlit_config_has_only_valid_options():
    """Regression: theme.dark.base / theme.light.base were silently ignored by Streamlit 1.68."""
    import tomllib
    from streamlit import config
    config.get_config_options()
    valid = set(config._config_options)
    data = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))

    def flat(d, prefix=""):
        for k, v in d.items():
            if isinstance(v, dict):
                yield from flat(v, f"{prefix}{k}.")
            else:
                yield f"{prefix}{k}"
    keys = list(flat(data))
    assert keys and not [k for k in keys if k not in valid], [k for k in keys if k not in valid]
    assert data["server"]["maxUploadSize"] == 50


def test_flight_library_is_capped_and_keeps_active():
    """At most MAX_FLIGHTS per session; the oldest *inactive* flight is dropped first."""
    from streamlit.testing.v1 import AppTest

    def script():
        import streamlit as st
        from components.state import MAX_FLIGHTS, add_flight
        from tests.conftest import make_flight
        st.session_state.setdefault("flights", {})
        st.session_state.setdefault("active", None)
        st.session_state.setdefault("analyses", {})
        for i in range(MAX_FLIGHTS + 2):
            f = make_flight({"position": {"t": [0.0, 1.0], "alt_rel_m": [0.0, float(i)]}}, name=f"f{i}")
            f.source_sha256 = f"{i:064d}"
            add_flight(f, make_active=(i == 0))
        st.session_state.result = (len(st.session_state.flights), st.session_state.active,
                                   sorted(e["flight"].name for e in st.session_state.flights.values()))

    at = AppTest.from_function(script, default_timeout=60)
    at.run()
    assert not at.exception
    n, active, names = at.session_state["result"]
    assert n == 4 and "f0" in names and active.startswith("f0:")
