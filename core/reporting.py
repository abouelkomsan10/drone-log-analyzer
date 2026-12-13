"""Diagnostic HTML report and CSV exports.

All values come from :class:`core.analysis.FlightAnalysis`, the same object the UI
pages display, so the report matches the application. Text is HTML-escaped; CSV cells
are protected against spreadsheet formula injection.
"""

from __future__ import annotations

import datetime as _dt
import html
import io

import numpy as np
import pandas as pd
import plotly.io as pio

from . import charts
from .analysis import FlightAnalysis
from .explain import describe
from .i18n import Translator
from .telemetry import SIGNALS

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n", "|", "%")
APP_VERSION = "1.0.0"


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------

def sanitize_cell(value):
    """Prefix text that a spreadsheet could interpret as a formula with a single quote.

    Numbers are left untouched (a negative *number* is not a formula); only strings are
    escaped, following the OWASP CSV-injection guidance.
    """
    if isinstance(value, str) and value.startswith(FORMULA_PREFIXES):
        return "'" + value
    return value


def sanitize_frame(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for c in out.columns:
        if not pd.api.types.is_numeric_dtype(out[c]):
            out[c] = out[c].map(sanitize_cell)
    out.columns = [sanitize_cell(str(c)) for c in out.columns]
    return out


def to_csv_bytes(df: pd.DataFrame) -> bytes:
    buf = io.StringIO()
    sanitize_frame(df).to_csv(buf, index=False, lineterminator="\n")
    return buf.getvalue().encode("utf-8-sig")  # BOM: Excel opens UTF-8 (Cyrillic) correctly


def telemetry_export(flight, signals: list[str], t_range: tuple[float, float] | None = None) -> pd.DataFrame:
    """Original samples of the selected signals (outer-joined on time; no interpolation)."""
    frames = []
    for sig in signals:
        if not flight.has(sig):
            continue
        s = flight.series(sig)
        if t_range is not None:
            s = s[(s["t"] >= t_range[0]) & (s["t"] <= t_range[1])]
        frames.append(s.rename(columns={sig: f"{sig} [{SIGNALS[sig].unit}]"}).set_index("t"))
    if not frames:
        return pd.DataFrame({"t [s]": []})
    out = pd.concat(frames, axis=1, join="outer").sort_index()
    out = out[~out.index.duplicated(keep="first")] if out.index.has_duplicates else out
    out.index.name = "t [s]"
    return out.reset_index()


def anomalies_export(a: FlightAnalysis, tr: Translator) -> pd.DataFrame:
    rows = []
    for an in a.detection.anomalies:
        d = describe(an, tr)
        rows.append({"t_start_s": round(an.t_start, 3), "t_end_s": round(an.t_end, 3),
                     "category": d["category"], "method": d["method"], "finding": d["kind"],
                     "signal": an.signal, "observed": an.observed, "unit": an.unit,
                     "threshold_or_baseline": d["threshold"], "evidence": d["evidence"],
                     "suggested_investigation": d["suggestion"], "limitations": d["limitation"]})
    return pd.DataFrame(rows)


def metrics_export(a: FlightAnalysis, tr: Translator) -> pd.DataFrame:
    rows = [{"metric": tr(f"metric.{k}"), "key": k, "value": m.value, "unit": m.unit, "note": m.note}
            for k, m in a.metrics.items()]
    e = a.energy
    rows += [
        {"metric": tr("metric.charge"), "key": "charge", "value": e.charge_mah, "unit": "mAh", "note": "∫ I dt"},
        {"metric": tr("battery.vmin"), "key": "voltage_min", "value": a.battery["voltage_min"], "unit": "V", "note": ""},
        {"metric": tr("battery.imax"), "key": "current_max", "value": a.battery["current_max"], "unit": "A", "note": ""},
        {"metric": tr("battery.consumed"), "key": "remaining_consumed", "value": a.battery["remaining_consumed"],
         "unit": "%", "note": ""},
    ]
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------

CSS = """
body{font-family:Inter,'Segoe UI',system-ui,sans-serif;margin:0;background:#f1f5f9;color:#0f172a}
main{max-width:1100px;margin:0 auto;padding:32px 28px 60px;background:#fff}
h1{font-size:26px;margin:0 0 4px} h2{font-size:19px;margin:36px 0 10px;border-bottom:2px solid #e2e8f0;padding-bottom:6px}
h3{font-size:15px;margin:20px 0 8px}
.tag{display:inline-block;padding:2px 10px;border-radius:999px;font-size:12px;font-weight:600;margin-right:6px}
.syn{background:#fef3c7;color:#92400e;border:1px solid #f59e0b} .real{background:#dbeafe;color:#1e3a8a}
.disclaimer{background:#fff7ed;border-left:4px solid #f59e0b;padding:12px 16px;margin:16px 0;font-size:14px}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:10px}
.card{border:1px solid #e2e8f0;border-radius:10px;padding:10px 12px}
.card .k{font-size:12px;color:#475569} .card .v{font-size:20px;font-weight:650;margin-top:2px}
.card .n{font-size:11px;color:#64748b;margin-top:2px}
table{border-collapse:collapse;width:100%;font-size:12.5px;margin:8px 0}
th,td{border:1px solid #e2e8f0;padding:5px 7px;text-align:left;vertical-align:top}
th{background:#f8fafc} .muted{color:#64748b;font-size:12.5px}
.rec{color:#b91c1c;font-weight:600} .stat{color:#92400e;font-weight:600}
footer{margin-top:40px;font-size:12px;color:#64748b}
"""


def _esc(x) -> str:
    return html.escape(str(x), quote=True)


def _num(x, digits: int = 2) -> str:
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "N/A"
    return f"{x:,.{digits}f}"


def _table(df: pd.DataFrame, digits: int = 3) -> str:
    if df is None or df.empty:
        return "<p class='muted'>—</p>"
    fmt = df.copy()
    for c in fmt.columns:
        if pd.api.types.is_float_dtype(fmt[c]):
            fmt[c] = fmt[c].map(lambda v: _num(v, digits))
    return fmt.to_html(index=False, escape=True, border=0)


def build_html_report(a: FlightAnalysis, tr: Translator, include_charts: bool = True) -> str:
    f = a.flight
    theme = "light"
    lab = {s: tr(f"sig.{s}") for s in SIGNALS}
    parts: list[str] = []
    first_fig = [True]

    def fig_html(fig) -> str:
        if not include_charts:
            return ""
        inc = first_fig[0]  # embed plotly.js once (report works offline)
        first_fig[0] = False
        return pio.to_html(fig, include_plotlyjs=inc, full_html=False,
                           config={"displaylogo": False, "responsive": True})

    now = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    tag = (f"<span class='tag syn'>{_esc(tr('common.synthetic_tag'))}</span>" if f.is_synthetic
           else f"<span class='tag real'>{_esc(tr('common.user_log_tag'))}</span>")
    parts.append(f"<h1>{_esc(tr('report.title'))}</h1><div>{tag}<b>{_esc(f.name)}</b></div>")
    parts.append(f"<p class='muted'>{_esc(tr('report.generated', when=now, version=APP_VERSION))}</p>")
    parts.append(f"<div class='disclaimer'><b>{_esc(tr('common.disclaimer_title'))}</b> "
                 f"{_esc(tr('common.disclaimer'))}</div>")
    if f.is_synthetic:
        parts.append(f"<div class='disclaimer'>{_esc(tr('common.synthetic_notice'))}</div>")

    # 1. provenance
    parts.append(f"<h2>1. {_esc(tr('report.provenance'))}</h2>")
    prov = pd.DataFrame(
        [{"item": tr("report.file_name"), "value": f.name},
         {"item": tr("report.format"), "value": f.source_type.upper()},
         {"item": "SHA-256", "value": f.source_sha256 or "N/A"}]
        + [{"item": k, "value": v} for k, v in f.metadata.items()])
    parts.append(_table(prov))
    parts.append(f"<h3>{_esc(tr('report.field_map'))}</h3>")
    parts.append(_table(pd.DataFrame([{"canonical": m.canonical, "source": m.source, "conversion": m.conversion}
                                      for m in f.field_map])))
    if f.preprocessing:
        parts.append(f"<h3>{_esc(tr('report.preprocessing'))}</h3><ul>"
                     + "".join(f"<li>{_esc(n)}</li>" for n in f.preprocessing) + "</ul>")

    # 2. summary
    parts.append(f"<h2>2. {_esc(tr('report.summary'))}</h2><div class='cards'>")
    for k, m in a.metrics.items():
        parts.append(f"<div class='card'><div class='k'>{_esc(tr(f'metric.{k}'))}</div>"
                     f"<div class='v'>{_esc(m.fmt())}</div><div class='n'>{_esc(m.note)}</div></div>")
    parts.append("</div>")
    rows = [["alt_rel_m"], ["speed_h_mps", "speed_v_mps"], ["remaining_pct"]]
    rows = [[s for s in r if f.has(s)] for r in rows]
    rows = [r for r in rows if r]
    if rows:
        parts.append(fig_html(charts.stacked_signals(f, rows, theme, labels=lab, airborne=a.airborne,
                                                     messages_label=tr("common.warnings"))))

    # 3. telemetry statistics
    parts.append(f"<h2>3. {_esc(tr('report.telemetry_stats'))}</h2>")
    from .flight_metrics import signal_stats
    st_rows = []
    for s in f.available_signals():
        ser = f.series(s)
        stt = signal_stats(ser["t"].to_numpy(), ser[s].to_numpy(dtype=float))
        st_rows.append({"signal": lab[s], "unit": SIGNALS[s].unit, "samples": stt["samples"],
                        "rate_hz": stt["rate_hz"], "min": stt["min"], "max": stt["max"],
                        "median": stt["median"], "std": stt["std"]})
    parts.append(_table(pd.DataFrame(st_rows)))

    # 4. battery
    parts.append(f"<h2>4. {_esc(tr('report.battery'))}</h2>")
    b, e = a.battery, a.energy
    parts.append(_table(pd.DataFrame([
        {"item": tr("battery.vmin"), "value": _num(b["voltage_min"]), "unit": "V"},
        {"item": tr("battery.imax"), "value": _num(b["current_max"]), "unit": "A"},
        {"item": tr("battery.pmax"), "value": _num(b["power_max"], 1), "unit": "W"},
        {"item": tr("battery.consumed"), "value": _num(b["remaining_consumed"], 1), "unit": "%"},
        {"item": tr("metric.energy"), "value": _num(e.energy_wh), "unit": "Wh"},
        {"item": tr("metric.charge"), "value": _num(e.charge_mah, 0), "unit": "mAh"},
        {"item": tr("battery.integrated"), "value": _num(e.integrated_s, 1), "unit": "s"},
        {"item": tr("battery.excluded"), "value": _num(e.excluded_gap_s, 1), "unit": "s"},
    ])))
    for n in e.notes:
        parts.append(f"<p class='muted'>{_esc(n)}</p>")
    brow = [[s] for s in ("voltage_v", "current_a") if f.has(s)]
    if brow:
        parts.append(fig_html(charts.stacked_signals(f, brow, theme, labels=lab, airborne=a.airborne)))
    parts.append(f"<p class='muted'>{_esc(tr('battery.no_soh'))}</p>")

    # 5. signal analysis
    parts.append(f"<h2>5. {_esc(tr('report.signal'))}</h2>")
    parts.append(f"<p class='muted'>{_esc(tr('signal.scope_airborne'))}</p>")
    parts.append(_table(a.accel_stats))
    parts.append(_table(a.gyro_stats))
    vib = a.detection.vibration
    if not vib.empty:
        base = a.detection.vib_baseline
        parts.append(fig_html(charts.series_chart(
            vib.dropna(), "t", [("vib_rms", tr("signal.vib_rms"))], theme, y_title="m/s²",
            hlines=[(base, tr("signal.baseline")),
                    (base * a.config.vib_factor if base else None, tr("signal.threshold"))])))

    # 6. anomalies
    parts.append(f"<h2>6. {_esc(tr('report.anomalies'))}</h2>")
    parts.append(f"<p class='muted'>{_esc(tr('anom.distinction'))}</p>")
    adf = a.detection.frame()
    if len(adf):
        kind_labels = {k: tr(f"kind.{k}") for k in adf["kind"].unique()}
        kind_labels.update({f"cat_{c}": tr(f"cat_{c}") for c in ("recorded", "data_quality", "statistical", "ml")})
        parts.append(fig_html(charts.anomaly_timeline(adf, f.t_end, theme, kind_labels,
                                                      f.ground_truth, tr("anom.ground_truth"))))
        ex = anomalies_export(a, tr)
        parts.append(_table(ex.drop(columns=["unit"])))
    else:
        parts.append(f"<p>{_esc(tr('anom.none'))}</p>")
    ml = a.detection.ml_info
    parts.append(f"<p class='muted'>{_esc(tr('report.ml_config', **{k: ml.get(k, 'N/A') for k in ('window_s', 'contamination', 'n_estimators', 'random_state')}))}"
                 f" {_esc(tr('report.ml_status', status=ml.get('status'), used=ml.get('windows_used', 'N/A'), feats=', '.join(ml.get('features_used', []))))}</p>")
    if a.evaluation is not None:
        parts.append(f"<h3>{_esc(tr('eval.title'))}</h3><p class='muted'>{_esc(tr('eval.caveat'))}</p>")
        parts.append(_table(a.evaluation))

    # 7. data quality
    parts.append(f"<h2>7. {_esc(tr('report.quality'))}</h2>")
    parts.append(_table(a.quality))

    # 8. suggestions
    parts.append(f"<h2>8. {_esc(tr('report.suggestions'))}</h2><ul>")
    kinds = list(dict.fromkeys(x.kind for x in a.detection.anomalies))
    if kinds:
        parts += [f"<li><b>{_esc(tr(f'kind.{k}'))}:</b> {_esc(tr(f'sug.{k}'))}</li>" for k in kinds]
    else:
        parts.append(f"<li>{_esc(tr('report.no_suggestions'))}</li>")
    parts.append("</ul>")

    # 9. limitations
    parts.append(f"<h2>9. {_esc(tr('report.limitations'))}</h2><ul>")
    for i in range(1, 8):
        parts.append(f"<li>{_esc(tr(f'report.lim{i}'))}</li>")
    parts.append("</ul>")
    parts.append(f"<footer>DroneLog Analyzer {APP_VERSION} — {_esc(tr('app.tagline'))}</footer>")

    lang = tr.lang
    return (f"<!DOCTYPE html><html lang='{lang}'><head><meta charset='utf-8'>"
            f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{_esc(tr('report.title'))} — {_esc(f.name)}</title><style>{CSS}</style></head>"
            f"<body><main>{''.join(parts)}</main></body></html>")
