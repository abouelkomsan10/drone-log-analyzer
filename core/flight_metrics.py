"""Flight summary metrics. Unavailable metrics are returned as ``None`` (shown as N/A)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .telemetry import WARNING_LEVEL, FlightLog, step_intervals

ALT_THRESHOLD_M = 1.0  # fallback airborne estimate when no land detector is logged


@dataclass
class Metric:
    key: str
    value: float | None
    unit: str
    note: str = ""

    def fmt(self, digits: int = 1) -> str:
        if self.value is None or (isinstance(self.value, float) and not np.isfinite(self.value)):
            return "N/A"
        if self.unit in ("count",):
            return f"{int(self.value)}"
        return f"{self.value:,.{digits}f} {self.unit}".strip()


@dataclass
class AirborneInfo:
    intervals: list[tuple[float, float]]
    method: str  # "land_detector" | "altitude_threshold" | "unavailable"

    @property
    def duration_s(self) -> float | None:
        if self.method == "unavailable":
            return None
        return float(sum(b - a for a, b in self.intervals))

    def mask(self, t: np.ndarray) -> np.ndarray:
        """Half-open [start, end): at ``end`` the state has already changed (zero-order hold)."""
        m = np.zeros(len(t), dtype=bool)
        for a, b in self.intervals:
            m |= (t >= a) & (t < b)
        return m


def airborne_intervals(flight: FlightLog) -> AirborneInfo:
    """Airborne time from the land detector; fallback: relative altitude > 1 m."""
    if flight.has("landed"):
        s = flight.series("landed")
        iv = step_intervals(s["t"], s["landed"], flight.t_end, target=0.0)
        return AirborneInfo(iv, "land_detector")
    if flight.has("alt_rel_m"):
        s = flight.series("alt_rel_m")
        t = s["t"].to_numpy()
        above = s["alt_rel_m"].to_numpy() > ALT_THRESHOLD_M
        iv: list[tuple[float, float]] = []
        start = None
        for i in range(len(t)):
            if above[i] and start is None:
                start = t[i]
            elif not above[i] and start is not None:
                iv.append((start, t[i]))
                start = None
        if start is not None:
            iv.append((start, t[-1]))
        return AirborneInfo(iv, "altitude_threshold")
    return AirborneInfo([], "unavailable")


def _stat(flight: FlightLog, signal: str, fn, airborne: AirborneInfo | None = None) -> float | None:
    if not flight.has(signal):
        return None
    s = flight.series(signal)
    v = s[signal].to_numpy(dtype=float)
    if airborne is not None and airborne.method != "unavailable" and airborne.intervals:
        m = airborne.mask(s["t"].to_numpy())
        if m.any():
            v = v[m]
    v = v[np.isfinite(v)]
    return float(fn(v)) if len(v) else None


def time_weighted_mean(t: np.ndarray, v: np.ndarray) -> float | None:
    """Trapezoidal time-weighted mean; robust to irregular sampling."""
    ok = np.isfinite(t) & np.isfinite(v)
    t, v = t[ok], v[ok]
    if len(t) < 2 or t[-1] <= t[0]:
        return float(v.mean()) if len(v) else None
    return float(np.trapezoid(v, t) / (t[-1] - t[0]))


def summary_metrics(flight: FlightLog, n_anomalies: int | None = None,
                    energy_wh: float | None = None) -> dict[str, Metric]:
    air = airborne_intervals(flight)
    m: dict[str, Metric] = {}
    m["log_duration"] = Metric("log_duration", flight.t_end - flight.t_start if flight.streams else None, "s",
                               "first to last sample over all streams")
    air_note = {"land_detector": "time with landed = 0 (land detector)",
                "altitude_threshold": f"ESTIMATE: relative altitude > {ALT_THRESHOLD_M:g} m (no land detector)",
                "unavailable": "no land detector or altitude"}[air.method]
    m["airborne_duration"] = Metric("airborne_duration", air.duration_s, "s", air_note)
    scope = "airborne samples" if air.intervals else "all samples"
    m["max_altitude"] = Metric("max_altitude", _stat(flight, "alt_rel_m", np.max), "m", "relative to take-off")
    m["avg_altitude"] = Metric("avg_altitude", _stat(flight, "alt_rel_m", np.mean, air), "m",
                               f"sample mean over {scope}")
    m["max_speed_h"] = Metric("max_speed_h", _stat(flight, "speed_h_mps", np.max), "m/s")
    m["avg_speed_h"] = Metric("avg_speed_h", _stat(flight, "speed_h_mps", np.mean, air), "m/s",
                              f"sample mean over {scope}")
    if flight.has("remaining_pct"):
        r = flight.series("remaining_pct")["remaining_pct"].to_numpy()
        m["battery_start"] = Metric("battery_start", float(r[0]), "%", "first recorded value")
        m["battery_end"] = Metric("battery_end", float(r[-1]), "%", "last recorded value")
    else:
        m["battery_start"] = Metric("battery_start", None, "%")
        m["battery_end"] = Metric("battery_end", None, "%")
    m["energy"] = Metric("energy", energy_wh, "Wh", "∫ V·I dt (trapezoidal, gaps excluded)")
    n_warn = int((flight.messages["level"] <= WARNING_LEVEL).sum()) if len(flight.messages) else 0
    m["warnings"] = Metric("warnings", float(n_warn), "count", "logged messages with level WARNING or higher")
    m["anomalies"] = Metric("anomalies", None if n_anomalies is None else float(n_anomalies), "count",
                            "rule-based + ML findings (excluding recorded messages)")
    return m


def signal_stats(t: np.ndarray, v: np.ndarray) -> dict[str, float]:
    """min / max / mean / median / std / samples / rate of a signal."""
    ok = np.isfinite(v)
    vv = v[ok]
    out = {"samples": int(len(v)), "missing": int((~ok).sum())}
    if len(vv):
        out.update(min=float(vv.min()), max=float(vv.max()), mean=float(vv.mean()),
                   median=float(np.median(vv)), std=float(vv.std(ddof=1)) if len(vv) > 1 else 0.0)
    else:
        out.update(min=np.nan, max=np.nan, mean=np.nan, median=np.nan, std=np.nan)
    dt = np.diff(np.asarray(t, dtype=float))
    dt = dt[dt > 0]
    out["rate_hz"] = float(1.0 / np.median(dt)) if len(dt) else np.nan
    return out


def state_transitions(flight: FlightLog) -> pd.DataFrame:
    """List of armed/landed changes: t, signal, from, to."""
    rows = []
    for sig in ("armed", "landed"):
        if not flight.has(sig):
            continue
        s = flight.series(sig)
        v = s[sig].to_numpy()
        t = s["t"].to_numpy()
        rows.append({"t": float(t[0]), "signal": sig, "from": None, "to": int(v[0])})
        idx = np.where(np.diff(v) != 0)[0] + 1
        for i in idx:
            rows.append({"t": float(t[i]), "signal": sig, "from": int(v[i - 1]), "to": int(v[i])})
    out = pd.DataFrame(rows, columns=["t", "signal", "from", "to"]).sort_values("t", kind="stable")
    out["from"] = out["from"].astype("Int64")
    out["to"] = out["to"].astype("Int64")
    return out.reset_index(drop=True)
