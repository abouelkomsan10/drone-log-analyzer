"""CSV telemetry loader with explicit column mapping and unit conversion.

A CSV may contain signals recorded at different rates: rows where a signal was not
sampled are left empty. Each canonical stream keeps only the rows where at least one of
its signals has a value, so no values are invented.
"""

from __future__ import annotations

import gzip
import io
import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .telemetry import SIGNALS, FieldMapping, FlightLog, build_flight, empty_messages
from .validation import LogValidationError, sha256_bytes

# Mapping targets offered in the UI. "vx"/"vy" are only used to derive horizontal speed.
CSV_TARGETS: tuple[str, ...] = (
    "time", "alt_rel_m", "speed_h_mps", "vx", "vy", "speed_v_mps",
    "voltage_v", "current_a", "remaining_pct", "battery_temp_c",
    "accel_x", "accel_y", "accel_z", "gyro_x", "gyro_y", "gyro_z",
    "gps_fix", "gps_sats", "gps_eph_m", "temp_c", "armed", "landed", "message",
)

ALIASES: dict[str, tuple[str, ...]] = {
    "time": ("time", "t", "timestamp", "time_s", "elapsed_s", "time_ms", "time_us", "datetime"),
    "alt_rel_m": ("alt_rel_m", "relative_altitude", "rel_alt", "altitude_rel", "alt_rel",
                  "altitude", "alt", "height", "height_m", "altitude_m"),
    "speed_h_mps": ("speed_h_mps", "horizontal_speed", "ground_speed", "groundspeed", "speed_h", "hspeed"),
    "vx": ("vx", "vel_n", "velocity_x", "vel_x"),
    "vy": ("vy", "vel_e", "velocity_y", "vel_y"),
    "speed_v_mps": ("speed_v_mps", "vertical_speed", "climb_rate", "vspeed", "speed_v", "vz_up"),
    "voltage_v": ("voltage_v", "voltage", "battery_voltage", "bat_voltage", "volt", "vbat"),
    "current_a": ("current_a", "current", "battery_current", "bat_current", "amps"),
    "remaining_pct": ("remaining_pct", "battery_remaining", "remaining", "battery_pct",
                      "battery_percent", "soc", "battery"),
    "battery_temp_c": ("battery_temp_c", "battery_temperature", "bat_temp"),
    "accel_x": ("accel_x", "acc_x", "ax", "accelerometer_x", "accel_x_mps2"),
    "accel_y": ("accel_y", "acc_y", "ay", "accelerometer_y", "accel_y_mps2"),
    "accel_z": ("accel_z", "acc_z", "az", "accelerometer_z", "accel_z_mps2"),
    "gyro_x": ("gyro_x", "gx", "rate_x", "roll_rate", "gyro_x_rads"),
    "gyro_y": ("gyro_y", "gy", "rate_y", "pitch_rate", "gyro_y_rads"),
    "gyro_z": ("gyro_z", "gz", "rate_z", "yaw_rate", "gyro_z_rads"),
    "gps_fix": ("gps_fix", "fix_type", "gps_fix_type"),
    "gps_sats": ("gps_sats", "satellites", "satellites_used", "num_sats", "sats"),
    "gps_eph_m": ("gps_eph_m", "eph", "hdop_m", "gps_eph"),
    "temp_c": ("temp_c", "temperature", "temperature_c", "baro_temp"),
    "armed": ("armed", "is_armed"),
    "landed": ("landed", "is_landed", "on_ground"),
    "message": ("message", "warning", "warnings", "event", "log_message"),
}

TIME_UNITS = {"s": 1.0, "ms": 1e-3, "us": 1e-6, "datetime": None}
ALT_UNITS = {"m": 1.0, "ft": 0.3048}
SPEED_UNITS = {"m/s": 1.0, "km/h": 1 / 3.6, "knots": 0.514444, "mph": 0.44704}
ACCEL_UNITS = {"m/s²": 1.0, "g": 9.80665}
GYRO_UNITS = {"rad/s": 1.0, "deg/s": np.pi / 180.0}
REMAINING_UNITS = ("auto", "percent", "fraction")
VSPEED_SIGN = ("up_positive", "down_positive")


@dataclass
class CsvMapping:
    """User-confirmed mapping from canonical targets to CSV columns, plus units."""

    columns: dict[str, str] = field(default_factory=dict)  # target -> csv column
    time_unit: str = "s"
    alt_unit: str = "m"
    speed_unit: str = "m/s"
    accel_unit: str = "m/s²"
    gyro_unit: str = "rad/s"
    remaining_unit: str = "auto"
    vspeed_sign: str = "up_positive"


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")


def read_csv_bytes(data: bytes, filename: str = "upload.csv") -> pd.DataFrame:
    """Read CSV bytes (optionally gzip-compressed) with delimiter auto-detection."""
    if data[:2] == b"\x1f\x8b":
        try:
            data = gzip.decompress(data)
        except (OSError, EOFError) as exc:
            raise LogValidationError(f"Could not decompress the .gz file: {exc}") from exc
    text_head = data[:4096].decode("utf-8-sig", errors="replace")
    first_line = text_head.splitlines()[0] if text_head.splitlines() else ""
    sep = max((",", ";", "\t"), key=first_line.count)
    try:
        df = pd.read_csv(io.BytesIO(data), sep=sep, encoding="utf-8-sig", low_memory=False,
                         comment="#")
    except UnicodeDecodeError:
        df = pd.read_csv(io.BytesIO(data), sep=sep, encoding="latin-1", low_memory=False, comment="#")
    except (pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise LogValidationError(f"The CSV could not be parsed: {exc}") from exc
    if df.shape[1] < 2 or len(df) < 2:
        raise LogValidationError("The CSV needs a header row, at least two columns and two data rows.")
    df.columns = [str(c).strip() for c in df.columns]
    return df


def suggest_mapping(columns: list[str]) -> dict[str, str]:
    """Guess target -> column using alias lists (exact normalised match only)."""
    normed = {_norm(c): c for c in columns}
    out: dict[str, str] = {}
    used: set[str] = set()
    for target in CSV_TARGETS:
        for alias in ALIASES.get(target, ()):
            col = normed.get(alias)
            if col is not None and col not in used:
                out[target] = col
                used.add(col)
                break
    return out


def guess_time_unit(values: pd.Series, column: str = "") -> str:
    name = _norm(column)
    if name.endswith("_us") or name == "timestamp_us":
        return "us"
    if name.endswith("_ms"):
        return "ms"
    num = pd.to_numeric(values, errors="coerce")
    if num.notna().mean() < 0.5:
        return "datetime"
    span = float(num.max() - num.min()) if num.notna().any() else 0.0
    if span > 1e8:
        return "us"
    if span > 2e5:
        return "ms"
    return "s"


def _num(df: pd.DataFrame, col: str) -> pd.Series:
    return pd.to_numeric(df[col], errors="coerce").astype(float)


def csv_to_flight(df: pd.DataFrame, mapping: CsvMapping, name: str, data_sha256: str = "") -> FlightLog:
    """Convert a raw CSV DataFrame into a canonical :class:`FlightLog`."""
    cols = mapping.columns
    if "time" not in cols or cols["time"] not in df.columns:
        raise LogValidationError("A time column must be mapped.")
    missing = [c for c in cols.values() if c not in df.columns]
    if missing:
        raise LogValidationError(f"Mapped columns not found in the CSV: {', '.join(missing)}")

    notes: list[str] = []
    fmap: list[FieldMapping] = []

    # ---------------------------------------------------------------- time
    tcol = cols["time"]
    if mapping.time_unit == "datetime":
        # pandas infers one format from the first row; ISO8601/mixed accept fractional seconds per row
        ts = pd.to_datetime(df[tcol], errors="coerce", utc=True, format="ISO8601")
        if ts.isna().mean() > 0.5:
            ts = pd.to_datetime(df[tcol], errors="coerce", utc=True, format="mixed")
        t = (ts - ts.min()).dt.total_seconds()
        conv = "datetime -> seconds since first timestamp"
    else:
        factor = TIME_UNITS.get(mapping.time_unit)
        if factor is None:
            raise LogValidationError(f"Unknown time unit {mapping.time_unit!r}")
        t = _num(df, tcol) * factor
        conv = f"{mapping.time_unit} x {factor:g} -> s, shifted so the first sample is t=0"
    bad_t = int(t.isna().sum())
    if bad_t == len(t):
        raise LogValidationError(f"The time column {tcol!r} contains no valid values for unit {mapping.time_unit!r}.")
    t = t - t.min()
    fmap.append(FieldMapping("t", tcol, conv))

    out: dict[str, pd.DataFrame] = {}

    def put(target: str, series: pd.Series, source: str, conversion: str) -> None:
        stream = SIGNALS[target].stream
        frame = out.setdefault(stream, pd.DataFrame({"t": t}))
        frame[target] = series.to_numpy()
        fmap.append(FieldMapping(target, source, conversion))

    # ---------------------------------------------------------------- position
    if "alt_rel_m" in cols:
        f = ALT_UNITS[mapping.alt_unit]
        put("alt_rel_m", _num(df, cols["alt_rel_m"]) * f, cols["alt_rel_m"],
            f"{mapping.alt_unit} x {f:g} -> m (assumed relative to take-off)")
    sf = SPEED_UNITS[mapping.speed_unit]
    if "speed_h_mps" in cols:
        put("speed_h_mps", _num(df, cols["speed_h_mps"]) * sf, cols["speed_h_mps"],
            f"{mapping.speed_unit} x {sf:.6g} -> m/s")
    elif "vx" in cols and "vy" in cols:
        vh = np.hypot(_num(df, cols["vx"]), _num(df, cols["vy"])) * sf
        put("speed_h_mps", pd.Series(vh), f"{cols['vx']}, {cols['vy']}",
            f"sqrt(vx² + vy²) x {sf:.6g} -> m/s")
    if "speed_v_mps" in cols:
        sign = 1.0 if mapping.vspeed_sign == "up_positive" else -1.0
        put("speed_v_mps", _num(df, cols["speed_v_mps"]) * sf * sign, cols["speed_v_mps"],
            f"{mapping.speed_unit} -> m/s; sign x {sign:+g} (up positive)")

    # ---------------------------------------------------------------- battery
    for target, unit in (("voltage_v", "V"), ("current_a", "A"), ("battery_temp_c", "°C")):
        if target in cols:
            put(target, _num(df, cols[target]), cols[target], f"none ({unit})")
    if "remaining_pct" in cols:
        r = _num(df, cols["remaining_pct"])
        unit = mapping.remaining_unit
        if unit == "auto":
            unit = "fraction" if r.dropna().between(0, 1.0).all() and r.max() <= 1.0 else "percent"
            notes.append(f"battery remaining unit auto-detected as {unit}")
        factor = 100.0 if unit == "fraction" else 1.0
        put("remaining_pct", r * factor, cols["remaining_pct"], f"{unit} x {factor:g} -> %")

    # ---------------------------------------------------------------- IMU
    af = ACCEL_UNITS[mapping.accel_unit]
    gf = GYRO_UNITS[mapping.gyro_unit]
    for axis in "xyz":
        if f"accel_{axis}" in cols:
            put(f"accel_{axis}", _num(df, cols[f"accel_{axis}"]) * af, cols[f"accel_{axis}"],
                f"{mapping.accel_unit} x {af:g} -> m/s²")
        if f"gyro_{axis}" in cols:
            put(f"gyro_{axis}", _num(df, cols[f"gyro_{axis}"]) * gf, cols[f"gyro_{axis}"],
                f"{mapping.gyro_unit} x {gf:.6g} -> rad/s")

    # ---------------------------------------------------------------- other
    for target in ("gps_fix", "gps_sats", "gps_eph_m", "temp_c"):
        if target in cols:
            put(target, _num(df, cols[target]), cols[target], "none")
    for target in ("armed", "landed"):
        if target in cols:
            raw = df[cols[target]]
            if raw.dtype == object or str(raw.dtype).startswith("str"):
                val = raw.astype(str).str.strip().str.lower().map(
                    {"true": 1.0, "false": 0.0, "1": 1.0, "0": 0.0, "yes": 1.0, "no": 0.0})
            else:
                val = pd.to_numeric(raw, errors="coerce").astype(float)
                val = val.where(val.isna(), (val != 0).astype(float))
            put(target, val.astype(float), cols[target], "truthy -> 1, falsy -> 0")

    messages = empty_messages()
    if "message" in cols:
        txt = df[cols["message"]]
        mask = txt.notna() & (txt.astype(str).str.strip() != "")
        if mask.any():
            texts = txt[mask].astype(str).str.strip()
            levels = texts.map(_level_from_text)
            messages = pd.DataFrame({"t": t[mask].to_numpy(), "level": levels.to_numpy(),
                                     "level_name": levels.map(lambda x: {3: "ERROR", 4: "WARNING"}.get(x, "INFO")).to_numpy(),
                                     "text": texts.to_numpy()})
            fmap.append(FieldMapping("messages", cols["message"],
                                     "non-empty text -> logged message; level from 'ERROR'/'WARN' prefix, else INFO"))

    if bad_t:
        notes.append(f"{bad_t} rows with an unparseable time value were dropped")
    if not out:
        raise LogValidationError("No telemetry columns were mapped besides time.")

    is_synth = False
    for c in df.columns:
        if _norm(c) == "data_origin" and df[c].astype(str).str.contains("SYNTHETIC").any():
            is_synth = True
    if is_synth:
        notes.append("Dataset marked SYNTHETIC by its data_origin column")

    return build_flight(name, "csv", out, messages=messages, field_map=fmap,
                        preprocessing=notes, is_synthetic=is_synth, source_sha256=data_sha256,
                        metadata={"csv_rows": str(len(df)), "csv_columns": str(df.shape[1])})


def _level_from_text(text: str) -> int:
    up = text.upper()
    if up.startswith(("ERROR", "[ERROR", "CRITICAL", "[CRITICAL", "EMERGENCY")):
        return 3
    if up.startswith(("WARN", "[WARN")):
        return 4
    return 6


def load_csv(data: bytes, filename: str, mapping: CsvMapping | None = None) -> FlightLog:
    """Convenience: read + auto-map + convert. Raises if no time column can be guessed."""
    df = read_csv_bytes(data, filename)
    if mapping is None:
        cols = suggest_mapping(list(df.columns))
        if "time" not in cols:
            raise LogValidationError("No time column could be identified automatically; map it manually.")
        mapping = CsvMapping(columns=cols, time_unit=guess_time_unit(df[cols["time"]], cols["time"]))
    return csv_to_flight(df, mapping, filename, sha256_bytes(data))
