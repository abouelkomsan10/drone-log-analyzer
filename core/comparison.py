"""Comparison of two analysed flights.

Differences between flights can come from different conditions, payloads, aircraft,
firmware or recording configurations. Nothing here ranks aircraft by safety.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .analysis import FlightAnalysis, _airborne_values


def aligned_series(a: FlightAnalysis, signal: str) -> pd.DataFrame:
    """Signal with time measured from the first take-off (or log start if unknown)."""
    f = a.flight
    if not f.has(signal):
        return pd.DataFrame(columns=["t_rel", signal])
    s = f.series(signal)
    t_ref = a.airborne.intervals[0][0] if a.airborne.intervals else f.t_start
    return pd.DataFrame({"t_rel": s["t"].to_numpy() - t_ref, signal: s[signal].to_numpy()})


def comparison_table(a: FlightAnalysis, b: FlightAnalysis) -> pd.DataFrame:
    """Side-by-side metrics. ``None`` means not available in that log."""

    def stat(x: FlightAnalysis, sig: str, fn) -> float | None:
        v = _airborne_values(x, sig)
        return float(fn(v)) if len(v) else None

    def accel_std(x: FlightAnalysis) -> float | None:
        s = x.accel_stats
        return float(s["std"].mean()) if not s.empty else None

    rows = [
        ("log_duration", "s", lambda x: x.metrics["log_duration"].value),
        ("airborne_duration", "s", lambda x: x.metrics["airborne_duration"].value),
        ("alt_max", "m", lambda x: x.metrics["max_altitude"].value),
        ("alt_mean", "m", lambda x: stat(x, "alt_rel_m", np.mean)),
        ("alt_std", "m", lambda x: stat(x, "alt_rel_m", np.std)),
        ("speed_max", "m/s", lambda x: x.metrics["max_speed_h"].value),
        ("speed_mean", "m/s", lambda x: stat(x, "speed_h_mps", np.mean)),
        ("battery_consumed", "%", lambda x: x.battery["remaining_consumed"]),
        ("energy", "Wh", lambda x: x.energy.energy_wh),
        ("energy_per_min", "Wh/min", lambda x: (x.energy.energy_wh / (x.metrics["airborne_duration"].value / 60))
         if x.energy.energy_wh is not None and x.metrics["airborne_duration"].value else None),
        ("vibration_median", "m/s²", lambda x: x.vibration_median),
        ("accel_std_mean", "m/s²", accel_std),
        ("coverage_min", "%", lambda x: x.coverage_pct()),
        ("warnings", "count", lambda x: x.metrics["warnings"].value),
        ("anomalies", "count", lambda x: float(x.detection.count())),
    ]
    out = []
    for key, unit, fn in rows:
        va, vb = fn(a), fn(b)
        diff = (vb - va) if va is not None and vb is not None else None
        out.append({"metric": key, "unit": unit, "a": va, "b": vb, "diff_b_minus_a": diff})
    return pd.DataFrame(out)
