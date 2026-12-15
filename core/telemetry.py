"""Canonical telemetry data model and processing pipeline.

Every supported input format (PX4 ULog, CSV) is converted into a :class:`FlightLog`:
a set of *streams*, each a :class:`pandas.DataFrame` with a ``t`` column (seconds since
the start of the log) and one or more canonical signal columns in SI units.

Design rules (see docs/DATA_SCHEMA.md):

* Streams keep the **original samples**. The only changes applied are documented unit
  conversions, sorting by time, and removal of *exact* duplicate rows (counted).
* Nothing is interpolated here. Analyses that need a uniform grid (spectra, ML windows)
  do it themselves and mark their output as derived.
* Signals that are not present in the source are simply absent - never fabricated.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class SignalSpec:
    """Metadata of a canonical signal."""

    name: str
    stream: str
    unit: str
    label: str
    group: str


# Registry of canonical signals. Units are SI unless stated.
SIGNALS: dict[str, SignalSpec] = {
    s.name: s
    for s in [
        SignalSpec("alt_rel_m", "position", "m", "Relative altitude", "altitude"),
        SignalSpec("speed_h_mps", "position", "m/s", "Horizontal speed", "speed"),
        SignalSpec("speed_v_mps", "position", "m/s", "Vertical speed (up +)", "speed"),
        SignalSpec("voltage_v", "battery", "V", "Battery voltage", "battery"),
        SignalSpec("current_a", "battery", "A", "Battery current", "battery"),
        SignalSpec("remaining_pct", "battery", "%", "Battery remaining", "battery"),
        SignalSpec("battery_temp_c", "battery", "°C", "Battery temperature", "temperature"),
        SignalSpec("accel_x", "imu_accel", "m/s²", "Acceleration X", "acceleration"),
        SignalSpec("accel_y", "imu_accel", "m/s²", "Acceleration Y", "acceleration"),
        SignalSpec("accel_z", "imu_accel", "m/s²", "Acceleration Z", "acceleration"),
        SignalSpec("gyro_x", "imu_gyro", "rad/s", "Angular velocity X", "angular_velocity"),
        SignalSpec("gyro_y", "imu_gyro", "rad/s", "Angular velocity Y", "angular_velocity"),
        SignalSpec("gyro_z", "imu_gyro", "rad/s", "Angular velocity Z", "angular_velocity"),
        SignalSpec("gps_fix", "gps", "type", "GPS fix type", "gps"),
        SignalSpec("gps_sats", "gps", "count", "GPS satellites used", "gps"),
        SignalSpec("gps_eph_m", "gps", "m", "GPS horizontal accuracy (EPH)", "gps"),
        SignalSpec("temp_c", "environment", "°C", "Sensor temperature", "temperature"),
        SignalSpec("armed", "state", "bool", "Armed", "state"),
        SignalSpec("landed", "state", "bool", "Landed", "state"),
    ]
}

STREAMS: tuple[str, ...] = (
    "position", "battery", "imu_accel", "imu_gyro", "gps", "environment", "state",
)

# Syslog-style levels used by PX4 logged messages (0 = emergency ... 7 = debug).
LEVEL_NAMES = {0: "EMERGENCY", 1: "ALERT", 2: "CRITICAL", 3: "ERROR",
               4: "WARNING", 5: "NOTICE", 6: "INFO", 7: "DEBUG"}
WARNING_LEVEL = 4  # messages with level <= 4 are counted as warnings/errors
MAX_TIME_SPREAD_S = 86_400.0  # samples further than this from a stream's median time are corrupt


@dataclass
class FieldMapping:
    """Documents where a canonical signal came from and how it was converted."""

    canonical: str
    source: str
    conversion: str


@dataclass
class FlightLog:
    """A parsed flight log in canonical form."""

    name: str
    source_type: str  # "ulog" | "csv"
    streams: dict[str, pd.DataFrame]
    messages: pd.DataFrame = field(default_factory=lambda: empty_messages())
    field_map: list[FieldMapping] = field(default_factory=list)
    metadata: dict[str, str] = field(default_factory=dict)
    preprocessing: list[str] = field(default_factory=list)
    is_synthetic: bool = False
    ground_truth: pd.DataFrame | None = None  # synthetic only: t_start, t_end, kind, signal
    source_sha256: str = ""

    # ------------------------------------------------------------------ helpers
    def has(self, signal: str) -> bool:
        spec = SIGNALS.get(signal)
        if spec is None:
            return False
        df = self.streams.get(spec.stream)
        return df is not None and signal in df.columns and df[signal].notna().any()

    def series(self, signal: str) -> pd.DataFrame:
        """Return ``[t, signal]`` rows where the signal is recorded (non-NaN)."""
        spec = SIGNALS[signal]
        df = self.streams.get(spec.stream)
        if df is None or signal not in df.columns:
            return pd.DataFrame({"t": pd.Series(dtype=float), signal: pd.Series(dtype=float)})
        out = df.loc[df[signal].notna(), ["t", signal]]
        return out.reset_index(drop=True)

    def available_signals(self) -> list[str]:
        return [s for s in SIGNALS if self.has(s)]

    @property
    def t_start(self) -> float:
        starts = [df["t"].min() for df in self.streams.values() if len(df)]
        return float(min(starts)) if starts else 0.0

    @property
    def t_end(self) -> float:
        ends = [df["t"].max() for df in self.streams.values() if len(df)]
        return float(max(ends)) if ends else 0.0

    @property
    def log_id(self) -> str:
        return f"{self.name}:{self.source_sha256[:12]}"


def empty_messages() -> pd.DataFrame:
    return pd.DataFrame({
        "t": pd.Series(dtype=float),
        "level": pd.Series(dtype=int),
        "level_name": pd.Series(dtype=str),
        "text": pd.Series(dtype=str),
    })


# ---------------------------------------------------------------------------
# Pipeline steps
# ---------------------------------------------------------------------------

def normalize_stream(df: pd.DataFrame, stream: str, notes: list[str]) -> pd.DataFrame:
    """Sort by time, drop rows without time, drop exact duplicate rows.

    Duplicate *timestamps* with different values are kept (and reported by
    :func:`quality_report`) because we cannot know which sample is correct.
    """
    df = df.copy()
    df["t"] = pd.to_numeric(df["t"], errors="coerce")
    n0 = len(df)
    df = df[np.isfinite(df["t"].to_numpy(dtype=float))]
    if len(df) < n0:
        notes.append(f"{stream}: removed {n0 - len(df)} rows with missing/invalid timestamp")
    # Corrupted files can carry absurd timestamps (e.g. -7e10 s). A flight log never spans more
    # than a day, so samples further than MAX_TIME_SPREAD_S from the stream median are dropped.
    if len(df):
        med = float(np.median(df["t"].to_numpy(dtype=float)))
        far = (df["t"] - med).abs() > MAX_TIME_SPREAD_S
        if far.any():
            notes.append(f"{stream}: removed {int(far.sum())} rows with implausible timestamps "
                         f"(> {MAX_TIME_SPREAD_S / 3600:.0f} h from the stream median; corrupted data)")
            df = df[~far]
    if not df["t"].is_monotonic_increasing:
        n_back = int((np.diff(df["t"].to_numpy()) < 0).sum())
        notes.append(f"{stream}: {n_back} out-of-order timestamps; rows sorted by time")
        df = df.sort_values("t", kind="stable")
    n1 = len(df)
    df = df.drop_duplicates()
    if len(df) < n1:
        notes.append(f"{stream}: removed {n1 - len(df)} exact duplicate rows")
    # Keep only rows with at least one recorded value besides time.
    value_cols = [c for c in df.columns if c != "t"]
    if value_cols:
        df = df[df[value_cols].notna().any(axis=1)]
    return df.reset_index(drop=True)


def sampling_stats(t: np.ndarray | pd.Series, gap_factor: float = 5.0,
                   min_gap_s: float = 0.5) -> dict[str, float]:
    """Sampling-rate statistics of a time vector (seconds).

    A gap is an interval longer than ``max(gap_factor * median_dt, min_gap_s)``.
    """
    t = np.asarray(t, dtype=float)
    t = t[np.isfinite(t)]
    out = {"samples": float(len(t)), "duration_s": np.nan, "median_dt_s": np.nan,
           "rate_hz": np.nan, "jitter_cv": np.nan, "gaps": 0.0, "gap_time_s": 0.0,
           "max_gap_s": 0.0, "duplicate_timestamps": 0.0, "coverage_pct": np.nan,
           "gap_threshold_s": np.nan}
    if len(t) < 2:
        return out
    t = np.sort(t)
    dt = np.diff(t)
    out["duplicate_timestamps"] = float((dt == 0).sum())
    pos = dt[dt > 0]
    if len(pos) == 0:
        return out
    med = float(np.median(pos))
    thr = max(gap_factor * med, min_gap_s)
    gaps = dt[dt > thr]
    duration = float(t[-1] - t[0])
    out.update(
        duration_s=duration,
        median_dt_s=med,
        rate_hz=1.0 / med,
        jitter_cv=float(np.std(pos) / np.mean(pos)),
        gaps=float(len(gaps)),
        gap_time_s=float(gaps.sum()),
        max_gap_s=float(dt.max()),
        coverage_pct=100.0 * (1.0 - float(gaps.sum()) / duration) if duration > 0 else np.nan,
        gap_threshold_s=thr,
    )
    return out


def find_gaps(t: np.ndarray | pd.Series, gap_factor: float = 5.0,
              min_gap_s: float = 0.5) -> pd.DataFrame:
    """Return intervals without samples: columns ``t_start, t_end, duration_s``."""
    t = np.sort(np.asarray(t, dtype=float))
    cols = {"t_start": [], "t_end": [], "duration_s": []}
    if len(t) < 3:
        return pd.DataFrame(cols)
    dt = np.diff(t)
    pos = dt[dt > 0]
    if len(pos) == 0:
        return pd.DataFrame(cols)
    thr = max(gap_factor * float(np.median(pos)), min_gap_s)
    idx = np.where(dt > thr)[0]
    return pd.DataFrame({"t_start": t[idx], "t_end": t[idx + 1], "duration_s": dt[idx]})


def quality_report(flight: FlightLog) -> pd.DataFrame:
    """Per-stream data-quality table (samples, rate, jitter, gaps, missing values)."""
    rows = []
    for stream in STREAMS:
        df = flight.streams.get(stream)
        if df is None or df.empty:
            continue
        st = sampling_stats(df["t"].to_numpy())
        value_cols = [c for c in df.columns if c != "t"]
        cells = df[value_cols].size if value_cols else 0
        missing = int(df[value_cols].isna().sum().sum()) if value_cols else 0
        numeric = df[value_cols].select_dtypes("number").to_numpy(dtype=float) if value_cols else np.empty(0)
        nonfinite = int(np.isinf(numeric).sum()) if numeric.size else 0
        rows.append({
            "stream": stream,
            "signals": ", ".join(value_cols),
            "samples": int(st["samples"]),
            "duration_s": st["duration_s"],
            "rate_hz": st["rate_hz"],
            "jitter_cv": st["jitter_cv"],
            "gaps": int(st["gaps"]),
            "gap_time_s": st["gap_time_s"],
            "max_gap_s": st["max_gap_s"],
            "coverage_pct": st["coverage_pct"],
            "duplicate_timestamps": int(st["duplicate_timestamps"]),
            "missing_values_pct": 100.0 * missing / cells if cells else 0.0,
            "non_finite_values": nonfinite,
        })
    return pd.DataFrame(rows)


def build_flight(name: str, source_type: str, raw_streams: dict[str, pd.DataFrame],
                 **kwargs) -> FlightLog:
    """Run the normalisation pipeline over raw canonical streams."""
    notes: list[str] = list(kwargs.pop("preprocessing", []))
    streams: dict[str, pd.DataFrame] = {}
    for stream, df in raw_streams.items():
        if df is None or df.empty or "t" not in df.columns:
            continue
        norm = normalize_stream(df, stream, notes)
        if len(norm):
            streams[stream] = norm
    msgs = kwargs.get("messages")
    if msgs is not None and len(msgs) and streams:
        lo = min(float(d["t"].min()) for d in streams.values()) - 60.0
        hi = max(float(d["t"].max()) for d in streams.values()) + 60.0
        inside = msgs["t"].between(lo, hi)
        if not inside.all():
            notes.append(f"messages: removed {int((~inside).sum())} with timestamps outside the data time span")
            kwargs["messages"] = msgs[inside].reset_index(drop=True)
    return FlightLog(name=name, source_type=source_type, streams=streams,
                     preprocessing=notes, **kwargs)


def shift_time_origin(streams: dict[str, pd.DataFrame], messages: pd.DataFrame,
                      t0: float) -> None:
    """Subtract ``t0`` from every time column in place."""
    for df in streams.values():
        df["t"] = df["t"] - t0
    if len(messages):
        messages["t"] = messages["t"] - t0


def step_intervals(t: Iterable[float], values: Iterable[float], t_end: float,
                   target: float = 1.0) -> list[tuple[float, float]]:
    """Intervals where a sampled state equals ``target`` (zero-order hold).

    A state sample is assumed valid until the next sample (PX4 publishes state topics
    on change and periodically). The last sample holds until ``t_end``.
    """
    t = np.asarray(list(t), dtype=float)
    v = np.asarray(list(values), dtype=float)
    out: list[tuple[float, float]] = []
    if len(t) == 0:
        return out
    order = np.argsort(t, kind="stable")
    t, v = t[order], v[order]
    start = None
    for i in range(len(t)):
        on = v[i] == target
        if on and start is None:
            start = t[i]
        elif not on and start is not None:
            out.append((start, t[i]))
            start = None
    if start is not None:
        out.append((start, max(t_end, start)))
    return out
