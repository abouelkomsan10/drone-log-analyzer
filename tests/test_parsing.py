"""ULog parsing, CSV parsing, validation of uploads, timestamps and unit conversions."""

from __future__ import annotations

import gzip

import numpy as np
import pandas as pd
import pytest

from core.csv_loader import CsvMapping, csv_to_flight, guess_time_unit, load_csv, read_csv_bytes, suggest_mapping
from core.telemetry import sampling_stats
from core.ulog_parser import parse_ulog
from core.validation import LogValidationError, MAX_UPLOAD_BYTES, detect_format
from tests.ulog_writer import build_test_ulog


# ----------------------------------------------------------------------------- ULog
def test_ulog_parses_known_flight(ulog_bytes):
    f = parse_ulog(ulog_bytes, "known.ulg")
    assert f.source_type == "ulog"
    for s in ("alt_rel_m", "speed_h_mps", "speed_v_mps", "voltage_v", "current_a", "remaining_pct",
              "accel_x", "gyro_x", "gps_sats", "armed", "landed"):
        assert f.has(s), s
    # timestamps: boot offset 1 s removed -> first sample at t = 0
    assert f.streams["position"]["t"].iloc[0] == pytest.approx(0.0)
    assert f.t_end == pytest.approx(20.05, abs=1e-6)


def test_ulog_relative_altitude_uses_takeoff_reference(ulog_bytes):
    f = parse_ulog(ulog_bytes, "known.ulg")
    alt = f.series("alt_rel_m")
    before = alt[alt["t"] < 5.0]["alt_rel_m"]
    during = alt[(alt["t"] >= 5.0) & (alt["t"] < 15.0)]["alt_rel_m"]
    assert before.abs().max() == pytest.approx(0.0, abs=1e-5)  # EKF origin offset of 2 m removed
    assert during.mean() == pytest.approx(10.0, abs=1e-5)


def test_ulog_unit_conversions(ulog_bytes):
    f = parse_ulog(ulog_bytes, "known.ulg")
    pos = f.series("speed_h_mps")
    air = pos[(pos["t"] >= 5.0) & (pos["t"] < 15.0)]
    assert air["speed_h_mps"].mean() == pytest.approx(5.0, abs=1e-5)  # sqrt(3² + 4²)
    rem = f.series("remaining_pct")["remaining_pct"]
    assert rem.iloc[0] == pytest.approx(100.0, abs=1e-4)  # fraction 1.0 -> 100 %
    assert f.series("accel_z")["accel_z"].mean() == pytest.approx(-9.81, abs=1e-4)


def test_ulog_messages_and_levels(ulog_bytes):
    f = parse_ulog(ulog_bytes, "known.ulg")
    assert list(f.messages["level_name"]) == ["WARNING", "INFO", "ERROR"]
    assert list(f.messages["t"]) == pytest.approx([8.0, 9.0, 10.0])


def test_ulog_privacy_no_coordinates_or_uuid(ulog_bytes):
    f = parse_ulog(ulog_bytes, "known.ulg")
    all_cols = {c for df in f.streams.values() for c in df.columns}
    assert not {"lat", "lon"} & all_cols
    assert "sys_uuid" not in f.metadata
    assert "SECRET-DEVICE-ID" not in repr(f.metadata)
    assert f.metadata["ver_hw"] == "TEST_BOARD"


def test_ulog_missing_topics_are_not_fabricated():
    f = parse_ulog(build_test_ulog(include_battery=False, include_land=False), "nobat.ulg")
    assert not f.has("voltage_v") and not f.has("landed")
    assert "battery_status" in f.metadata["topics_missing"]


def test_ulog_truncated_file_is_handled(ulog_bytes):
    cut = ulog_bytes[: len(ulog_bytes) // 2]
    f = parse_ulog(cut, "cut.ulg")  # PyULog reads up to the damage
    assert f.t_end < 20.0


def test_ulog_corrupt_header_rejected():
    with pytest.raises(LogValidationError):
        detect_format("bad.ulg", b"NotAULogFile" + b"\x00" * 100)
    with pytest.raises(LogValidationError):
        parse_ulog(b"garbage", "x.ulg")


# ----------------------------------------------------------------------------- validation
@pytest.mark.parametrize("name,data", [
    ("empty.csv", b""),
    ("flight.bin", b"\x01\x02\x03"),
    ("flight.dat", b"time,alt\n1,2\n"),
    ("binary.csv", b"a,b\x00\x00\x00"),
    ("nodelim.csv", b"justonecolumn\n1\n2\n"),
])
def test_invalid_uploads_rejected(name, data):
    with pytest.raises(LogValidationError):
        detect_format(name, data)


def test_upload_size_limit():
    with pytest.raises(LogValidationError, match="limit"):
        detect_format("big.csv", b"a" * (MAX_UPLOAD_BYTES + 1))


def test_detect_formats(ulog_bytes):
    assert detect_format("x.ulg", ulog_bytes) == "ulog"
    assert detect_format("renamed.csv", ulog_bytes) == "ulog"  # content wins over extension
    assert detect_format("x.csv", b"t,alt\n0,1\n") == "csv"
    assert detect_format("x.csv.gz", gzip.compress(b"t,alt\n0,1\n")) == "csv"


# ----------------------------------------------------------------------------- CSV
CSV = b"""time_ms;Altitude;Voltage;Current;battery_remaining;acc_x;acc_y;acc_z
0;0;16.0;10;0.9;0;0;-1
1000;10;16.0;10;0.8;0;0;-1
2000;20;16.0;10;0.7;0;0;-1
"""


def test_csv_semicolon_autodetect_and_mapping():
    df = read_csv_bytes(CSV, "x.csv")
    m = suggest_mapping(list(df.columns))
    assert m["time"] == "time_ms" and m["alt_rel_m"] == "Altitude" and m["voltage_v"] == "Voltage"
    assert guess_time_unit(df["time_ms"], "time_ms") == "ms"


def test_csv_unit_conversions():
    df = read_csv_bytes(CSV, "x.csv")
    m = suggest_mapping(list(df.columns))
    f = csv_to_flight(df, CsvMapping(columns=m, time_unit="ms", alt_unit="ft", accel_unit="g"), "x")
    assert list(f.series("alt_rel_m")["t"]) == [0.0, 1.0, 2.0]
    assert f.series("alt_rel_m")["alt_rel_m"].iloc[-1] == pytest.approx(20 * 0.3048)
    assert f.series("remaining_pct")["remaining_pct"].iloc[0] == pytest.approx(90.0)  # auto fraction
    assert f.series("accel_z")["accel_z"].iloc[0] == pytest.approx(-9.80665)


def test_csv_speed_units_and_vertical_sign():
    data = b"t,vx,vy,vz\n0,3,4,1\n1,3,4,1\n"
    df = read_csv_bytes(data, "v.csv")
    f = csv_to_flight(df, CsvMapping(columns={"time": "t", "vx": "vx", "vy": "vy", "speed_v_mps": "vz"},
                                     speed_unit="km/h", vspeed_sign="down_positive"), "v")
    assert f.series("speed_h_mps")["speed_h_mps"].iloc[0] == pytest.approx(5 / 3.6)
    assert f.series("speed_v_mps")["speed_v_mps"].iloc[0] == pytest.approx(-1 / 3.6)


def test_csv_gyro_degrees():
    df = read_csv_bytes(b"t,gx\n0,180\n1,90\n", "g.csv")
    f = csv_to_flight(df, CsvMapping(columns={"time": "t", "gyro_x": "gx"}, gyro_unit="deg/s"), "g")
    assert f.series("gyro_x")["gyro_x"].iloc[0] == pytest.approx(np.pi)


def test_csv_datetime_timestamps():
    data = b"datetime,alt\n2024-01-01T10:00:00Z,0\n2024-01-01T10:00:01.5Z,1\n2024-01-01T10:00:03Z,2\n"
    df = read_csv_bytes(data, "d.csv")
    assert guess_time_unit(df["datetime"], "datetime") == "datetime"
    f = csv_to_flight(df, CsvMapping(columns={"time": "datetime", "alt_rel_m": "alt"}, time_unit="datetime"), "d")
    assert list(f.series("alt_rel_m")["t"]) == pytest.approx([0.0, 1.5, 3.0])


def test_csv_unsorted_and_duplicate_rows():
    data = b"t,alt\n2,20\n0,0\n1,10\n1,10\n1,11\n"
    f = load_csv(data, "u.csv")
    s = f.series("alt_rel_m")
    assert list(s["t"]) == [0, 1, 1, 2]  # sorted; exact duplicate removed; conflicting duplicate kept
    assert any("out-of-order" in n for n in f.preprocessing)
    assert any("exact duplicate" in n for n in f.preprocessing)
    assert sampling_stats(s["t"])["duplicate_timestamps"] == 1


def test_csv_missing_fields_and_multirate_rows():
    data = b"t,alt,voltage\n0,0,16\n0.5,1,\n1.0,2,15.9\n1.5,3,\n"
    f = load_csv(data, "m.csv")
    assert len(f.series("alt_rel_m")) == 4
    assert len(f.series("voltage_v")) == 2  # empty cells are not interpolated
    assert not f.has("current_a")


def test_csv_without_time_column_fails():
    with pytest.raises(LogValidationError):
        load_csv(b"foo,bar\n1,2\n3,4\n", "nt.csv")
    df = read_csv_bytes(b"t,alt\nx,1\ny,2\n", "bad.csv")
    with pytest.raises(LogValidationError):
        csv_to_flight(df, CsvMapping(columns={"time": "t", "alt_rel_m": "alt"}), "bad")


def test_csv_messages_levels():
    data = b"t,alt,message\n0,0,INFO: start\n1,1,\n2,2,WARNING: wind\n3,3,ERROR: sensor\n"
    f = load_csv(data, "msg.csv")
    assert list(f.messages["level_name"]) == ["INFO", "WARNING", "ERROR"]


def test_demo_csv_marked_synthetic(demo_a):
    assert demo_a.is_synthetic
    assert demo_a.ground_truth is not None and len(demo_a.ground_truth) == 3


def test_sampling_stats_known_values():
    t = np.array([0, 0.1, 0.2, 0.3, 1.3, 1.4])
    st = sampling_stats(t, gap_factor=5, min_gap_s=0.5)
    assert st["rate_hz"] == pytest.approx(10.0)
    assert st["gaps"] == 1 and st["gap_time_s"] == pytest.approx(1.0)
    assert st["coverage_pct"] == pytest.approx(100 * (1 - 1.0 / 1.4))
