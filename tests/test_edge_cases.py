"""Degenerate and corrupted inputs: the whole pipeline must complete and report N/A, never crash."""

from __future__ import annotations

import random
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from core.analysis import analyze
from core.comparison import comparison_table
from core.csv_loader import load_csv
from core.i18n import Translator
from core.reporting import anomalies_export, build_html_report, metrics_export, to_csv_bytes
from core.ulog_parser import parse_ulog
from core.validation import LogValidationError
from tests.conftest import make_flight

REAL = sorted((Path(__file__).resolve().parent.parent / "data" / "external").glob("*.ulg"))

DEGENERATE = {
    "single_sample_each": {"position": {"t": [0.0], "alt_rel_m": [5.0], "speed_h_mps": [1.0]},
                           "battery": {"t": [0.0], "voltage_v": [16.0], "current_a": [5.0]},
                           "imu_accel": {"t": [0.0], "accel_x": [0.0], "accel_y": [0.0], "accel_z": [-9.8]}},
    "identical_timestamps": {"position": {"t": [1.0] * 50, "alt_rel_m": np.linspace(0, 5, 50)},
                             "battery": {"t": [1.0] * 50, "voltage_v": np.linspace(16, 15, 50), "current_a": [5.0] * 50}},
    "all_nan_signal": {"position": {"t": np.arange(100.0), "alt_rel_m": [np.nan] * 100, "speed_h_mps": np.ones(100)}},
    "negative_time": {"position": {"t": np.arange(-50.0, 50.0), "alt_rel_m": np.abs(np.arange(-50.0, 50.0))}},
    "only_state": {"state": {"t": [0.0, 5.0, 10.0], "armed": [0, 1, 0], "landed": [1, 0, 1]}},
    "never_airborne": {"state": {"t": [0.0, 100.0], "landed": [1, 1]},
                       "imu_accel": {"t": np.arange(0, 100, 0.01), "accel_x": np.zeros(10000),
                                     "accel_y": np.zeros(10000), "accel_z": np.full(10000, -9.81)}},
    "constant_signals": {"position": {"t": np.arange(0, 300, 0.1), "alt_rel_m": np.full(3000, 3.0),
                                      "speed_v_mps": np.zeros(3000)},
                         "battery": {"t": np.arange(0, 300, 0.1), "voltage_v": np.full(3000, 16.0),
                                     "current_a": np.full(3000, 10.0), "remaining_pct": np.full(3000, 80.0)},
                         "imu_accel": {"t": np.arange(0, 300, 0.01), "accel_x": np.zeros(30000),
                                       "accel_y": np.zeros(30000), "accel_z": np.full(30000, -9.81)},
                         "imu_gyro": {"t": np.arange(0, 300, 0.01), "gyro_x": np.zeros(30000),
                                      "gyro_y": np.zeros(30000), "gyro_z": np.zeros(30000)}},
    "huge_values_and_inf": {"position": {"t": np.arange(10.0), "alt_rel_m": [0, 1e9, np.inf, -np.inf, 5, 5, 5, 5, 5, 5]},
                            "battery": {"t": np.arange(10.0), "voltage_v": [16, 1e6, 16, 16, 16, 16, 16, 16, 16, 16],
                                        "current_a": [np.inf] + [5.0] * 9}},
    "huge_gap": {"battery": {"t": [0.0, 0.1, 0.2, 10000.0, 10000.1, 10000.2], "voltage_v": [16.0] * 6,
                             "current_a": [10.0] * 6}},
}


def _full_pipeline(f) -> None:
    a = analyze(f)
    for lang in ("en", "ru"):
        tr = Translator(lang)
        html = build_html_report(a, tr, include_charts=True)
        assert tr("common.disclaimer") in html
        to_csv_bytes(anomalies_export(a, tr))
        to_csv_bytes(metrics_export(a, tr))
    comparison_table(a, a)


@pytest.mark.parametrize("case", list(DEGENERATE))
def test_degenerate_flights_do_not_crash(case):
    f = make_flight(DEGENERATE[case], name=case)
    _full_pipeline(f)


def test_never_airborne_reports_zero_and_no_vibration_flags():
    a = analyze(make_flight(DEGENERATE["never_airborne"]))
    assert a.metrics["airborne_duration"].value == 0.0
    assert a.metrics["max_altitude"].fmt() == "N/A"
    assert not [x for x in a.detection.anomalies if x.kind == "high_vibration"]


def test_constant_signals_no_false_alarms():
    a = analyze(make_flight(DEGENERATE["constant_signals"]))
    assert [x for x in a.detection.anomalies if x.method == "rule"] == []
    assert a.energy.energy_wh == pytest.approx(16 * 10 * (299.9) / 3600, rel=1e-6)


def test_huge_gap_energy_excluded():
    a = analyze(make_flight(DEGENERATE["huge_gap"]))
    assert a.energy.excluded_gap_s == pytest.approx(9999.8)
    assert a.energy.energy_wh == pytest.approx(160 * 0.4 / 3600)


def test_inf_and_absurd_values_flagged_invalid():
    a = analyze(make_flight(DEGENERATE["huge_values_and_inf"]))
    kinds = {(x.kind, x.signal) for x in a.detection.anomalies}
    assert ("invalid_value", "alt_rel_m") in kinds and ("invalid_value", "voltage_v") in kinds
    assert ("invalid_value", "current_a") in kinds


@pytest.mark.parametrize("csv", [
    b"t,alt\n0,1\n",                                  # one data row
    b"t,alt\n0,1\n0,1\n0,1\n",                        # only exact duplicates
    b"t,alt\n1,\n2,\n3,\n",                           # mapped column completely empty
    b"t;alt\n0;1,5\n1;2,5\n",                         # decimal commas (values become NaN, not wrong)
    "t,alt\n0,1\n1,2\n".encode("utf-16"),             # wrong encoding
])
def test_odd_csv_inputs_fail_cleanly_or_load(csv):
    try:
        f = load_csv(csv, "odd.csv")
    except LogValidationError:
        return
    _full_pipeline(f)


@pytest.mark.skipif(not REAL, reason="real PX4 logs are not redistributed (data/external)")
@pytest.mark.parametrize("cut", [0.1, 0.5, 0.9])
def test_truncated_real_logs(cut):
    data = REAL[0].read_bytes()
    try:
        f = parse_ulog(data[: int(len(data) * cut)], "cut.ulg")
    except LogValidationError:
        return
    _full_pipeline(f)


@pytest.mark.skipif(not REAL, reason="real PX4 logs are not redistributed (data/external)")
def test_bitflipped_real_log_fails_cleanly_or_parses():
    data = bytearray(REAL[-1].read_bytes())
    rnd = random.Random(7)
    for _ in range(200):
        i = rnd.randrange(16, len(data))
        data[i] ^= 0xFF
    try:
        f = parse_ulog(bytes(data), "flipped.ulg")
    except LogValidationError:
        return
    _full_pipeline(f)


def test_implausible_timestamps_removed_and_noted():
    """Regression: corrupted ULog timestamps (-7e10 s) crashed the rolling-window analysis."""
    t = np.arange(0, 60, 0.01)
    t_bad = t.copy()
    t_bad[100] = -72057593982.78
    t_bad[200] = 9e12
    f = make_flight({"imu_accel": {"t": t_bad, "accel_x": np.zeros(len(t)), "accel_y": np.zeros(len(t)),
                                   "accel_z": np.full(len(t), -9.81)}},
                    messages=pd.DataFrame({"t": [5.0, 1e11], "level": [4, 4], "level_name": ["WARNING"] * 2,
                                           "text": ["ok", "corrupt"]}))
    assert len(f.streams["imu_accel"]) == len(t) - 2
    assert f.t_end < 61 and list(f.messages["text"]) == ["ok"]
    assert any("implausible timestamps" in n for n in f.preprocessing)
    _full_pipeline(f)
