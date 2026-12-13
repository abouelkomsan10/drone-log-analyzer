"""Signal and vibration analysis of accelerometer / gyroscope data.

* RMS = sqrt(mean(x²)); std = RMS of the mean-removed signal. For accel_z the RMS
  includes gravity (≈ 9.81 m/s²), so ``std`` is the better vibration indicator.
* Vibration level: |a| (acceleration magnitude) high-pass filtered by subtracting a
  centred moving average (``hp_window_s``), then a moving RMS over ``window_s``.
* Spectrum: Welch power spectral density (Hann window, 50 % overlap, mean removed).
  Welch assumes uniform sampling, so the sampling regularity is checked first.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy import signal as sps

from .telemetry import FlightLog

AXES = {"accel": ("accel_x", "accel_y", "accel_z"), "gyro": ("gyro_x", "gyro_y", "gyro_z")}
STREAM_OF = {"accel": "imu_accel", "gyro": "imu_gyro"}
UNIT_OF = {"accel": "m/s²", "gyro": "rad/s"}


def axis_statistics(flight: FlightLog, group: str, t0: float | None = None,
                    t1: float | None = None) -> pd.DataFrame:
    """Per-axis mean, RMS, std, peak |x|, peak-to-peak over [t0, t1]."""
    rows = []
    df = flight.streams.get(STREAM_OF[group])
    if df is None:
        return pd.DataFrame()
    sel = df
    if t0 is not None:
        sel = sel[sel["t"] >= t0]
    if t1 is not None:
        sel = sel[sel["t"] <= t1]
    for ax in AXES[group]:
        if ax not in sel:
            continue
        x = sel[ax].to_numpy(dtype=float)
        x = x[np.isfinite(x)]
        if len(x) == 0:
            continue
        rows.append({"signal": ax, "unit": UNIT_OF[group], "samples": len(x),
                     "mean": float(x.mean()), "rms": float(np.sqrt(np.mean(x ** 2))),
                     "std": float(x.std(ddof=1)) if len(x) > 1 else 0.0,
                     "peak_abs": float(np.abs(x).max()), "peak_to_peak": float(x.max() - x.min())})
    return pd.DataFrame(rows)


def _time_index(t: np.ndarray) -> pd.TimedeltaIndex:
    return pd.to_timedelta(np.asarray(t, dtype=float), unit="s")


def rolling_stats(t: np.ndarray, x: np.ndarray, window_s: float = 1.0) -> pd.DataFrame:
    """Trailing time-based rolling mean / std / RMS / min / max (irregular sampling safe)."""
    s = pd.Series(np.asarray(x, dtype=float), index=_time_index(t))
    s = s[~s.index.duplicated(keep="first")]
    w = f"{int(round(window_s * 1000))}ms"
    r = s.rolling(w, min_periods=2)
    out = pd.DataFrame({"t": s.index.total_seconds(), "mean": r.mean().to_numpy(),
                        "std": r.std().to_numpy(),
                        "rms": np.sqrt((s ** 2).rolling(w, min_periods=2).mean()).to_numpy(),
                        "min": r.min().to_numpy(), "max": r.max().to_numpy()})
    return out


def vibration_level(flight: FlightLog, window_s: float = 1.0, hp_window_s: float = 1.0) -> pd.DataFrame:
    """High-passed acceleration-magnitude moving RMS. Columns: ``t, vib_rms`` (m/s²)."""
    df = flight.streams.get("imu_accel")
    if df is None or not all(c in df for c in AXES["accel"]):
        return pd.DataFrame(columns=["t", "vib_rms"])
    d = df.dropna(subset=list(AXES["accel"]))
    if len(d) < 10:
        return pd.DataFrame(columns=["t", "vib_rms"])
    mag = np.sqrt((d[list(AXES["accel"])].to_numpy(dtype=float) ** 2).sum(axis=1))
    s = pd.Series(mag, index=_time_index(d["t"].to_numpy()))
    s = s[~s.index.duplicated(keep="first")]
    hp_w = f"{int(round(hp_window_s * 1000))}ms"
    hp = s - s.rolling(hp_w, center=True, min_periods=1).mean()
    w = f"{int(round(window_s * 1000))}ms"
    rms = np.sqrt((hp ** 2).rolling(w, min_periods=3).mean())
    return pd.DataFrame({"t": s.index.total_seconds(), "vib_rms": rms.to_numpy()})


@dataclass
class SpectrumResult:
    ok: bool
    freq: np.ndarray = field(default_factory=lambda: np.empty(0))
    psd: np.ndarray = field(default_factory=lambda: np.empty(0))
    fs: float = float("nan")
    n_samples: int = 0
    nperseg: int = 0
    resampled: bool = False
    segment: tuple[float, float] = (float("nan"), float("nan"))
    jitter_cv: float = float("nan")
    peak_freq: float = float("nan")
    warnings: list[str] = field(default_factory=list)


def longest_continuous_segment(t: np.ndarray, gap_factor: float = 3.0) -> tuple[int, int]:
    """Index range [i0, i1) of the longest run without a gap > gap_factor·median(dt)."""
    if len(t) < 2:
        return 0, len(t)
    dt = np.diff(t)
    pos = dt[dt > 0]
    if len(pos) == 0:
        return 0, len(t)
    breaks = np.where(dt > gap_factor * np.median(pos))[0]
    bounds = np.concatenate(([0], breaks + 1, [len(t)]))
    lengths = np.diff(bounds)
    k = int(np.argmax(lengths))
    return int(bounds[k]), int(bounds[k + 1])


def welch_spectrum(t: np.ndarray, x: np.ndarray, nperseg: int = 256, max_jitter_cv: float = 0.05,
                   min_segments: int = 4) -> SpectrumResult:
    """Welch PSD with sampling checks.

    1. Non-finite samples removed, data sorted.
    2. Longest continuous segment (no gaps) is used; a warning names the excluded time.
    3. If the timestamp jitter (CV of Δt) exceeds ``max_jitter_cv`` the segment is linearly
       resampled onto a uniform grid at the median rate (marked ``resampled=True``).
    4. At least ``min_segments`` · nperseg / 2 samples are required.
    """
    t = np.asarray(t, dtype=float)
    x = np.asarray(x, dtype=float)
    ok = np.isfinite(t) & np.isfinite(x)
    t, x = t[ok], x[ok]
    order = np.argsort(t, kind="stable")
    t, x = t[order], x[order]
    keep = np.concatenate(([True], np.diff(t) > 0)) if len(t) else np.array([], dtype=bool)
    t, x = t[keep], x[keep]
    res = SpectrumResult(ok=False, nperseg=nperseg)
    if len(t) < 16:
        res.warnings.append("Too few samples for spectral analysis.")
        return res
    i0, i1 = longest_continuous_segment(t)
    if i1 - i0 < len(t):
        res.warnings.append(f"Data gaps present: using the longest continuous segment "
                            f"({t[i0]:.1f}–{t[i1 - 1]:.1f} s) of {t[-1] - t[0]:.1f} s.")
    t, x = t[i0:i1], x[i0:i1]
    dt = np.diff(t)
    med = float(np.median(dt))
    fs = 1.0 / med
    cv = float(np.std(dt) / np.mean(dt))
    res.fs, res.jitter_cv, res.segment = fs, cv, (float(t[0]), float(t[-1]))
    need = int(min_segments * nperseg / 2)
    if len(t) < need:
        res.warnings.append(f"Insufficient data: {len(t)} samples, need ≥ {need} for nperseg={nperseg}. "
                            "Select a longer time range or a smaller segment length.")
        return res
    if cv > max_jitter_cv:
        grid = np.arange(t[0], t[-1], med)
        x = np.interp(grid, t, x)
        res.resampled = True
        res.warnings.append(f"Irregular sampling (Δt CV = {cv:.2f} > {max_jitter_cv}); data linearly "
                            f"resampled to {fs:.1f} Hz before Welch. Treat the spectrum as approximate.")
    freq, psd = sps.welch(x, fs=fs, window="hann", nperseg=nperseg, noverlap=nperseg // 2,
                          detrend="constant", scaling="density")
    res.ok = True
    res.freq, res.psd, res.n_samples = freq, psd, len(x)
    if len(psd) > 1:
        res.peak_freq = float(freq[1:][np.argmax(psd[1:])])  # ignore the DC bin
    res.warnings.append(f"Frequency resolution {fs / nperseg:.2f} Hz; content above the Nyquist "
                        f"frequency ({fs / 2:.1f} Hz) cannot be resolved and may alias to lower frequencies.")
    return res
