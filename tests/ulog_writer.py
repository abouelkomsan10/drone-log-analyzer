"""Minimal ULog (v1) writer used to build small, hand-verifiable test logs.

Implements only the message types needed by the tests: header, flag bits (B), format
(F), info (I), add-logged (A), data (D) and logging (L). See the PX4 ULog file format
specification for the layout of each message.
"""

from __future__ import annotations

import struct

import numpy as np

MAGIC = b"ULog\x01\x12\x35"
TYPE_CODES = {"uint64_t": "Q", "int64_t": "q", "uint32_t": "I", "int32_t": "i", "uint16_t": "H",
              "int16_t": "h", "uint8_t": "B", "int8_t": "b", "bool": "B", "float": "f", "double": "d"}


class ULogWriter:
    def __init__(self, start_timestamp_us: int = 0) -> None:
        self.buf = bytearray(MAGIC + bytes([1]) + struct.pack("<Q", start_timestamp_us))
        self._msg("B", bytes(40))  # flag bits: compat[8], incompat[8], appended_offsets[3]
        self.formats: dict[str, list[tuple[str, str, int]]] = {}
        self.msg_ids: dict[tuple[str, int], int] = {}
        self._defs_done = False

    def _msg(self, kind: str, payload: bytes) -> None:
        self.buf += struct.pack("<HB", len(payload), ord(kind)) + payload

    def add_format(self, name: str, fields: list[tuple[str, str]]) -> None:
        """fields: [(type, name)], e.g. ("float[3]", "accelerometer_m_s2"). timestamp is prepended."""
        parsed = [("uint64_t", "timestamp", 1)]
        for typ, fname in fields:
            n = 1
            if "[" in typ:
                typ, n_s = typ[:-1].split("[")
                n = int(n_s)
            parsed.append((typ, fname, n))
        self.formats[name] = parsed
        text = name + ":" + "".join(f"{t}{'' if n == 1 else f'[{n}]'} {f};" for t, f, n in parsed)
        self._msg("F", text.encode())

    def add_info(self, key: str, value: str) -> None:
        k = f"char[{len(value)}] {key}".encode()
        self._msg("I", bytes([len(k)]) + k + value.encode())

    def subscribe(self, name: str, multi_id: int = 0) -> int:
        msg_id = len(self.msg_ids)
        self.msg_ids[(name, multi_id)] = msg_id
        self._msg("A", struct.pack("<BH", multi_id, msg_id) + name.encode())
        return msg_id

    def data(self, name: str, values: dict[str, object], multi_id: int = 0) -> None:
        msg_id = self.msg_ids[(name, multi_id)]
        payload = bytearray(struct.pack("<H", msg_id))
        for typ, fname, n in self.formats[name]:
            code = TYPE_CODES[typ]
            v = values.get(fname, 0)
            if n == 1:
                payload += struct.pack("<" + code, v)
            else:
                payload += struct.pack(f"<{n}{code}", *list(v))
        self._msg("D", bytes(payload))

    def log(self, level: int, timestamp_us: int, text: str) -> None:
        self._msg("L", struct.pack("<BQ", ord("0") + level, timestamp_us) + text.encode())

    def bytes(self) -> bytes:
        return bytes(self.buf)


def build_test_ulog(duration_s: float = 20.0, takeoff_s: float = 5.0, land_s: float = 15.0,
                    alt_m: float = 10.0, voltage: float = 16.0, current: float = 10.0,
                    imu_hz: int = 200, include_battery: bool = True, include_land: bool = True) -> bytes:
    """A tiny, fully known flight.

    * Log starts at boot time 1 000 000 µs (t = 0 in the app).
    * Altitude (-z) is 0 before take-off, ``alt_m`` between take-off and landing.
      The EKF origin is offset by +2 m so the take-off reference must be subtracted.
    * Battery: constant voltage/current (energy = V·I·T exactly), remaining 1.0 -> 0.5 linearly.
    * IMU: 10 Hz sinusoid of amplitude 1 m/s² on accel_x, gravity on accel_z.
    """
    t0 = 1_000_000
    w = ULogWriter(t0)
    w.add_format("vehicle_local_position", [("float", "z"), ("float", "vx"), ("float", "vy"), ("float", "vz"),
                                            ("bool", "z_valid"), ("bool", "v_xy_valid"), ("bool", "v_z_valid")])
    w.add_format("battery_status", [("float", "voltage_v"), ("float", "current_a"), ("float", "remaining"),
                                    ("float", "temperature")])
    w.add_format("sensor_combined", [("float[3]", "gyro_rad"), ("uint32_t", "gyro_integral_dt"),
                                     ("int32_t", "accelerometer_timestamp_relative"),
                                     ("float[3]", "accelerometer_m_s2")])
    w.add_format("vehicle_land_detected", [("bool", "landed")])
    w.add_format("actuator_armed", [("bool", "armed")])
    w.add_format("vehicle_gps_position", [("double", "lat"), ("double", "lon"), ("uint8_t", "fix_type"),
                                          ("uint8_t", "satellites_used"), ("float", "eph")])
    w.add_info("sys_name", "PX4")
    w.add_info("ver_hw", "TEST_BOARD")
    w.add_info("sys_uuid", "SECRET-DEVICE-ID")
    w.subscribe("vehicle_local_position")
    if include_battery:
        w.subscribe("battery_status")
    w.subscribe("sensor_combined")
    if include_land:
        w.subscribe("vehicle_land_detected")
    w.subscribe("actuator_armed")
    w.subscribe("vehicle_gps_position")

    def us(t: float) -> int:
        return t0 + int(round(t * 1e6))

    events = []
    for t in np.arange(0, duration_s + 1e-9, 0.1):  # 10 Hz position + battery
        airborne = takeoff_s <= t < land_s
        events.append((us(t), "vehicle_local_position",
                       {"z": -(2.0 + (alt_m if airborne else 0.0)), "vx": 3.0 if airborne else 0.0,
                        "vy": 4.0 if airborne else 0.0, "vz": 0.0, "z_valid": 1, "v_xy_valid": 1, "v_z_valid": 1}))
        if include_battery:
            events.append((us(t) + 50_000, "battery_status",
                           {"voltage_v": voltage, "current_a": current,
                            "remaining": 1.0 - 0.5 * t / duration_s, "temperature": float("nan")}))
    for i in range(int(duration_s * imu_hz) + 1):
        t = i / imu_hz
        ax = float(np.sin(2 * np.pi * 10.0 * t))
        events.append((us(t), "sensor_combined",
                       {"gyro_rad": (0.01, 0.0, 0.0), "gyro_integral_dt": 5000,
                        "accelerometer_timestamp_relative": 0, "accelerometer_m_s2": (ax, 0.0, -9.81)}))
    for t, armed in ((0.0, 0), (2.0, 1), (duration_s - 2.0, 0)):
        events.append((us(t), "actuator_armed", {"armed": armed}))
    if include_land:
        for t, landed in ((0.0, 1), (takeoff_s, 0), (land_s, 1)):
            events.append((us(t), "vehicle_land_detected", {"landed": landed}))
    for t in np.arange(0, duration_s, 0.2):
        events.append((us(t), "vehicle_gps_position",
                       {"lat": 47.0, "lon": 8.0, "fix_type": 3, "satellites_used": 12, "eph": 0.8}))
    events.sort(key=lambda e: e[0])
    for ts, name, vals in events:
        vals = dict(vals)
        vals["timestamp"] = ts
        w.data(name, vals)
    w.log(4, us(8.0), "Test warning: high wind")
    w.log(6, us(9.0), "Test info message")
    w.log(3, us(10.0), "Test error message")
    return w.bytes()
