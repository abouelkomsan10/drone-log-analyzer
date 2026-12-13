"""Explainable anomaly detection for retrospective flight-log investigation.

Two families of detectors:

1. **Rule-based / statistical** (deterministic, documented thresholds):
   ``voltage_step``, ``telemetry_gap``, ``invalid_value``, ``high_vibration``,
   ``alt_rate_mismatch``, ``remaining_increase``.
2. **Machine learning**: Isolation Forest on per-window features, with a robust z-score
   explanation of the most unusual features of each flagged window.

Recorded system warnings (``recorded_message``) are kept as a separate category: they
are what the flight software itself logged, not inferences made by this tool.

No finding is a confirmed failure. Each finding carries a threshold/baseline, evidence,
a suggested investigation and its limitations (texts in locales/*.json).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import RobustScaler

from . import battery
from .flight_metrics import airborne_intervals
from .signal_analysis import vibration_level
from .telemetry import SIGNALS, WARNING_LEVEL, FlightLog, find_gaps

CATEGORIES = ("recorded", "data_quality", "statistical", "ml")

# Physical plausibility bounds (not sensor specifications). Finite values outside these
# bounds are flagged as invalid. Chosen generously for small civilian multirotors.
PLAUSIBLE: dict[str, tuple[float, float]] = {
    "alt_rel_m": (-200.0, 10000.0),
    "speed_h_mps": (0.0, 150.0),
    "speed_v_mps": (-100.0, 100.0),
    "voltage_v": (0.0, 100.0),
    "current_a": (-100.0, 500.0),
    "remaining_pct": (0.0, 100.0),
    "battery_temp_c": (-60.0, 125.0),
    "accel_x": (-160.0, 160.0), "accel_y": (-160.0, 160.0), "accel_z": (-160.0, 160.0),  # ~±16 g
    "gyro_x": (-35.0, 35.0), "gyro_y": (-35.0, 35.0), "gyro_z": (-35.0, 35.0),  # ~±2000 °/s
    "gps_sats": (0.0, 64.0),
    "gps_eph_m": (0.0, 10000.0),
    "temp_c": (-60.0, 125.0),
}

ML_FEATURES: dict[str, str] = {
    "accel_vib": "std of |acceleration| in window (m/s²)",
    "gyro_rms": "RMS of |angular velocity| in window (rad/s)",
    "voltage_delta": "voltage change across window (V)",
    "current_mean": "mean current (A)",
    "alt_vz_residual": "|d(altitude)/dt - vertical speed| (m/s)",
    "speed_h_mean": "mean horizontal speed (m/s)",
    "alt_mean": "mean relative altitude (m)",
    "speed_v_mean": "mean vertical speed (m/s)",
}
DEFAULT_ML_FEATURES = ("accel_vib", "gyro_rms", "voltage_delta", "current_mean", "alt_vz_residual")


@dataclass
class DetectionConfig:
    voltage_window_s: float = 1.0
    voltage_min_step_v: float = 0.5
    voltage_mad_k: float = 6.0
    gap_factor: float = 5.0
    min_gap_s: float = 0.5
    vib_window_s: float = 1.0
    vib_factor: float = 3.0
    alt_rate_window_s: float = 1.0
    alt_rate_tolerance_mps: float = 3.0
    remaining_increase_pct: float = 5.0
    merge_gap_s: float = 1.0
    ml_enabled: bool = True
    ml_window_s: float = 1.0
    ml_features: tuple[str, ...] = DEFAULT_ML_FEATURES
    ml_contamination: float = 0.02
    ml_n_estimators: int = 200
    ml_random_state: int = 42
    ml_airborne_only: bool = True

    def key(self) -> str:
        return repr(sorted(asdict(self).items()))


@dataclass
class Anomaly:
    t_start: float
    t_end: float
    kind: str
    category: str
    method: str
    signal: str
    observed: float
    unit: str
    threshold: float | None = None
    baseline: float | None = None
    params: dict = field(default_factory=dict)

    @property
    def duration_s(self) -> float:
        return self.t_end - self.t_start


@dataclass
class DetectionResult:
    anomalies: list[Anomaly]
    ml_windows: pd.DataFrame  # per-window features + score + flag (may be empty)
    ml_info: dict
    vibration: pd.DataFrame
    vib_baseline: float | None

    def frame(self) -> pd.DataFrame:
        cols = ["t_start", "t_end", "kind", "category", "method", "signal", "observed", "unit",
                "threshold", "baseline"]
        if not self.anomalies:
            return pd.DataFrame(columns=cols + ["params"])
        return pd.DataFrame([{**{c: getattr(a, c) for c in cols}, "params": a.params}
                             for a in self.anomalies])

    def count(self, include_recorded: bool = False) -> int:
        return sum(1 for a in self.anomalies if include_recorded or a.category != "recorded")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def merge_times(t: np.ndarray, max_gap: float) -> list[tuple[int, int]]:
    """Group sorted flag times into runs; returns index ranges [i0, i1] (inclusive)."""
    if len(t) == 0:
        return []
    breaks = np.where(np.diff(t) > max_gap)[0]
    starts = np.concatenate(([0], breaks + 1))
    ends = np.concatenate((breaks, [len(t) - 1]))
    return list(zip(starts.tolist(), ends.tolist()))


def _near_transition(t: float, transitions: list[float], tol: float = 3.0) -> bool:
    return any(abs(t - x) <= tol for x in transitions)


# ---------------------------------------------------------------------------
# Rule-based detectors
# ---------------------------------------------------------------------------

def detect_voltage_steps(flight: FlightLog, cfg: DetectionConfig) -> list[Anomaly]:
    hits = battery.voltage_steps(flight, cfg.voltage_window_s, cfg.voltage_min_step_v, cfg.voltage_mad_k)
    out = []
    if hits.empty:
        return out
    t = hits["t"].to_numpy()
    for i0, i1 in merge_times(t, cfg.merge_gap_s):
        seg = hits.iloc[i0:i1 + 1]
        k = int(np.argmax(np.abs(seg["delta_v"].to_numpy())))
        dv = float(seg["delta_v"].iloc[k])
        out.append(Anomaly(float(t[i0]) - cfg.voltage_window_s, float(t[i1]), "voltage_step", "statistical",
                           "rule", "voltage_v", dv, "V", float(seg["threshold"].iloc[0]),
                           params={"window": cfg.voltage_window_s, "dv": dv,
                                   "v": float(seg["voltage"].iloc[k]), "n": len(seg)}))
    return out


def detect_gaps(flight: FlightLog, cfg: DetectionConfig) -> list[Anomaly]:
    out = []
    for stream, df in flight.streams.items():
        if stream == "state":  # state topics are published on change: irregular by design
            continue
        g = find_gaps(df["t"].to_numpy(), cfg.gap_factor, cfg.min_gap_s)
        if g.empty:
            continue
        dt = np.diff(np.sort(df["t"].to_numpy()))
        med = float(np.median(dt[dt > 0])) if (dt > 0).any() else float("nan")
        thr = max(cfg.gap_factor * med, cfg.min_gap_s)
        for r in g.itertuples():
            out.append(Anomaly(float(r.t_start), float(r.t_end), "telemetry_gap", "data_quality", "rule",
                               stream, float(r.duration_s), "s", thr, med,
                               params={"stream": stream, "dur": float(r.duration_s), "med": med,
                                       "factor": cfg.gap_factor}))
    return out


def detect_invalid_values(flight: FlightLog, cfg: DetectionConfig) -> list[Anomaly]:
    out = []
    for sig, (lo, hi) in PLAUSIBLE.items():
        spec = SIGNALS[sig]
        df = flight.streams.get(spec.stream)
        if df is None or sig not in df:
            continue
        v = df[sig].to_numpy(dtype=float)
        t = df["t"].to_numpy()
        bad = np.isinf(v) | (np.isfinite(v) & ((v < lo) | (v > hi)))
        if not bad.any():
            continue
        tb, vb = t[bad], v[bad]
        for i0, i1 in merge_times(tb, cfg.merge_gap_s):
            seg = vb[i0:i1 + 1]
            worst = float(seg[np.argmax(np.abs(np.nan_to_num(seg, posinf=1e300, neginf=-1e300)))])
            out.append(Anomaly(float(tb[i0]), float(tb[i1]), "invalid_value", "data_quality", "rule", sig,
                               worst, spec.unit, None, None,
                               params={"lo": lo, "hi": hi, "n": int(i1 - i0 + 1), "value": worst}))
    return out


def detect_high_vibration(flight: FlightLog, cfg: DetectionConfig) -> tuple[list[Anomaly], pd.DataFrame, float | None]:
    vib = vibration_level(flight, cfg.vib_window_s)
    if vib.empty or vib["vib_rms"].notna().sum() < 10:
        return [], vib, None
    air = airborne_intervals(flight)
    t = vib["t"].to_numpy()
    r = vib["vib_rms"].to_numpy()
    in_air = air.mask(t) if air.intervals else np.ones(len(t), dtype=bool)
    base_vals = r[in_air & np.isfinite(r)]
    if len(base_vals) < 10:
        return [], vib, None
    baseline = float(np.median(base_vals))
    thr = cfg.vib_factor * baseline
    hit = in_air & np.isfinite(r) & (r > thr)
    transitions = [x for iv in air.intervals for x in iv] if air.method == "land_detector" else []
    out = []
    th, rh = t[hit], r[hit]
    for i0, i1 in merge_times(th, cfg.merge_gap_s):
        peak = float(rh[i0:i1 + 1].max())
        out.append(Anomaly(float(th[i0]) - cfg.vib_window_s, float(th[i1]), "high_vibration", "statistical", "rule",
                           "accel_xyz", peak, "m/s²", thr, baseline,
                           params={"peak": peak, "base": baseline, "factor": cfg.vib_factor,
                                   "ratio": peak / baseline if baseline > 0 else float("inf"),
                                   "near_transition": _near_transition(float(th[i0]), transitions)
                                   or _near_transition(float(th[i1]), transitions)}))
    return out, vib, baseline


def alt_rate_residual(flight: FlightLog, window_s: float) -> pd.DataFrame:
    """|Δalt/Δt - mean(vz)| over a trailing window on the position stream."""
    df = flight.streams.get("position")
    if df is None or "alt_rel_m" not in df or "speed_v_mps" not in df:
        return pd.DataFrame(columns=["t", "residual", "alt_rate", "vz"])
    d = df.dropna(subset=["alt_rel_m", "speed_v_mps"])
    t = d["t"].to_numpy()
    a = d["alt_rel_m"].to_numpy()
    vz = d["speed_v_mps"].to_numpy()
    if len(t) < 5:
        return pd.DataFrame(columns=["t", "residual", "alt_rate", "vz"])
    j = np.searchsorted(t, t - window_s, side="right") - 1
    ok = (j >= 0)
    jj = np.clip(j, 0, None)
    span = t - t[jj]
    ok &= (span > 0.5 * window_s) & (span < 2.0 * window_s)
    rate = np.full(len(t), np.nan)
    vzm = np.full(len(t), np.nan)
    rate[ok] = (a[ok] - a[jj[ok]]) / span[ok]
    vzm[ok] = 0.5 * (vz[ok] + vz[jj[ok]])
    return pd.DataFrame({"t": t, "residual": np.abs(rate - vzm), "alt_rate": rate, "vz": vzm})


def detect_alt_rate_mismatch(flight: FlightLog, cfg: DetectionConfig) -> list[Anomaly]:
    res = alt_rate_residual(flight, cfg.alt_rate_window_s)
    if res.empty:
        return []
    hit = res["residual"].to_numpy() > cfg.alt_rate_tolerance_mps
    h = res[hit]
    out = []
    t = h["t"].to_numpy()
    for i0, i1 in merge_times(t, cfg.merge_gap_s):
        seg = h.iloc[i0:i1 + 1]
        k = int(np.argmax(seg["residual"].to_numpy()))
        out.append(Anomaly(float(t[i0]) - cfg.alt_rate_window_s, float(t[i1]), "alt_rate_mismatch", "statistical",
                           "rule", "alt_rel_m", float(seg["residual"].iloc[k]), "m/s", cfg.alt_rate_tolerance_mps,
                           params={"rate": float(seg["alt_rate"].iloc[k]), "vz": float(seg["vz"].iloc[k]),
                                   "res": float(seg["residual"].iloc[k]), "tol": cfg.alt_rate_tolerance_mps}))
    return out


def detect_remaining_increase(flight: FlightLog, cfg: DetectionConfig) -> list[Anomaly]:
    hits = battery.remaining_increases(flight, cfg.remaining_increase_pct)
    out = []
    if hits.empty:
        return out
    t = hits["t"].to_numpy()
    for i0, i1 in merge_times(t, cfg.merge_gap_s):
        seg = hits.iloc[i0:i1 + 1]
        k = int(np.argmax(seg["increase"].to_numpy()))
        out.append(Anomaly(float(t[i0]), float(t[i1]), "remaining_increase", "statistical", "rule",
                           "remaining_pct", float(seg["remaining_pct"].iloc[k]), "%", cfg.remaining_increase_pct,
                           float(seg["running_min"].iloc[k]),
                           params={"inc": float(seg["increase"].iloc[k]), "min": float(seg["running_min"].iloc[k]),
                                   "tol": cfg.remaining_increase_pct}))
    return out


def recorded_messages(flight: FlightLog, cfg: DetectionConfig) -> list[Anomaly]:
    m = flight.messages
    if m is None or m.empty:
        return []
    w = m[m["level"] <= WARNING_LEVEL].sort_values("t", kind="stable")
    out: list[Anomaly] = []
    for text, grp in w.groupby("text", sort=False):
        t = grp["t"].to_numpy()
        for i0, i1 in merge_times(t, cfg.merge_gap_s):
            lvl = int(grp["level"].iloc[i0])
            out.append(Anomaly(float(t[i0]), float(t[i1]), "recorded_message", "recorded", "log", "messages",
                               float(lvl), "level", None, None,
                               params={"text": str(text), "level": str(grp["level_name"].iloc[i0]),
                                       "n": int(i1 - i0 + 1)}))
    return out


# ---------------------------------------------------------------------------
# Isolation Forest
# ---------------------------------------------------------------------------

def window_features(flight: FlightLog, window_s: float = 1.0) -> pd.DataFrame:
    """Aggregate raw samples into fixed windows (no interpolation).

    Each window ``k`` covers ``[t0 + k·w, t0 + (k+1)·w)``. A feature is NaN when the
    window contains no samples of its source signal.
    """
    t0 = flight.t_start
    parts = []

    def binned(stream: str) -> pd.DataFrame | None:
        df = flight.streams.get(stream)
        if df is None or df.empty:
            return None
        d = df.copy()
        d["win"] = np.floor((d["t"] - t0) / window_s).astype(int)
        return d

    acc = binned("imu_accel")
    if acc is not None and all(c in acc for c in ("accel_x", "accel_y", "accel_z")):
        acc["mag"] = np.sqrt(acc["accel_x"] ** 2 + acc["accel_y"] ** 2 + acc["accel_z"] ** 2)
        parts.append(acc.groupby("win")["mag"].std().rename("accel_vib"))
    gyr = binned("imu_gyro")
    if gyr is not None and all(c in gyr for c in ("gyro_x", "gyro_y", "gyro_z")):
        gyr["mag2"] = gyr["gyro_x"] ** 2 + gyr["gyro_y"] ** 2 + gyr["gyro_z"] ** 2
        parts.append(np.sqrt(gyr.groupby("win")["mag2"].mean()).rename("gyro_rms"))
    bat = binned("battery")
    if bat is not None:
        if "voltage_v" in bat:
            vb = bat.dropna(subset=["voltage_v"]).groupby("win")["voltage_v"]
            parts.append((vb.last() - vb.first()).rename("voltage_delta"))
        if "current_a" in bat:
            parts.append(bat.groupby("win")["current_a"].mean().rename("current_mean"))
    pos = binned("position")
    if pos is not None:
        if "speed_h_mps" in pos:
            parts.append(pos.groupby("win")["speed_h_mps"].mean().rename("speed_h_mean"))
        if "alt_rel_m" in pos:
            parts.append(pos.groupby("win")["alt_rel_m"].mean().rename("alt_mean"))
        if "speed_v_mps" in pos:
            parts.append(pos.groupby("win")["speed_v_mps"].mean().rename("speed_v_mean"))
        if "alt_rel_m" in pos and "speed_v_mps" in pos:
            p = pos.dropna(subset=["alt_rel_m", "speed_v_mps"])
            g = p.groupby("win")
            dt = g["t"].last() - g["t"].first()
            rate = (g["alt_rel_m"].last() - g["alt_rel_m"].first()) / dt.where(dt > 0)
            parts.append((rate - g["speed_v_mps"].mean()).abs().rename("alt_vz_residual"))
    if not parts:
        return pd.DataFrame()
    feats = pd.concat(parts, axis=1).sort_index()
    feats.index.name = "win"
    feats = feats.reset_index()
    feats["t_start"] = t0 + feats["win"] * window_s
    feats["t_end"] = feats["t_start"] + window_s
    return feats


def isolation_forest(flight: FlightLog, cfg: DetectionConfig) -> tuple[list[Anomaly], pd.DataFrame, dict]:
    info: dict = {"features_requested": list(cfg.ml_features), "window_s": cfg.ml_window_s,
                  "contamination": cfg.ml_contamination, "n_estimators": cfg.ml_n_estimators,
                  "random_state": cfg.ml_random_state, "status": "ok"}
    feats = window_features(flight, cfg.ml_window_s)
    if feats.empty:
        info["status"] = "no_features"
        return [], feats, info
    use = [f for f in cfg.ml_features if f in feats.columns]
    info["features_used"] = use
    info["features_unavailable"] = [f for f in cfg.ml_features if f not in feats.columns]
    if not use:
        info["status"] = "no_features"
        return [], pd.DataFrame(), info
    data = feats.copy()
    if cfg.ml_airborne_only:
        air = airborne_intervals(flight)
        if air.intervals:
            mid = 0.5 * (data["t_start"] + data["t_end"]).to_numpy()
            data = data[air.mask(mid)]
            info["scope"] = "airborne windows"
        elif air.method == "unavailable":
            info["scope"] = "all windows (airborne state unavailable)"
        else:
            info["scope"] = "all windows (no airborne period in this log)"
    else:
        info["scope"] = "all windows"
    n_all = len(data)
    data = data.dropna(subset=use)
    info["windows_total"] = n_all
    info["windows_used"] = len(data)
    info["windows_dropped_missing"] = n_all - len(data)
    if len(data) < 20:
        info["status"] = "too_few_windows"
        return [], data, info
    X = data[use].to_numpy(dtype=float)
    X = np.where(np.isfinite(X), X, np.nan)
    finite_rows = np.isfinite(X).all(axis=1)
    data, X = data[finite_rows], X[finite_rows]
    scaler = RobustScaler()
    Xs = scaler.fit_transform(X)
    model = IsolationForest(n_estimators=cfg.ml_n_estimators, contamination=cfg.ml_contamination,
                            random_state=cfg.ml_random_state)
    model.fit(Xs)
    data = data.copy()
    data["score"] = -model.score_samples(Xs)  # higher = more anomalous
    data["flag"] = model.predict(Xs) == -1
    # Explanation: robust z-score per feature (median / 1.4826·MAD over all used windows)
    med = np.median(X, axis=0)
    mad = 1.4826 * np.median(np.abs(X - med), axis=0)
    mad = np.where(mad > 1e-12, mad, np.where(np.std(X, axis=0) > 0, np.std(X, axis=0), 1.0))
    Z = (X - med) / mad
    for i, f in enumerate(use):
        data[f"z_{f}"] = Z[:, i]
    info["score_threshold"] = float(data.loc[data["flag"], "score"].min()) if data["flag"].any() else None
    out: list[Anomaly] = []
    flagged = data[data["flag"]].sort_values("t_start")
    if flagged.empty:
        return out, data, info
    t = flagged["t_start"].to_numpy()
    for i0, i1 in merge_times(t, cfg.ml_window_s * 1.01):
        seg = flagged.iloc[i0:i1 + 1]
        k = int(np.argmax(seg["score"].to_numpy()))
        row = seg.iloc[k]
        zs = {f: float(row[f"z_{f}"]) for f in use}
        top = sorted(zs.items(), key=lambda kv: -abs(kv[1]))[:3]
        out.append(Anomaly(float(seg["t_start"].iloc[0]), float(seg["t_end"].iloc[-1]), "isolation_forest",
                           "ml", "ml", top[0][0], float(row[top[0][0]]), "", info["score_threshold"],
                           None, params={"score": float(row["score"]), "n": len(seg),
                                         "top": [(f, z, float(row[f])) for f, z in top]}))
    return out, data, info


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------

def detect_all(flight: FlightLog, cfg: DetectionConfig | None = None) -> DetectionResult:
    cfg = cfg or DetectionConfig()
    found: list[Anomaly] = []
    found += recorded_messages(flight, cfg)
    found += detect_gaps(flight, cfg)
    found += detect_invalid_values(flight, cfg)
    found += detect_voltage_steps(flight, cfg)
    vib_found, vib, base = detect_high_vibration(flight, cfg)
    found += vib_found
    found += detect_alt_rate_mismatch(flight, cfg)
    found += detect_remaining_increase(flight, cfg)
    ml_windows, ml_info = pd.DataFrame(), {"status": "disabled"}
    if cfg.ml_enabled:
        ml_found, ml_windows, ml_info = isolation_forest(flight, cfg)
        found += ml_found
    found.sort(key=lambda a: (a.t_start, a.kind))
    return DetectionResult(found, ml_windows, ml_info, vib, base)


# ---------------------------------------------------------------------------
# Evaluation against synthetic ground truth
# ---------------------------------------------------------------------------

def _window_labels(intervals: list[tuple[float, float]], edges: np.ndarray) -> np.ndarray:
    lab = np.zeros(len(edges) - 1, dtype=bool)
    for a, b in intervals:
        lab |= (edges[:-1] < b) & (edges[1:] > a)
    return lab


def prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


def evaluate(result: DetectionResult, ground_truth: pd.DataFrame, t_start: float, t_end: float,
             window_s: float = 1.0) -> pd.DataFrame:
    """Window-level and event-level precision / recall / F1 for each method group.

    * Window level: the timeline is cut into ``window_s`` windows. A window is positive in
      the ground truth if it overlaps a labelled anomaly, and predicted positive if it
      overlaps a finding of the method group.
    * Event level: recall = share of labelled events overlapped by ≥ 1 finding;
      precision = share of findings that overlap ≥ 1 labelled event.

    Recorded log messages are excluded: they are not detections.
    """
    gt = [(float(r.t_start), float(r.t_end)) for r in ground_truth.itertuples()]
    edges = np.arange(t_start, t_end + window_s, window_s)
    y = _window_labels(gt, edges)
    groups = {
        "rules": [a for a in result.anomalies if a.method == "rule"],
        "isolation_forest": [a for a in result.anomalies if a.method == "ml"],
        "combined": [a for a in result.anomalies if a.method in ("rule", "ml")],
    }
    rows = []
    for name, items in groups.items():
        iv = [(a.t_start, a.t_end) for a in items]
        yp = _window_labels(iv, edges)
        tp, fp, fn = int((y & yp).sum()), int((~y & yp).sum()), int((y & ~yp).sum())
        p, r, f = prf(tp, fp, fn)
        ev_hit = sum(any(a < e and b > s for a, b in iv) for s, e in gt)
        det_ok = sum(any(a < e and b > s for s, e in gt) for a, b in iv)
        ep = det_ok / len(iv) if iv else 0.0
        er = ev_hit / len(gt) if gt else 0.0
        ef = 2 * ep * er / (ep + er) if ep + er else 0.0
        rows.append({"method": name, "findings": len(iv), "window_tp": tp, "window_fp": fp, "window_fn": fn,
                     "window_precision": p, "window_recall": r, "window_f1": f,
                     "event_precision": ep, "event_recall": er, "event_f1": ef,
                     "events_detected": ev_hit, "events_total": len(gt)})
    return pd.DataFrame(rows)


def per_event_detection(result: DetectionResult, ground_truth: pd.DataFrame) -> pd.DataFrame:
    """Which labelled events were found, and by which detectors."""
    rows = []
    for r in ground_truth.itertuples():
        hits = [a for a in result.anomalies if a.method in ("rule", "ml")
                and a.t_start < r.t_end and a.t_end > r.t_start]
        rows.append({"t_start": r.t_start, "t_end": r.t_end, "kind": r.kind, "signal": r.signal,
                     "detected_by_rules": sorted({a.kind for a in hits if a.method == "rule"}),
                     "detected_by_ml": any(a.method == "ml" for a in hits)})
    return pd.DataFrame(rows)
