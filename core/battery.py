"""Battery telemetry analysis: power, energy, charge, voltage-step and consistency checks.

Formulas
--------
* Power:  P_i = V_i · I_i  [W]
* Energy: E = Σ ½ (P_i + P_{i+1}) (t_{i+1} - t_i)  [J], trapezoidal rule on the actual,
  possibly irregular timestamps. Intervals longer than the gap threshold are *not*
  integrated (we do not know what happened during a gap); their total is reported.
* Charge: Q = Σ ½ (I_i + I_{i+1}) Δt  [A·s]; mAh = A·s / 3.6.

Nothing here estimates battery health or decides whether a battery is safe to fly.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .telemetry import FlightLog, sampling_stats


@dataclass
class EnergyResult:
    energy_wh: float | None
    charge_mah: float | None
    integrated_s: float
    excluded_gap_s: float
    samples: int
    gap_threshold_s: float
    notes: list[str] = field(default_factory=list)


def integrate_trapezoid(t: np.ndarray, y: np.ndarray, max_dt: float | None = None) -> tuple[float, float, float]:
    """Trapezoidal integral of y(t) skipping intervals with dt > max_dt or non-finite ends.

    Returns ``(integral, integrated_time, skipped_time)``.
    """
    t = np.asarray(t, dtype=float)
    y = np.asarray(y, dtype=float)
    if len(t) < 2:
        return 0.0, 0.0, 0.0
    order = np.argsort(t, kind="stable")
    t, y = t[order], y[order]
    dt = np.diff(t)
    seg = 0.5 * (y[:-1] + y[1:]) * dt
    positive = dt > 0
    gap = positive & (dt > max_dt) if max_dt is not None else np.zeros_like(positive)
    ok = positive & ~gap & np.isfinite(seg)
    skipped = float(dt[positive & ~ok].sum())
    return float(seg[ok].sum()), float(dt[ok].sum()), skipped


def power_series(flight: FlightLog) -> pd.DataFrame:
    """Rows of the battery stream where both voltage and current are recorded."""
    b = flight.streams.get("battery")
    if b is None or "voltage_v" not in b or "current_a" not in b:
        return pd.DataFrame(columns=["t", "voltage_v", "current_a", "power_w"])
    d = b.dropna(subset=["voltage_v", "current_a"])[["t", "voltage_v", "current_a"]].copy()
    d["power_w"] = d["voltage_v"] * d["current_a"]
    return d.reset_index(drop=True)


def energy_consumed(flight: FlightLog, gap_factor: float = 5.0, min_gap_s: float = 0.5) -> EnergyResult:
    p = power_series(flight)
    if len(p) < 2:
        return EnergyResult(None, None, 0.0, 0.0, len(p), float("nan"),
                            ["Energy needs both voltage and current; not available in this log."])
    st = sampling_stats(p["t"].to_numpy(), gap_factor, min_gap_s)
    thr = st["gap_threshold_s"]
    t = p["t"].to_numpy()
    e_j, integ_s, skipped = integrate_trapezoid(t, p["power_w"].to_numpy(), thr)
    q_as, _, _ = integrate_trapezoid(t, p["current_a"].to_numpy(), thr)
    notes = []
    if skipped > 0:
        notes.append(f"{skipped:.1f} s of gaps (> {thr:.2f} s) were not integrated; true consumption is higher.")
    if (p["current_a"] < 0).any():
        notes.append("Negative current samples present (sensor offset or regeneration); integrated as recorded.")
    return EnergyResult(e_j / 3600.0, q_as / 3.6, integ_s, skipped, len(p), thr, notes)


def battery_summary(flight: FlightLog) -> dict[str, float | None]:
    out: dict[str, float | None] = {k: None for k in (
        "voltage_min", "voltage_max", "voltage_start", "voltage_end", "current_max", "current_mean",
        "power_max", "remaining_start", "remaining_end", "remaining_consumed")}
    if flight.has("voltage_v"):
        v = flight.series("voltage_v")["voltage_v"].to_numpy()
        out.update(voltage_min=float(np.nanmin(v)), voltage_max=float(np.nanmax(v)),
                   voltage_start=float(v[0]), voltage_end=float(v[-1]))
    if flight.has("current_a"):
        c = flight.series("current_a")
        out.update(current_max=float(c["current_a"].max()),
                   current_mean=float(c["current_a"].mean()))
    p = power_series(flight)
    if len(p):
        out["power_max"] = float(p["power_w"].max())
    if flight.has("remaining_pct"):
        r = flight.series("remaining_pct")["remaining_pct"].to_numpy()
        out.update(remaining_start=float(r[0]), remaining_end=float(r[-1]),
                   remaining_consumed=float(r[0] - r[-1]))
    return out


def voltage_steps(flight: FlightLog, window_s: float = 1.0, min_step_v: float = 0.5,
                  mad_k: float = 6.0) -> pd.DataFrame:
    """Abrupt voltage changes.

    ΔV_i = V(t_i) - V(t_i - window_s) using the latest sample at or before t_i - window_s.
    A sample is flagged if |ΔV| > max(min_step_v, mad_k · 1.4826 · MAD(ΔV)).
    Returns columns ``t, delta_v, threshold, voltage``.
    """
    cols = ["t", "delta_v", "threshold", "voltage"]
    if not flight.has("voltage_v"):
        return pd.DataFrame(columns=cols)
    s = flight.series("voltage_v")
    t = s["t"].to_numpy()
    v = s["voltage_v"].to_numpy()
    if len(t) < 5:
        return pd.DataFrame(columns=cols)
    j = np.searchsorted(t, t - window_s, side="right") - 1
    valid = j >= 0
    dv = np.full(len(t), np.nan)
    dv[valid] = v[valid] - v[j[valid]]
    # Do not compare across data gaps: the reference sample must be within 2 windows.
    dv[valid & ((t - t[np.clip(j, 0, None)]) > 2 * window_s)] = np.nan
    fin = dv[np.isfinite(dv)]
    if len(fin) < 5:
        return pd.DataFrame(columns=cols)
    mad = float(np.median(np.abs(fin - np.median(fin))))
    thr = max(min_step_v, mad_k * 1.4826 * mad)
    hit = np.isfinite(dv) & (np.abs(dv) > thr)
    return pd.DataFrame({"t": t[hit], "delta_v": dv[hit], "threshold": thr, "voltage": v[hit]})


def remaining_increases(flight: FlightLog, min_increase_pct: float = 5.0) -> pd.DataFrame:
    """Battery-remaining rises during the log (inconsistent with discharge).

    Flags samples where remaining exceeds the running minimum so far by more than
    ``min_increase_pct`` percentage points.
    """
    cols = ["t", "remaining_pct", "running_min", "increase"]
    if not flight.has("remaining_pct"):
        return pd.DataFrame(columns=cols)
    s = flight.series("remaining_pct")
    r = s["remaining_pct"].to_numpy()
    run_min = np.minimum.accumulate(r)
    inc = r - run_min
    hit = inc > min_increase_pct
    return pd.DataFrame({"t": s["t"].to_numpy()[hit], "remaining_pct": r[hit],
                         "running_min": run_min[hit], "increase": inc[hit]})
