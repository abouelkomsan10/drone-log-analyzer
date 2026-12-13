"""Reproducible SYNTHETIC multirotor flight logs with labelled artificial anomalies.

This is a simple kinematic + electrical toy model, not a flight-dynamics simulator. It
exists to (a) demonstrate the application without real logs and (b) provide ground
truth for evaluating the detectors. Nothing generated here is a real observation.

Model summary
-------------
* Altitude: piecewise profile (climb 2 m/s, cruise, descend 1.5 m/s) + small noise.
* Horizontal speed: smooth trapezoidal segments between "waypoints".
* Current: I = I_hover + k_v·v_h + k_c·max(v_z, 0) + noise (motors on), 0.4 A idle.
* State of charge: coulomb counting with capacity C; remaining % quantised to 1 %.
* Voltage: 4S pack, OCV(SOC) = 4·(3.45 + 0.75·SOC) V minus I·R_internal + noise.
* Accelerometer (FRD body frame, m/s²): z ≈ -g + motor vibration (sinusoids + noise).
* Gyroscope (rad/s): manoeuvre rates + noise.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

G = 9.80665


@dataclass(frozen=True)
class InjectedAnomaly:
    kind: str
    t_start: float
    t_end: float
    signal: str
    magnitude: float
    description: str


@dataclass(frozen=True)
class SyntheticSpec:
    name: str
    seed: int
    duration_s: float
    cruise_alt_m: float
    waypoint_speeds: tuple[float, ...]
    capacity_mah: float
    anomalies: tuple[InjectedAnomaly, ...]
    messages: tuple[tuple[float, str], ...]


FLIGHT_A = SyntheticSpec(
    name="SYNTHETIC_flight_A", seed=20240611, duration_s=360.0, cruise_alt_m=40.0,
    waypoint_speeds=(6.0, 8.0, 5.0, 9.0), capacity_mah=5000.0,
    anomalies=(
        InjectedAnomaly("vibration_burst", 150.0, 158.0, "accel_xyz", 5.0, "accelerometer noise x5 for 8 s"),
        InjectedAnomaly("telemetry_gap", 210.0, 213.0, "battery+position", 3.0, "battery and position rows removed for 3 s"),
        InjectedAnomaly("voltage_sag", 260.0, 262.0, "voltage_v", -1.3, "abrupt -1.3 V sag for 2 s"),
    ),
    messages=((14.0, "INFO: [SYNTHETIC] Preflight checks passed"),
              (15.0, "INFO: [SYNTHETIC] Armed by RC"),
              (345.0, "INFO: [SYNTHETIC] Disarmed by auto disarm")),
)

FLIGHT_B = SyntheticSpec(
    name="SYNTHETIC_flight_B", seed=20240612, duration_s=480.0, cruise_alt_m=60.0,
    waypoint_speeds=(10.0, 12.0, 7.0, 11.0, 8.0), capacity_mah=5000.0,
    anomalies=(
        InjectedAnomaly("voltage_sag", 120.0, 122.0, "voltage_v", -1.5, "abrupt -1.5 V sag for 2 s"),
        InjectedAnomaly("vibration_burst", 180.0, 190.0, "accel_xyz", 3.5, "accelerometer noise x3.5 for 10 s"),
        InjectedAnomaly("telemetry_gap", 230.0, 232.5, "imu", 2.5, "IMU rows removed for 2.5 s"),
        InjectedAnomaly("invalid_value", 260.0, 260.3, "accel_x", 400.0, "accel_x saturated at 400 m/s² for 0.3 s"),
        InjectedAnomaly("altitude_glitch", 300.0, 302.0, "alt_rel_m", 8.0, "altitude +8 m step for 2 s, vertical speed unaffected"),
        InjectedAnomaly("remaining_jump", 340.0, 345.0, "remaining_pct", 12.0, "battery remaining +12 % for 5 s"),
    ),
    messages=((14.0, "INFO: [SYNTHETIC] Preflight checks passed"),
              (15.0, "INFO: [SYNTHETIC] Armed by RC"),
              (121.0, "WARNING: [SYNTHETIC] Battery voltage dropped quickly"),
              (440.0, "WARNING: [SYNTHETIC] Low battery, return advised"),
              (465.0, "INFO: [SYNTHETIC] Disarmed by auto disarm")),
)

SPECS = {"A": FLIGHT_A, "B": FLIGHT_B}

IMU_HZ, POS_HZ, BAT_HZ, GPS_HZ, ENV_HZ = 100, 10, 10, 5, 1


def _profile(spec: SyntheticSpec, t: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Altitude, vertical speed, horizontal speed, armed, landed on time grid t."""
    T = spec.duration_s
    t_arm, t_to, t_disarm = 15.0, 20.0, T - 15.0
    climb, desc = 2.0, 1.5
    t_top = t_to + spec.cruise_alt_m / climb
    t_land = t_disarm - 5.0
    t_desc = t_land - spec.cruise_alt_m / desc
    alt = np.zeros_like(t)
    m = (t >= t_to) & (t < t_top)
    alt[m] = climb * (t[m] - t_to)
    m = (t >= t_top) & (t < t_desc)
    envelope = np.sin(np.pi * (t[m] - t_top) / (t_desc - t_top))  # zero at both ends: continuous
    alt[m] = spec.cruise_alt_m + 1.5 * np.sin(2 * np.pi * (t[m] - t_top) / 47.0) * envelope
    m = (t >= t_desc) & (t < t_land)
    alt[m] = spec.cruise_alt_m - desc * (t[m] - t_desc)
    vh = np.zeros_like(t)
    n = len(spec.waypoint_speeds)
    seg = (t_desc - t_top) / n
    for i, v in enumerate(spec.waypoint_speeds):
        a, b = t_top + i * seg, t_top + (i + 1) * seg
        m = (t >= a) & (t < b)
        ramp = np.clip(np.minimum(t[m] - a, b - t[m]) / 5.0, 0, 1)
        vh[m] = v * ramp
    # Smooth corners (two passes of a 2 s moving average) so that accelerations derived
    # from the profile stay physically plausible (smoothing starts the climb ~2 s early).
    k = np.ones(int(2.0 / (t[1] - t[0]))) / int(2.0 / (t[1] - t[0]))
    for _ in range(2):
        alt = np.convolve(alt, k, mode="same")
        vh = np.convolve(vh, k, mode="same")
    vz = np.gradient(alt, t)
    armed = ((t >= t_arm) & (t < t_disarm)).astype(float)
    landed = ~((t >= t_to) & (t < t_land))
    return alt, vz, vh, armed, landed.astype(float)


def generate(spec: SyntheticSpec) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (multi-rate telemetry DataFrame, ground-truth DataFrame)."""
    rng = np.random.default_rng(spec.seed)
    n = int(spec.duration_s * IMU_HZ)
    ticks = np.arange(n)  # 10 ms ticks
    t = ticks / IMU_HZ
    alt, vz, vh, armed, landed = _profile(spec, t)
    motors = armed > 0

    # ---------------------------------------------------------------- electrical model
    current = np.where(motors, 16.0 + 0.9 * vh + 3.0 * np.clip(vz, 0, None), 0.4)
    current = current * np.where(landed > 0, np.where(motors, 0.35, 1.0), 1.0)
    current += rng.normal(0, 0.25, n)
    current = np.clip(current, 0.0, None)
    used_mah = np.cumsum(current) / IMU_HZ / 3.6
    soc = np.clip(1.0 - used_mah / spec.capacity_mah - 0.02, 0, 1)  # starts at 98 %
    voltage = 4 * (3.45 + 0.75 * soc) - 0.018 * current + rng.normal(0, 0.02, n)
    remaining = np.floor(soc * 100.0)

    # ---------------------------------------------------------------- IMU
    vib_amp = np.where(motors & (landed == 0), 1.0, np.where(motors, 0.4, 0.02))
    phase = rng.uniform(0, 2 * np.pi, 3)
    acc = np.empty((n, 3))
    for k in range(3):
        acc[:, k] = (vib_amp * (0.6 * np.sin(2 * np.pi * 37.0 * t + phase[k]) + 0.25 * np.sin(2 * np.pi * 21.5 * t))
                     + rng.normal(0, 0.15, n) * vib_amp + rng.normal(0, 0.03, n))
    acc[:, 0] += 0.4 * np.gradient(vh, t)
    acc[:, 2] += -G - np.gradient(vz, t)
    gyr = np.empty((n, 3))
    for k in range(3):
        gyr[:, k] = rng.normal(0, 0.01, n) + vib_amp * rng.normal(0, 0.02, n)
    gyr[:, 2] += 0.15 * np.sin(2 * np.pi * t / 40.0) * (landed == 0)

    alt_meas = alt + rng.normal(0, 0.05, n)
    vz_meas = vz + rng.normal(0, 0.05, n)
    vh_meas = np.abs(vh + rng.normal(0, 0.05, n)) * (landed == 0)

    # ---------------------------------------------------------------- inject anomalies
    keep_imu = np.ones(n, bool)
    keep_pos = np.ones(n, bool)
    keep_bat = np.ones(n, bool)
    for a in spec.anomalies:
        m = (t >= a.t_start) & (t < a.t_end)
        if a.kind == "vibration_burst":
            acc[m] += (a.magnitude - 1.0) * vib_amp[m, None] * (
                0.6 * np.sin(2 * np.pi * 37.0 * t[m, None] + phase) + rng.normal(0, 0.3, (int(m.sum()), 3)))
        elif a.kind == "voltage_sag":
            voltage[m] += a.magnitude
        elif a.kind == "telemetry_gap":
            if "imu" in a.signal:
                keep_imu &= ~m
            if "battery" in a.signal:
                keep_bat &= ~m
            if "position" in a.signal:
                keep_pos &= ~m
        elif a.kind == "invalid_value":
            acc[m, 0] = a.magnitude
        elif a.kind == "altitude_glitch":
            alt_meas[m] += a.magnitude
        elif a.kind == "remaining_jump":
            remaining[m] += a.magnitude

    # ---------------------------------------------------------------- assemble multi-rate CSV
    df = pd.DataFrame({"time_s": np.round(t, 3)})
    imu_rows = keep_imu
    for k, ax in enumerate("xyz"):
        df[f"accel_{ax}"] = np.where(imu_rows, np.round(acc[:, k], 4), np.nan)
        df[f"gyro_{ax}"] = np.where(imu_rows, np.round(gyr[:, k], 5), np.nan)
    pos_rows = (ticks % (IMU_HZ // POS_HZ) == 0) & keep_pos
    df["alt_rel_m"] = np.where(pos_rows, np.round(alt_meas, 3), np.nan)
    df["speed_h_mps"] = np.where(pos_rows, np.round(vh_meas, 3), np.nan)
    df["speed_v_mps"] = np.where(pos_rows, np.round(vz_meas, 3), np.nan)
    bat_rows = (ticks % (IMU_HZ // BAT_HZ) == 5) & keep_bat
    df["voltage_v"] = np.where(bat_rows, np.round(voltage, 3), np.nan)
    df["current_a"] = np.where(bat_rows, np.round(current, 3), np.nan)
    df["remaining_pct"] = np.where(bat_rows, remaining, np.nan)
    gps_rows = ticks % (IMU_HZ // GPS_HZ) == 3
    df["gps_fix"] = np.where(gps_rows, 3.0, np.nan)
    df["gps_sats"] = np.where(gps_rows, 12 + rng.integers(0, 4, n), np.nan)
    df["gps_eph_m"] = np.where(gps_rows, np.round(0.9 + 0.2 * rng.random(n), 2), np.nan)
    env_rows = ticks % (IMU_HZ // ENV_HZ) == 7
    df["temp_c"] = np.where(env_rows, np.round(24.0 + 6.0 * t / spec.duration_s + rng.normal(0, 0.1, n), 2), np.nan)
    state_rows = np.zeros(n, bool)
    state_rows[0] = True
    state_rows[1:] |= np.diff(armed) != 0
    state_rows[1:] |= np.diff(landed) != 0
    state_rows |= ticks % IMU_HZ == 0  # also once per second
    df["armed"] = np.where(state_rows, armed, np.nan)
    df["landed"] = np.where(state_rows, landed, np.nan)
    msg = np.full(n, "", dtype=object)
    for tm, text in spec.messages:
        msg[int(round(tm * IMU_HZ))] = text
    df["message"] = msg
    df["data_origin"] = "SYNTHETIC"
    value_cols = [c for c in df.columns if c not in ("time_s", "data_origin", "message")]
    df = df[df[value_cols].notna().any(axis=1) | (df["message"] != "")].reset_index(drop=True)

    gt = pd.DataFrame([{"t_start": a.t_start, "t_end": a.t_end, "kind": a.kind, "signal": a.signal,
                        "magnitude": a.magnitude, "description": a.description} for a in spec.anomalies])
    return df, gt
