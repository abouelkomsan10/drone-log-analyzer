"""Human-readable explanation of anomaly findings, via translatable templates."""

from __future__ import annotations

from .anomalies import ML_FEATURES, Anomaly
from .i18n import Translator


def _fmt(x, digits: int = 2) -> str:
    if x is None:
        return "N/A"
    try:
        return f"{float(x):.{digits}f}"
    except (TypeError, ValueError):
        return str(x)


def describe(a: Anomaly, tr: Translator) -> dict[str, str]:
    """Return evidence / threshold / suggestion / limitation texts for one finding."""
    p = dict(a.params)
    k = a.kind
    if k == "voltage_step":
        evidence = tr("ev.voltage_step", dv=p["dv"], window=p["window"], v=p["v"], thr=a.threshold)
        threshold = tr("thr.voltage_step", thr=a.threshold, window=p["window"])
    elif k == "telemetry_gap":
        evidence = tr("ev.telemetry_gap", stream=p["stream"], dur=p["dur"], med=p["med"] * 1000)
        threshold = tr("thr.telemetry_gap", factor=p["factor"], thr=a.threshold)
    elif k == "invalid_value":
        evidence = tr("ev.invalid_value", signal=a.signal, value=_fmt(p["value"], 3), n=p["n"])
        threshold = tr("thr.invalid_value", lo=p["lo"], hi=p["hi"])
    elif k == "high_vibration":
        evidence = tr("ev.high_vibration", peak=p["peak"], base=p["base"], ratio=p["ratio"])
        if p.get("near_transition"):
            evidence += " " + tr("ev.near_transition")
        threshold = tr("thr.high_vibration", factor=p["factor"], thr=a.threshold)
    elif k == "alt_rate_mismatch":
        evidence = tr("ev.alt_rate_mismatch", rate=p["rate"], vz=p["vz"], res=p["res"])
        threshold = tr("thr.alt_rate_mismatch", tol=p["tol"])
    elif k == "remaining_increase":
        evidence = tr("ev.remaining_increase", inc=p["inc"], min=p["min"], val=a.observed)
        threshold = tr("thr.remaining_increase", tol=p["tol"])
    elif k == "recorded_message":
        evidence = tr("ev.recorded_message", level=p["level"], text=p["text"], n=p["n"])
        threshold = tr("thr.recorded_message")
    elif k == "isolation_forest":
        parts = [tr("ev.ml_feature", feature=tr(f"feat.{f}") if tr.has(f"feat.{f}") else ML_FEATURES.get(f, f),
                    value=_fmt(v, 3), z=z) for f, z, v in p["top"]]
        evidence = tr("ev.isolation_forest", score=p["score"], n=p["n"]) + " " + "; ".join(parts)
        threshold = tr("thr.isolation_forest", thr=_fmt(a.threshold, 3))
    else:  # pragma: no cover - future kinds
        evidence, threshold = str(p), ""
    return {"kind": tr(f"kind.{k}"), "evidence": evidence, "threshold": threshold,
            "suggestion": tr(f"sug.{k}"), "limitation": tr(f"lim.{k}"),
            "category": tr(f"cat_{a.category}"), "method": tr(f"method.{a.method}")}
