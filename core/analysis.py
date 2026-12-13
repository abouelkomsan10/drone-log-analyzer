"""One-call analysis bundle shared by the UI pages, the comparison and the reports.

Using a single function guarantees that report values equal the values shown in the app.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import anomalies as an
from . import battery
from .flight_metrics import AirborneInfo, Metric, airborne_intervals, summary_metrics
from .signal_analysis import axis_statistics
from .telemetry import FlightLog, quality_report


@dataclass
class FlightAnalysis:
    flight: FlightLog
    config: an.DetectionConfig
    airborne: AirborneInfo
    metrics: dict[str, Metric]
    energy: battery.EnergyResult
    battery: dict[str, float | None]
    detection: an.DetectionResult
    quality: pd.DataFrame
    accel_stats: pd.DataFrame
    gyro_stats: pd.DataFrame
    evaluation: pd.DataFrame | None

    @property
    def vibration_median(self) -> float | None:
        return self.detection.vib_baseline

    def coverage_pct(self) -> float | None:
        q = self.quality
        if q.empty:
            return None
        q = q[q["stream"] != "state"]
        vals = q["coverage_pct"].dropna()
        return float(vals.min()) if len(vals) else None


def analyze(flight: FlightLog, cfg: an.DetectionConfig | None = None) -> FlightAnalysis:
    cfg = cfg or an.DetectionConfig()
    det = an.detect_all(flight, cfg)
    energy = battery.energy_consumed(flight, cfg.gap_factor, cfg.min_gap_s)
    air = airborne_intervals(flight)
    t0, t1 = (air.intervals[0][0], air.intervals[-1][1]) if air.intervals else (None, None)
    evaluation = None
    if flight.ground_truth is not None and len(flight.ground_truth):
        evaluation = an.evaluate(det, flight.ground_truth, flight.t_start, flight.t_end)
    return FlightAnalysis(
        flight=flight, config=cfg, airborne=air,
        metrics=summary_metrics(flight, det.count(), energy.energy_wh),
        energy=energy, battery=battery.battery_summary(flight), detection=det,
        quality=quality_report(flight),
        accel_stats=axis_statistics(flight, "accel", t0, t1),
        gyro_stats=axis_statistics(flight, "gyro", t0, t1),
        evaluation=evaluation,
    )


def _airborne_values(a: FlightAnalysis, signal: str) -> np.ndarray:
    f = a.flight
    if not f.has(signal):
        return np.empty(0)
    s = f.series(signal)
    v = s[signal].to_numpy(dtype=float)
    if a.airborne.intervals:
        m = a.airborne.mask(s["t"].to_numpy())
        if m.any():
            v = v[m]
    return v[np.isfinite(v)]
