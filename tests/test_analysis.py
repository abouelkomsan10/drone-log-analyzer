"""Flight metrics, battery energy, signal analysis, anomaly detection, comparison."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from core import anomalies as an
from core import battery
from core.analysis import analyze
from core.comparison import aligned_series, comparison_table
from core.flight_metrics import airborne_intervals, summary_metrics, time_weighted_mean
from core.signal_analysis import axis_statistics, rolling_stats, vibration_level, welch_spectrum
from core.telemetry import step_intervals
from core.ulog_parser import parse_ulog
from tests.conftest import make_flight


# ----------------------------------------------------------------------------- durations / metrics
def test_flight_durations_from_ulog(ulog_bytes):
    f = parse_ulog(ulog_bytes, "k.ulg")
    m = summary_metrics(f)
    assert m["log_duration"].value == pytest.approx(20.05)
    assert m["airborne_duration"].value == pytest.approx(10.0)
    assert m["max_altitude"].value == pytest.approx(10.0, abs=1e-5)
    assert m["avg_altitude"].value == pytest.approx(10.0, abs=1e-5)  # airborne samples only
    assert m["max_speed_h"].value == pytest.approx(5.0, abs=1e-5)
    assert m["battery_start"].value == pytest.approx(100.0, abs=1e-4)
    assert m["battery_end"].value == pytest.approx(50.0, abs=1e-4)
    assert m["warnings"].value == 2  # WARNING + ERROR, not INFO


def test_airborne_fallback_altitude_threshold():
    f = make_flight({"position": {"t": [0, 1, 2, 3, 4, 5], "alt_rel_m": [0, 0.5, 2, 3, 0.8, 0]}})
    air = airborne_intervals(f)
    assert air.method == "altitude_threshold"
    assert air.intervals == [(2, 4)]
    assert summary_metrics(f)["airborne_duration"].note.startswith("ESTIMATE")


def test_airborne_unavailable_is_na():
    f = make_flight({"battery": {"t": [0, 1], "voltage_v": [16, 15.9]}})
    m = summary_metrics(f)
    assert m["airborne_duration"].value is None and m["airborne_duration"].fmt() == "N/A"
    assert m["max_altitude"].fmt() == "N/A"


def test_step_intervals_zero_order_hold():
    assert step_intervals([0, 5, 15], [1, 0, 1], t_end=20, target=0) == [(5, 15)]
    assert step_intervals([0, 5], [1, 0], t_end=20, target=0) == [(5, 20)]


def test_time_weighted_mean_irregular():
    t = np.array([0.0, 1.0, 3.0])
    v = np.array([0.0, 2.0, 2.0])
    assert time_weighted_mean(t, v) == pytest.approx((1.0 + 4.0) / 3.0)


# ----------------------------------------------------------------------------- battery
def test_energy_constant_power_exact(ulog_bytes):
    f = parse_ulog(ulog_bytes, "k.ulg")
    e = battery.energy_consumed(f)
    assert e.energy_wh == pytest.approx(16.0 * 10.0 * 20.0 / 3600.0, rel=1e-6)
    assert e.charge_mah == pytest.approx(10.0 * 20.0 / 3.6, rel=1e-6)


def test_energy_irregular_sampling_trapezoid():
    # P = V*I = 10*t on t = 0, 1, 3, 6 -> ∫0..6 10 t dt = 180 J (trapezoid exact for linear)
    t = [0.0, 1.0, 3.0, 6.0]
    f = make_flight({"battery": {"t": t, "voltage_v": [10.0] * 4, "current_a": t}})
    e = battery.energy_consumed(f, gap_factor=100, min_gap_s=100)
    assert e.energy_wh * 3600 == pytest.approx(180.0)
    assert e.excluded_gap_s == 0


def test_energy_excludes_gaps():
    t = list(np.arange(0, 10, 0.1)) + list(np.arange(20, 30.0001, 0.1))
    f = make_flight({"battery": {"t": t, "voltage_v": [10.0] * len(t), "current_a": [1.0] * len(t)}})
    e = battery.energy_consumed(f)
    assert e.excluded_gap_s == pytest.approx(10.1, abs=1e-6)
    assert e.energy_wh * 3600 == pytest.approx(10.0 * (len(t) - 2) * 0.1, rel=1e-6)
    assert e.notes


def test_energy_unavailable_without_current():
    f = make_flight({"battery": {"t": [0, 1, 2], "voltage_v": [16, 16, 16]}})
    assert battery.energy_consumed(f).energy_wh is None


def test_battery_percentage_consumed():
    f = make_flight({"battery": {"t": [0, 1, 2, 3], "remaining_pct": [95, 90, 85, 80]}})
    assert battery.battery_summary(f)["remaining_consumed"] == pytest.approx(15)


def test_power_series():
    f = make_flight({"battery": {"t": [0, 1], "voltage_v": [12.0, 11.0], "current_a": [2.0, 3.0]}})
    assert list(battery.power_series(f)["power_w"]) == [24.0, 33.0]


def test_voltage_step_detected():
    t = np.arange(0, 60, 0.1)
    v = 16.0 - 0.005 * t
    v[(t >= 30) & (t < 32)] -= 1.2
    f = make_flight({"battery": {"t": t, "voltage_v": v}})
    hits = battery.voltage_steps(f)
    assert len(hits) and hits["t"].min() >= 30 and hits["t"].max() <= 33.1
    assert (hits["delta_v"].abs() > 1.0).all()


def test_remaining_increase_detected():
    f = make_flight({"battery": {"t": range(10), "remaining_pct": [90, 89, 88, 87, 99, 86, 85, 84, 83, 82]}})
    hits = battery.remaining_increases(f, 5.0)
    assert list(hits["t"]) == [4]


# ----------------------------------------------------------------------------- signal analysis
def test_axis_statistics_known_sine(ulog_bytes):
    f = parse_ulog(ulog_bytes, "k.ulg")
    s = axis_statistics(f, "accel").set_index("signal")
    assert s.loc["accel_x", "rms"] == pytest.approx(1 / np.sqrt(2), abs=2e-3)
    assert s.loc["accel_x", "peak_abs"] == pytest.approx(1.0, abs=1e-3)
    assert s.loc["accel_z", "std"] == pytest.approx(0.0, abs=1e-5)


def test_welch_peak_frequency(ulog_bytes):
    f = parse_ulog(ulog_bytes, "k.ulg")
    d = f.series("accel_x")
    res = welch_spectrum(d["t"].to_numpy(), d["accel_x"].to_numpy(), nperseg=400)
    assert res.ok and not res.resampled
    assert res.fs == pytest.approx(200.0, rel=1e-3)
    assert res.peak_freq == pytest.approx(10.0, abs=0.5)


def test_welch_irregular_sampling_is_resampled_and_warned(rng):
    t = np.cumsum(rng.uniform(0.005, 0.015, 4000))
    x = np.sin(2 * np.pi * 7.0 * t)
    res = welch_spectrum(t, x, nperseg=256)
    assert res.ok and res.resampled
    assert any("Irregular sampling" in w for w in res.warnings)
    assert res.peak_freq == pytest.approx(7.0, abs=0.6)


def test_welch_insufficient_data():
    t = np.arange(100) / 100
    res = welch_spectrum(t, np.sin(t), nperseg=256)
    assert not res.ok and any("Insufficient" in w for w in res.warnings)


def test_welch_uses_longest_segment_with_gap():
    t = np.concatenate([np.arange(0, 5, 0.01), np.arange(10, 30, 0.01)])
    res = welch_spectrum(t, np.sin(2 * np.pi * 5 * t), nperseg=256)
    assert res.segment[0] == pytest.approx(10.0)
    assert any("gaps" in w.lower() for w in res.warnings)


def test_rolling_stats_constant_signal():
    t = np.arange(0, 10, 0.1)
    rs = rolling_stats(t, np.full(len(t), 3.0), 1.0)
    assert rs["rms"].dropna().iloc[-1] == pytest.approx(3.0)
    assert rs["std"].dropna().iloc[-1] == pytest.approx(0.0)


def test_vibration_level_rises_with_noise(rng):
    t = np.arange(0, 60, 0.01)
    amp = np.where((t > 30) & (t < 35), 5.0, 1.0)
    acc = {"t": t, "accel_x": rng.normal(0, 0.2, len(t)) * amp, "accel_y": rng.normal(0, 0.2, len(t)) * amp,
           "accel_z": -9.81 + rng.normal(0, 0.2, len(t)) * amp}
    f = make_flight({"imu_accel": acc})
    vib = vibration_level(f).dropna()
    inside = vib[(vib["t"] > 31) & (vib["t"] < 34)]["vib_rms"].median()
    outside = vib[vib["t"] < 25]["vib_rms"].median()
    assert inside > 3 * outside


# ----------------------------------------------------------------------------- anomaly detection
def _normal_flight(rng, n_s: float = 120.0, gap=None, vib_burst=None, spike=None, alt_glitch=None):
    t = np.arange(0, n_s, 0.01)
    keep = np.ones(len(t), bool)
    if gap:
        keep &= ~((t >= gap[0]) & (t < gap[1]))
    amp = np.ones(len(t))
    if vib_burst:
        amp[(t >= vib_burst[0]) & (t < vib_burst[1])] = 5.0
    ax = rng.normal(0, 0.3, len(t)) * amp
    if spike is not None:
        ax[(t >= spike) & (t < spike + 0.05)] = 500.0
    acc = {"t": t[keep], "accel_x": ax[keep], "accel_y": rng.normal(0, 0.3, len(t))[keep] * amp[keep],
           "accel_z": (-9.81 + rng.normal(0, 0.3, len(t)) * amp)[keep]}
    gyr = {"t": t[keep], "gyro_x": rng.normal(0, 0.02, len(t))[keep], "gyro_y": rng.normal(0, 0.02, len(t))[keep],
           "gyro_z": rng.normal(0, 0.02, len(t))[keep]}
    tp = np.arange(0, n_s, 0.1)
    alt = 20 + 2 * np.sin(tp / 10)
    vz = 0.2 * np.cos(tp / 10)
    if alt_glitch:
        alt[(tp >= alt_glitch) & (tp < alt_glitch + 2)] += 8
    pos = {"t": tp, "alt_rel_m": alt, "speed_v_mps": vz, "speed_h_mps": np.full(len(tp), 5.0)}
    bat = {"t": tp, "voltage_v": 16 - 0.005 * tp + rng.normal(0, 0.01, len(tp)),
           "current_a": 15 + rng.normal(0, 0.2, len(tp)), "remaining_pct": np.floor(100 - tp / 10)}
    return make_flight({"imu_accel": acc, "imu_gyro": gyr, "position": pos, "battery": bat})


def test_no_false_rule_alarms_on_clean_signal(rng):
    f = _normal_flight(rng)
    r = an.detect_all(f, an.DetectionConfig(ml_enabled=False))
    assert r.anomalies == []


def test_rules_detect_injected_anomalies(rng):
    f = _normal_flight(rng, gap=(50, 53), vib_burst=(80, 86), spike=30.0, alt_glitch=100.0)
    r = an.detect_all(f, an.DetectionConfig(ml_enabled=False))
    kinds = {a.kind for a in r.anomalies}
    assert {"telemetry_gap", "high_vibration", "invalid_value", "alt_rate_mismatch"} <= kinds
    gap = next(a for a in r.anomalies if a.kind == "telemetry_gap")
    assert gap.t_start == pytest.approx(50, abs=0.02) and gap.t_end == pytest.approx(53, abs=0.02)
    inv = next(a for a in r.anomalies if a.kind == "invalid_value")
    assert inv.observed == 500.0 and inv.signal == "accel_x"


def test_recorded_messages_are_separate_category():
    msgs = pd.DataFrame({"t": [1.0, 2.0, 3.0], "level": [6, 4, 3], "level_name": ["INFO", "WARNING", "ERROR"],
                         "text": ["a", "b", "c"]})
    f = make_flight({"position": {"t": [0, 1, 2, 3], "alt_rel_m": [0, 1, 2, 3]}}, messages=msgs)
    r = an.detect_all(f, an.DetectionConfig(ml_enabled=False))
    rec = [a for a in r.anomalies if a.category == "recorded"]
    assert len(rec) == 2 and r.count() == 0 and r.count(include_recorded=True) == 2


def test_isolation_forest_reproducible_and_explained(rng):
    f = _normal_flight(rng, vib_burst=(80, 86))
    cfg = an.DetectionConfig(ml_airborne_only=False, ml_contamination=0.05)
    a1, w1, info = an.isolation_forest(f, cfg)
    a2, w2, _ = an.isolation_forest(f, cfg)
    assert info["status"] == "ok"
    assert [(x.t_start, x.t_end) for x in a1] == [(x.t_start, x.t_end) for x in a2]
    np.testing.assert_allclose(w1["score"], w2["score"])
    burst = [x for x in a1 if x.t_start < 86 and x.t_end > 80]
    assert burst, "vibration burst window should be flagged"
    assert burst[0].params["top"][0][0] == "accel_vib"  # explanation names the right feature


def test_isolation_forest_too_few_windows():
    f = make_flight({"battery": {"t": np.arange(0, 5, 0.1), "voltage_v": np.full(50, 16.0),
                                 "current_a": np.full(50, 10.0)}})
    _, _, info = an.isolation_forest(f, an.DetectionConfig(ml_airborne_only=False))
    assert info["status"] == "too_few_windows"


def test_prf_and_evaluation():
    assert an.prf(8, 2, 2) == pytest.approx((0.8, 0.8, 0.8))
    assert an.prf(0, 0, 5) == (0.0, 0.0, 0.0)
    det = an.DetectionResult([an.Anomaly(10, 12, "x", "statistical", "rule", "s", 1, ""),
                              an.Anomaly(50, 51, "y", "statistical", "rule", "s", 1, "")],
                             pd.DataFrame(), {}, pd.DataFrame(), None)
    gt = pd.DataFrame({"t_start": [10.0, 30.0], "t_end": [12.0, 31.0], "kind": ["a", "b"], "signal": ["s", "s"]})
    ev = an.evaluate(det, gt, 0, 60).set_index("method")
    assert ev.loc["rules", "window_tp"] == 2 and ev.loc["rules", "window_fp"] == 1 and ev.loc["rules", "window_fn"] == 1
    assert ev.loc["rules", "event_recall"] == pytest.approx(0.5)
    assert ev.loc["rules", "event_precision"] == pytest.approx(0.5)


def test_synthetic_demo_evaluation_rules_find_all_events(demo_b):
    res = analyze(demo_b)
    ev = res.evaluation.set_index("method")
    assert ev.loc["rules", "events_detected"] == ev.loc["rules", "events_total"] == 6


# ----------------------------------------------------------------------------- comparison
def test_comparison_table(demo_a, demo_b):
    A, B = analyze(demo_a), analyze(demo_b)
    tab = comparison_table(A, B).set_index("metric")
    assert tab.loc["log_duration", "a"] == pytest.approx(360.0, abs=0.1)
    assert tab.loc["log_duration", "b"] == pytest.approx(480.0, abs=0.1)
    assert tab.loc["log_duration", "diff_b_minus_a"] == pytest.approx(120.0, abs=0.2)
    s = aligned_series(A, "alt_rel_m")
    assert s["t_rel"].min() < 0 < s["t_rel"].max()


def test_comparison_handles_missing_signals(ulog_bytes):
    f1 = make_flight({"position": {"t": np.arange(0, 60, 0.1), "alt_rel_m": np.full(600, 5.0)}})
    A, B = analyze(f1), analyze(parse_ulog(ulog_bytes, "k.ulg"))
    tab = comparison_table(A, B).set_index("metric")
    assert pd.isna(tab.loc["energy", "a"]) and pd.isna(tab.loc["energy", "diff_b_minus_a"])
    assert tab.loc["energy", "b"] == pytest.approx(16 * 10 * 20 / 3600, rel=1e-6)
