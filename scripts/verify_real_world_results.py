"""Independent re-computation of key metrics for real PX4 logs, compared with the app.

The *independent* values are computed directly from PyULog arrays with NumPy, without
importing any code from ``core/`` (a second, simpler implementation of each definition).
Then the app's pipeline is run and both are compared. Output: a Markdown table on stdout
and ``docs/real_world_verification.json`` (hashes and numbers only; no coordinates).

Usage:
    python scripts/verify_real_world_results.py data/external/*.ulg
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import numpy as np
from pyulog import ULog

ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------- independent
def independent(path: Path) -> dict:
    u = ULog(str(path))
    t0 = u.start_timestamp
    topics = {}
    for d in u.data_list:
        topics.setdefault(d.name, []).append(d)

    def first(name):
        return sorted(topics[name], key=lambda d: d.multi_id)[0] if name in topics else None

    wanted = ["vehicle_local_position", "battery_status", "sensor_combined", "vehicle_gps_position", "sensor_gps",
              "vehicle_air_data", "sensor_baro", "actuator_armed", "vehicle_status", "vehicle_land_detected",
              "vehicle_acceleration", "vehicle_angular_velocity"]
    ts_all = [d.data["timestamp"] for n in wanted for d in topics.get(n, [])]
    out: dict = {"log_duration_s": float((max(x.max() for x in ts_all) - min(x.min() for x in ts_all)) / 1e6)}

    # airborne: sum of intervals where landed == 0 (state holds until next sample / log end)
    land = first("vehicle_land_detected")
    t_end = max(x.max() for x in ts_all)
    if land is not None:
        ts, v = land.data["timestamp"], land.data["landed"]
        total = 0
        for i in range(len(ts)):
            nxt = ts[i + 1] if i + 1 < len(ts) else t_end
            if v[i] == 0:
                total += nxt - ts[i]
        out["airborne_s"] = total / 1e6
        changes = np.where(np.diff(v.astype(int)) == -1)[0]
        t_to = ts[changes[0] + 1] if len(changes) else None
    else:
        out["airborne_s"] = None
        t_to = None

    # commander messages as a third, text-based cross-check of take-off/landing times
    msgs = [(m.timestamp, m.message) for m in u.logged_messages]
    to_msg = [ts for ts, m in msgs if re.search(r"Takeoff detected", m)]
    ld_msg = [ts for ts, m in msgs if re.search(r"Landing detected", m)]
    out["commander_takeoff_to_landing_s"] = (ld_msg[-1] - to_msg[0]) / 1e6 if to_msg and ld_msg else None
    out["warnings_or_worse"] = sum(1 for m in u.logged_messages if (m.log_level - ord("0")) <= 4) + sum(
        1 for lst in u.logged_messages_tagged.values() for m in lst if (m.log_level - ord("0")) <= 4)

    lp = first("vehicle_local_position")
    if lp is not None:
        ts, up = lp.data["timestamp"], -lp.data["z"].astype(float)
        if "z_valid" in lp.data:
            up = np.where(lp.data["z_valid"] == 0, np.nan, up)
        if t_to is not None:
            ref = np.nanmedian(up[(ts <= t_to) & (ts >= t_to - 2_000_000)])
        else:
            ref = np.nanmedian(up[ts <= ts[0] + 2_000_000])
        out["max_rel_alt_m"] = float(np.nanmax(up - ref))
        vh = np.sqrt(lp.data["vx"].astype(float) ** 2 + lp.data["vy"].astype(float) ** 2)
        if "v_xy_valid" in lp.data:
            vh = np.where(lp.data["v_xy_valid"] == 0, np.nan, vh)
        out["max_speed_h_mps"] = float(np.nanmax(vh))
    else:
        out["max_rel_alt_m"] = out["max_speed_h_mps"] = None

    bats = topics.get("battery_status", [])
    if bats:
        b = max(bats, key=lambda d: int(np.sum(d.data["voltage_v"] > 0.1)))
        ts = b.data["timestamp"] / 1e6
        v = b.data["voltage_v"].astype(float)
        i = b.data["current_a"].astype(float)
        ok = (v > 0.1) & (i != -1.0)
        ts, v, i = ts[ok], v[ok], i[ok]
        dt = np.diff(ts)
        thr = max(5 * np.median(dt[dt > 0]), 0.5)
        p = v * i
        seg = 0.5 * (p[1:] + p[:-1]) * dt
        out["energy_wh"] = float(seg[(dt > 0) & (dt <= thr)].sum() / 3600)
        out["min_voltage_v"] = float(v.min())
        out["max_current_a"] = float(i.max())
        r = b.data["remaining"].astype(float)
        r = r[r >= 0] * 100
        out["battery_consumed_pct"] = float(r[0] - r[-1]) if len(r) else None
    else:
        out.update(energy_wh=None, min_voltage_v=None, max_current_a=None, battery_consumed_pct=None)

    sc = first("sensor_combined")
    if sc is not None:
        a = np.stack([sc.data[f"accelerometer_m_s2[{k}]"] for k in range(3)], axis=1).astype(float)
        out["accel_rate_hz"] = float(1e6 / np.median(np.diff(sc.data["timestamp"])))
        out["accel_std_whole_log"] = [float(x) for x in a.std(axis=0, ddof=1)]
    out["dropouts"] = len(u.dropouts)
    out["start_offset_s"] = 0.0 if t0 else None
    return out


# ---------------------------------------------------------------------------- app
def app_values(path: Path) -> dict:
    sys.path.insert(0, str(ROOT))
    from core.analysis import analyze
    from core.ulog_parser import parse_ulog

    f = parse_ulog(path.read_bytes(), path.name)
    a = analyze(f)
    m = a.metrics
    acc = f.streams.get("imu_accel")
    return {
        "log_duration_s": m["log_duration"].value,
        "airborne_s": m["airborne_duration"].value,
        "max_rel_alt_m": m["max_altitude"].value,
        "max_speed_h_mps": m["max_speed_h"].value,
        "energy_wh": a.energy.energy_wh,
        "min_voltage_v": a.battery["voltage_min"],
        "max_current_a": a.battery["current_max"],
        "battery_consumed_pct": a.battery["remaining_consumed"],
        "warnings_or_worse": m["warnings"].value,
        "accel_std_whole_log": [float(acc[c].std(ddof=1)) for c in ("accel_x", "accel_y", "accel_z")]
        if acc is not None else None,
        "findings": {c: sum(1 for x in a.detection.anomalies if x.category == c)
                     for c in ("recorded", "data_quality", "statistical", "ml")},
        "finding_kinds": sorted({x.kind for x in a.detection.anomalies}),
        "available_signals": f.available_signals(),
        "quality": a.quality[["stream", "samples", "rate_hz", "gaps", "coverage_pct"]].round(3).to_dict("records"),
        "firmware": f.metadata.get("ver_sw_release"), "hardware": f.metadata.get("ver_hw"),
        "logger_dropouts": f.metadata.get("logger_dropouts"),
    }


def close(a, b, tol=1e-6) -> str:
    if a is None and b is None:
        return "both N/A"
    if a is None or b is None:
        return "MISMATCH (N/A)"
    if isinstance(a, list):
        return "match" if all(abs(x - y) <= tol * max(1, abs(x)) for x, y in zip(a, b)) else "MISMATCH"
    return "match" if abs(a - b) <= tol * max(1.0, abs(a)) else f"MISMATCH ({a - b:+.3g})"


def main(paths: list[str]) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    results = []
    print("| log | metric | independent | app | check |\n|---|---|---|---|---|")
    for p in map(Path, paths):
        sha = hashlib.sha256(p.read_bytes()).hexdigest()
        ind, app = independent(p), app_values(p)
        for k in ("log_duration_s", "airborne_s", "max_rel_alt_m", "max_speed_h_mps", "energy_wh", "min_voltage_v",
                  "max_current_a", "battery_consumed_pct", "warnings_or_worse", "accel_std_whole_log"):
            iv, av = ind.get(k), app.get(k)
            fmt = (lambda x: "N/A" if x is None else (", ".join(f"{y:.4f}" for y in x) if isinstance(x, list)
                                                       else f"{x:.4f}"))
            print(f"| {p.stem[:8]} | {k} | {fmt(iv)} | {fmt(av)} | {close(iv, av, 1e-4)} |")
        if ind.get("commander_takeoff_to_landing_s") is not None:
            print(f"| {p.stem[:8]} | commander take-off to landing (text) | "
                  f"{ind['commander_takeoff_to_landing_s']:.4f} | airborne {app['airborne_s']:.4f} | "
                  f"{close(ind['commander_takeoff_to_landing_s'], app['airborne_s'], 0.02)} (2 % tol) |")
        results.append({"log_id": p.stem, "sha256": sha, "size_bytes": p.stat().st_size,
                        "independent": ind, "app": app})
    out = ROOT / "docs" / "real_world_verification.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(results, indent=1, default=str), encoding="utf-8")
    print(f"\nWrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main(sys.argv[1:])
