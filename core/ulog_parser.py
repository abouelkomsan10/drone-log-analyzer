"""PX4 ULog (.ulg) parser built on PyULog.

Only the topics listed in :data:`TOPICS` are loaded. Position fields (latitude/longitude)
and device identifiers (``sys_uuid``) are never copied into the :class:`FlightLog`, so they
cannot leak into the UI, exports or reports.

Field mappings (all documented in docs/DATA_SCHEMA.md):

=====================  ==========================================  =========================
Canonical              PX4 source                                  Conversion
=====================  ==========================================  =========================
alt_rel_m              vehicle_local_position.z                    -z, minus take-off reference
speed_h_mps            vehicle_local_position.vx, vy               sqrt(vx² + vy²)
speed_v_mps            vehicle_local_position.vz                   -vz (NED down -> up positive)
voltage_v              battery_status.voltage_v                    none (V)
current_a              battery_status.current_a                    -1 (unknown) -> NaN
remaining_pct          battery_status.remaining                    fraction x 100; <0 -> NaN
battery_temp_c         battery_status.temperature                  none (°C)
accel_x..z             sensor_combined.accelerometer_m_s2[0..2]    none (m/s²)
gyro_x..z              sensor_combined.gyro_rad[0..2]              none (rad/s)
gps_fix/sats/eph       vehicle_gps_position or sensor_gps          none
temp_c                 vehicle_air_data.baro_temp_celcius          none (°C)
armed                  actuator_armed.armed / vehicle_status       arming_state == 2
landed                 vehicle_land_detected.landed                bool -> 0/1
=====================  ==========================================  =========================
"""

from __future__ import annotations

import io

import numpy as np
import pandas as pd
from pyulog import ULog

from .telemetry import (LEVEL_NAMES, FieldMapping, FlightLog, build_flight, empty_messages,
                        step_intervals)
from .validation import LogValidationError, ULOG_MAGIC, sha256_bytes

TOPICS = [
    "vehicle_local_position", "battery_status", "sensor_combined", "vehicle_acceleration",
    "vehicle_angular_velocity", "vehicle_gps_position", "sensor_gps", "vehicle_air_data",
    "sensor_baro", "actuator_armed", "vehicle_status", "vehicle_land_detected",
]
RELATIVE_TIMESTAMP_INVALID = 0x7FFFFFFF
SAFE_INFO_KEYS = ("sys_name", "ver_hw", "ver_sw_release", "sys_os_name", "sys_mcu")


def _topics(ulog: ULog, name: str) -> list:
    return sorted((d for d in ulog.data_list if d.name == name), key=lambda d: d.multi_id)


def _first(ulog: ULog, name: str):
    found = _topics(ulog, name)
    return found[0] if found else None


def _t(ulog: ULog, ts: np.ndarray) -> np.ndarray:
    return (ts.astype(np.float64) - float(ulog.start_timestamp)) / 1e6


def _version_string(raw: object) -> str:
    try:
        v = int(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return str(raw)
    major, minor, patch, kind = (v >> 24) & 0xFF, (v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF
    suffix = "" if kind == 255 else f" (type {kind})"
    return f"v{major}.{minor}.{patch}{suffix}"


def parse_ulog(data: bytes, name: str) -> FlightLog:
    """Parse ULog bytes into a canonical :class:`FlightLog`."""
    if not data.startswith(ULOG_MAGIC):
        raise LogValidationError("Not a ULog file (missing ULog header).")
    try:
        ulog = ULog(io.BytesIO(data), message_name_filter_list=TOPICS)
    except Exception as exc:  # PyULog raises a variety of exceptions on corrupt input
        raise LogValidationError(f"PyULog could not parse this file: {exc}") from exc

    notes: list[str] = []
    fmap: list[FieldMapping] = []
    raw: dict[str, pd.DataFrame] = {}

    if getattr(ulog, "file_corrupt", False):
        notes.append("PyULog reported the file as corrupt/truncated; parsed data up to the damage.")

    # ---------------------------------------------------------------- state
    state_parts = []
    armed_d = _first(ulog, "actuator_armed")
    if armed_d is not None and "armed" in armed_d.data:
        state_parts.append(pd.DataFrame({"t": _t(ulog, armed_d.data["timestamp"]),
                                         "armed": armed_d.data["armed"].astype(float)}))
        fmap.append(FieldMapping("armed", "actuator_armed.armed", "bool -> 0/1"))
    else:
        vs = _first(ulog, "vehicle_status")
        if vs is not None and "arming_state" in vs.data:
            state_parts.append(pd.DataFrame({"t": _t(ulog, vs.data["timestamp"]),
                                             "armed": (vs.data["arming_state"] == 2).astype(float)}))
            fmap.append(FieldMapping("armed", "vehicle_status.arming_state", "== 2 (ARMED) -> 1"))
    land = _first(ulog, "vehicle_land_detected")
    if land is not None and "landed" in land.data:
        state_parts.append(pd.DataFrame({"t": _t(ulog, land.data["timestamp"]),
                                         "landed": land.data["landed"].astype(float)}))
        fmap.append(FieldMapping("landed", "vehicle_land_detected.landed", "bool -> 0/1"))
    if state_parts:
        raw["state"] = pd.concat(state_parts, ignore_index=True).sort_values("t", kind="stable")

    # ---------------------------------------------------------------- position
    lp = _first(ulog, "vehicle_local_position")
    if lp is not None and "z" in lp.data:
        d = lp.data
        t = _t(ulog, d["timestamp"])
        alt = -d["z"].astype(float)
        if "z_valid" in d:
            invalid = d["z_valid"] == 0
            if invalid.any():
                notes.append(f"position: {int(invalid.sum())} samples with z_valid=0 set to missing")
            alt = np.where(invalid, np.nan, alt)
        ref, ref_note = _altitude_reference(t, alt, raw.get("state"))
        pos = pd.DataFrame({"t": t, "alt_rel_m": alt - ref})
        fmap.append(FieldMapping("alt_rel_m", "vehicle_local_position.z",
                                 f"-z (NED down -> up), minus reference {ref:.2f} m ({ref_note})"))
        if "vx" in d and "vy" in d:
            vh = np.hypot(d["vx"].astype(float), d["vy"].astype(float))
            if "v_xy_valid" in d:
                vh = np.where(d["v_xy_valid"] == 0, np.nan, vh)
            pos["speed_h_mps"] = vh
            fmap.append(FieldMapping("speed_h_mps", "vehicle_local_position.vx, vy", "sqrt(vx² + vy²)"))
        if "vz" in d:
            vz = -d["vz"].astype(float)
            if "v_z_valid" in d:
                vz = np.where(d["v_z_valid"] == 0, np.nan, vz)
            pos["speed_v_mps"] = vz
            fmap.append(FieldMapping("speed_v_mps", "vehicle_local_position.vz", "-vz (NED down -> up positive)"))
        raw["position"] = pos

    # ---------------------------------------------------------------- battery
    bats = _topics(ulog, "battery_status")
    if bats:
        def _valid_count(b) -> int:
            v = b.data.get("voltage_v")
            return int(np.sum(v > 0.1)) if v is not None else 0
        bat = max(bats, key=_valid_count)
        if len(bats) > 1:
            notes.append(f"battery: {len(bats)} battery_status instances; using instance {bat.multi_id} "
                         "(most samples with voltage > 0.1 V)")
        d = bat.data
        b = pd.DataFrame({"t": _t(ulog, d["timestamp"])})
        if "voltage_v" in d:
            v = d["voltage_v"].astype(float)
            b["voltage_v"] = np.where(v > 0.1, v, np.nan)
            fmap.append(FieldMapping("voltage_v", f"battery_status[{bat.multi_id}].voltage_v",
                                     "V; values <= 0.1 V treated as not measured"))
        if "current_a" in d:
            c = d["current_a"].astype(float)
            b["current_a"] = np.where(c == -1.0, np.nan, c)
            fmap.append(FieldMapping("current_a", f"battery_status[{bat.multi_id}].current_a",
                                     "A; -1 (PX4 'unknown') -> missing"))
        if "remaining" in d:
            r = d["remaining"].astype(float)
            b["remaining_pct"] = np.where(r < 0, np.nan, r * 100.0)
            fmap.append(FieldMapping("remaining_pct", f"battery_status[{bat.multi_id}].remaining",
                                     "fraction 0-1 x 100 -> %; negative -> missing"))
        if "temperature" in d:
            temp = d["temperature"].astype(float)
            if np.isfinite(temp).any():
                b["battery_temp_c"] = temp
                fmap.append(FieldMapping("battery_temp_c", "battery_status.temperature", "°C"))
        raw["battery"] = b

    # ---------------------------------------------------------------- IMU
    sc = _first(ulog, "sensor_combined")
    if sc is not None and "accelerometer_m_s2[0]" in sc.data:
        d = sc.data
        ts = d["timestamp"].astype(np.int64)
        ta = ts.copy()
        if "accelerometer_timestamp_relative" in d:
            rel = d["accelerometer_timestamp_relative"].astype(np.int64)
            ta = np.where(rel == RELATIVE_TIMESTAMP_INVALID, ts, ts + rel)
        raw["imu_accel"] = pd.DataFrame({"t": _t(ulog, ta),
                                         **{f"accel_{a}": d[f"accelerometer_m_s2[{i}]"].astype(float)
                                            for i, a in enumerate("xyz")}})
        fmap.append(FieldMapping("accel_x/y/z", "sensor_combined.accelerometer_m_s2[0..2]",
                                 "m/s², body frame; time = timestamp + accelerometer_timestamp_relative"))
        if "gyro_rad[0]" in d:
            raw["imu_gyro"] = pd.DataFrame({"t": _t(ulog, ts),
                                            **{f"gyro_{a}": d[f"gyro_rad[{i}]"].astype(float)
                                               for i, a in enumerate("xyz")}})
            fmap.append(FieldMapping("gyro_x/y/z", "sensor_combined.gyro_rad[0..2]", "rad/s, body frame"))
    else:
        va = _first(ulog, "vehicle_acceleration")
        if va is not None and "xyz[0]" in va.data:
            raw["imu_accel"] = pd.DataFrame({"t": _t(ulog, va.data["timestamp"]),
                                             **{f"accel_{a}": va.data[f"xyz[{i}]"].astype(float)
                                                for i, a in enumerate("xyz")}})
            fmap.append(FieldMapping("accel_x/y/z", "vehicle_acceleration.xyz[0..2]",
                                     "m/s² (bias-corrected, filtered by PX4)"))
        vav = _first(ulog, "vehicle_angular_velocity")
        if vav is not None and "xyz[0]" in vav.data:
            raw["imu_gyro"] = pd.DataFrame({"t": _t(ulog, vav.data["timestamp"]),
                                            **{f"gyro_{a}": vav.data[f"xyz[{i}]"].astype(float)
                                               for i, a in enumerate("xyz")}})
            fmap.append(FieldMapping("gyro_x/y/z", "vehicle_angular_velocity.xyz[0..2]",
                                     "rad/s (filtered by PX4)"))

    # ---------------------------------------------------------------- GPS (no coordinates)
    gps = _first(ulog, "vehicle_gps_position") or _first(ulog, "sensor_gps")
    if gps is not None:
        d = gps.data
        g = pd.DataFrame({"t": _t(ulog, d["timestamp"])})
        for src, dst in (("fix_type", "gps_fix"), ("satellites_used", "gps_sats"), ("eph", "gps_eph_m")):
            if src in d:
                g[dst] = d[src].astype(float)
                fmap.append(FieldMapping(dst, f"{gps.name}.{src}", "none"))
        if len(g.columns) > 1:
            raw["gps"] = g
            notes.append("gps: latitude/longitude are intentionally not imported (privacy)")

    # ---------------------------------------------------------------- temperature
    air = _first(ulog, "vehicle_air_data")
    if air is not None and "baro_temp_celcius" in air.data:
        raw["environment"] = pd.DataFrame({"t": _t(ulog, air.data["timestamp"]),
                                           "temp_c": air.data["baro_temp_celcius"].astype(float)})
        fmap.append(FieldMapping("temp_c", "vehicle_air_data.baro_temp_celcius",
                                 "°C (barometer die temperature, not ambient air)"))
    else:
        baro = _first(ulog, "sensor_baro")
        if baro is not None and "temperature" in baro.data:
            raw["environment"] = pd.DataFrame({"t": _t(ulog, baro.data["timestamp"]),
                                               "temp_c": baro.data["temperature"].astype(float)})
            fmap.append(FieldMapping("temp_c", "sensor_baro.temperature",
                                     "°C (barometer die temperature, not ambient air)"))

    # ---------------------------------------------------------------- messages
    messages = _messages(ulog)

    # ---------------------------------------------------------------- metadata
    meta: dict[str, str] = {}
    info = ulog.msg_info_dict
    for k in SAFE_INFO_KEYS:
        if k in info:
            meta[k] = _version_string(info[k]) if k == "ver_sw_release" else str(info[k])
    meta["ulog_file_version"] = str(getattr(ulog, "file_version", getattr(ulog, "_file_version", "")))
    drop = ulog.dropouts
    meta["logger_dropouts"] = str(len(drop))
    meta["logger_dropout_total_ms"] = str(int(sum(x.duration for x in drop)))
    meta["topics_found"] = ", ".join(sorted({d.name for d in ulog.data_list}))
    missing = sorted(set(TOPICS) - {d.name for d in ulog.data_list})
    meta["topics_missing"] = ", ".join(missing)

    flight = build_flight(name, "ulog", raw, messages=messages, field_map=fmap,
                          metadata=meta, preprocessing=notes, source_sha256=sha256_bytes(data))
    if not flight.streams:
        raise LogValidationError(
            "The ULog file was read, but none of the supported topics "
            "(position, battery, IMU, GPS, state) contain data.")
    return flight


def _messages(ulog: ULog) -> pd.DataFrame:
    rows = []
    all_msgs = list(ulog.logged_messages)
    for tagged in getattr(ulog, "logged_messages_tagged", {}).values():
        all_msgs.extend(tagged)
    for m in all_msgs:
        lvl = int(m.log_level)
        lvl = lvl - ord("0") if lvl >= ord("0") else lvl
        rows.append({"t": (m.timestamp - ulog.start_timestamp) / 1e6, "level": lvl,
                     "level_name": LEVEL_NAMES.get(lvl, str(lvl)), "text": str(m.message)})
    if not rows:
        return empty_messages()
    return pd.DataFrame(rows).sort_values("t", kind="stable").reset_index(drop=True)


def _altitude_reference(t: np.ndarray, alt: np.ndarray,
                        state: pd.DataFrame | None) -> tuple[float, str]:
    """Reference altitude: median over the 2 s before the first take-off.

    Take-off = first landed 1 -> 0 transition reported by the land detector. Without a
    land detector the median of the first 2 s of the log is used.
    """
    finite = np.isfinite(alt)
    if not finite.any():
        return 0.0, "no valid samples"
    if state is not None and "landed" in state.columns:
        ls = state.dropna(subset=["landed"])
        air = step_intervals(ls["t"], 1.0 - ls["landed"], float(t.max()), target=1.0)
        if air:
            t_to = air[0][0]
            win = finite & (t <= t_to) & (t >= t_to - 2.0)
            if win.any():
                return float(np.median(alt[win])), f"median of -z in 2 s before first take-off at t={t_to:.1f} s"
    t0 = t[finite][0]
    win = finite & (t <= t0 + 2.0)
    return float(np.median(alt[win])), "median of -z in first 2 s of log (no land detector)"
