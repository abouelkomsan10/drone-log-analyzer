# Data schema

## Canonical model (`core.telemetry.FlightLog`)

A flight is a set of **streams**. Each stream is a table with a time column `t` (seconds) and one or more signals. Signals from one stream share timestamps; different streams keep their own sampling rates. Nothing is resampled at this level.

* **ULog:** `t = (timestamp_µs − ULog start timestamp) / 10⁶`. State samples published before the logger start can have small negative `t`.
* **CSV:** `t` = converted time column minus its minimum (the first sample is `t = 0`).

| Stream | Signal | Unit | Meaning |
|---|---|---|---|
| position | `alt_rel_m` | m | Altitude relative to the take-off point, positive up |
| position | `speed_h_mps` | m/s | Horizontal ground speed `√(vx² + vy²)` |
| position | `speed_v_mps` | m/s | Vertical speed, **up positive** |
| battery | `voltage_v` | V | Pack voltage |
| battery | `current_a` | A | Pack current (discharge positive) |
| battery | `remaining_pct` | % | Remaining capacity *as estimated by the flight controller* |
| battery | `battery_temp_c` | °C | Battery temperature (only if recorded) |
| imu_accel | `accel_x/y/z` | m/s² | Specific force, body frame (PX4: FRD, ≈ −9.81 on z at rest) |
| imu_gyro | `gyro_x/y/z` | rad/s | Angular velocity, body frame |
| gps | `gps_fix`, `gps_sats`, `gps_eph_m` | type, count, m | GPS quality only; **coordinates are never imported** |
| environment | `temp_c` | °C | Sensor (barometer) temperature, not ambient air |
| state | `armed`, `landed` | 0/1 | Flight state; published on change (irregular by design) |

Logged messages: table `t, level (0–7 syslog), level_name, text`. Messages with level ≤ 4 (WARNING) count as warnings.

## PX4 ULog field mapping

| Canonical | PX4 topic.field | Conversion / rule |
|---|---|---|
| `alt_rel_m` | `vehicle_local_position.z` | `−z`; samples with `z_valid = 0` → missing; minus the median of `−z` over the 2 s before the first take-off (land detector), else over the first 2 s of the log |
| `speed_h_mps` | `vehicle_local_position.vx, vy` | `√(vx² + vy²)`; `v_xy_valid = 0` → missing |
| `speed_v_mps` | `vehicle_local_position.vz` | `−vz` (NED down → up); `v_z_valid = 0` → missing |
| `voltage_v` | `battery_status.voltage_v` | values ≤ 0.1 V → missing (not connected) |
| `current_a` | `battery_status.current_a` | −1 (PX4 "unknown") → missing |
| `remaining_pct` | `battery_status.remaining` | fraction × 100; negative → missing |
| `battery_temp_c` | `battery_status.temperature` | kept only if any value is finite |
| `accel_*` | `sensor_combined.accelerometer_m_s2[0..2]` | time = `timestamp + accelerometer_timestamp_relative` (unless the relative value is invalid) |
| `gyro_*` | `sensor_combined.gyro_rad[0..2]` | — |
| fallback IMU | `vehicle_acceleration.xyz`, `vehicle_angular_velocity.xyz` | used only when `sensor_combined` is absent (these are filtered) |
| `gps_*` | `vehicle_gps_position` (else `sensor_gps`) `.fix_type, satellites_used, eph` | — |
| `temp_c` | `vehicle_air_data.baro_temp_celcius` (else `sensor_baro.temperature`) | — |
| `armed` | `actuator_armed.armed` (else `vehicle_status.arming_state == 2`) | bool → 0/1 |
| `landed` | `vehicle_land_detected.landed` | bool → 0/1 |

**Multiple instances:** the topic with the lowest `multi_id` is used, except `battery_status`, where the instance with the most samples above 0.1 V is chosen (the choice is recorded in the preprocessing notes).
**Firmware versions:** the field names above are stable across the logs tested (v1.15.0, v1.15.4, v1.18.0 dev). Missing topics are listed in the metadata (`topics_missing`) and their signals show as N/A.
**Metadata allow-list:** `sys_name, ver_hw, ver_sw_release, sys_os_name, sys_mcu`, the ULog file version and logger dropouts. `sys_uuid` and every other key are ignored.

## CSV format

Any delimiter (`,` `;` tab), UTF-8 or Latin-1, optional gzip, `#` comment lines allowed. The user confirms a mapping for each target; names are suggested from aliases (see `csv_loader.ALIASES`).

| Option | Values | Conversion |
|---|---|---|
| Time | s, ms, µs, datetime (ISO 8601, mixed precision) | → seconds since the first sample |
| Altitude | m, ft | ft × 0.3048 |
| Speed | m/s, km/h, knots, mph | ÷ 3.6, × 0.514444, × 0.44704 |
| Vertical speed sign | up positive / down positive (NED) | × ±1 |
| Acceleration | m/s², g | g × 9.80665 |
| Angular rate | rad/s, deg/s | deg/s × π/180 |
| Battery remaining | auto / percent / fraction | fraction × 100 (auto: all values in [0, 1] → fraction) |
| Armed/landed | numbers or true/false/yes/no | → 0/1 |
| Message | text | `ERROR…` → level 3, `WARN…` → 4, otherwise INFO |

Empty cells stay empty. A row joins a stream only if at least one of that stream's signals has a value, so multi-rate CSVs are represented exactly. A column `data_origin` containing `SYNTHETIC` marks the dataset as synthetic.

See [`data/templates/telemetry_template.csv`](../data/templates/telemetry_template.csv).

## Normalisation pipeline (`normalize_stream`)

1. Non-numeric or non-finite timestamps → row removed (count noted).
2. Implausible timestamps, more than 24 h from the stream's median time (seen in corrupted logs, e.g. −7·10¹⁰ s) → row removed (count noted). Logged messages outside the data time span ±60 s are removed the same way.
3. Out-of-order timestamps → stable sort (count noted).
4. **Exact** duplicate rows → removed (count noted). Duplicate timestamps with *different* values are kept and reported, because neither sample can be preferred.
5. Rows with no value for any of the stream's signals → removed.

No interpolation, filling or smoothing happens here.

## Synthetic ground truth (`data/sample/*_ground_truth.csv`)

`t_start, t_end, kind, signal, magnitude, description`: one row per injected anomaly, in seconds since log start.
