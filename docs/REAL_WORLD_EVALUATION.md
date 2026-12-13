# Real-world evaluation

## Source, license and handling

* **Source:** PX4 Flight Review public log list (https://logs.px4.io/browse), index downloaded from `https://logs.px4.io/dbinfo` (redirects to `cdn.logs.px4.io/dbinfo.json`, the index used by Flight Review's own `download_logs.py`).
* **License:** Flight Review's upload form publishes public logs under **"CC-BY PX4"**, linked to Creative Commons **CC BY 4.0**. The browse page repeats it for automated downloads.
* **Attribution:** flight logs © their respective (anonymous) uploaders, published on PX4 Flight Review. Each log is identified below by its public log ID.
* **Selection criteria:** real hardware (not SITL), multirotor (`Quadrotor`), uploaded 2025–2026, 100–420 s long, description indicating a test/validation flight, file size ≤ 15 MB. Three logs were chosen to cover different firmware and hardware. A 152 MB candidate was rejected as too large.
* **Handling:** files are stored in `data/external/` (git-ignored) and **not redistributed**. Only derived numbers appear here. Coordinates are never imported; device UUIDs from the index are not reported.

| # | Log ID | Uploaded | Hardware | Firmware | Description (uploader) | Size | SHA-256 |
|---|---|---|---|---|---|---|---|
| R1 | `60f0a65f-fea3-46cc-b8db-23ac20adb24c` | 2026-06-12 | AMOVLAB_FLYCORE | v1.18.0 (dev) | "basic flight validation" | 8 219 119 B | `91687f6888721f46a9507788a2d47f0ee8f2027c00e4556120003edece869f2b` |
| R2 | `814f3d40-5915-4be4-9e42-78066cb9fb12` | 2026-04-20 | PX4_FMU_V5X | v1.15.0 | "Test Flight 4/20/26" | 9 698 038 B | `5b296ff7974dada7aabf0579c78343b0ab0a60a2e83c39a12dfdab48a16f49f7` |
| R3 | `26f5070c-a5ec-44a5-8fce-1c30292b7062` | 2026-07-10 | PX4_FMU_V6X | v1.15.4 | "Final Test flight Alignment" | 14 749 991 B | `cca1ff86ecef38daa97c6cb1097d25d2351eb208a3cbb9fd39462a7336c54e27` |

## Available telemetry and data coverage

| | Position | Battery | IMU (`sensor_combined`) | GPS quality | Land detector | Logger dropouts |
|---|---|---|---|---|---|---|
| R1 | 10.0 Hz | **missing** (`battery_status` not logged) | 200.4 Hz | 5 Hz | yes | 0 |
| R2 | **missing** (no `vehicle_local_position`) | 5 Hz (2 instances, #0 used) | 220.4 Hz | **missing** | yes | 5 (79 ms total) |
| R3 | 10.0 Hz | 4.9 Hz (2 instances, #0 used) | 200.0 Hz | 7.9 Hz | yes | 0 |

All present streams had 100 % coverage (no gaps under the default rule). Missing signals appear as **N/A** in the app; nothing is fabricated.

## Preprocessing applied

ULog parsing with PyULog 1.4.0 (selected topics only) → unit conversions as documented in [DATA_SCHEMA.md](DATA_SCHEMA.md) → relative altitude from the median `−z` over the 2 s before take-off → no interpolation of stored samples.

## Results (application)

| Metric | R1 | R2 | R3 |
|---|---|---|---|
| Log duration | 204.41 s | 216.24 s | 238.83 s |
| Airborne duration (land detector) | 199.14 s | **0.00 s** | 233.25 s |
| Max relative altitude | 6.20 m | N/A | 29.98 m |
| Max horizontal speed | 1.88 m/s | N/A | 6.25 m/s |
| Energy (∫ V·I dt) | N/A | 0.0003 Wh | **41.59 Wh** (1 989 mAh) |
| Min voltage / max current | N/A | 23.47 V / 0.34 A | 20.27 V / 56.92 A |
| Battery % (start → end) | N/A | 70 → 70 | 43.97 → 26.05 (17.93 pp) |
| Logged warnings/errors | 0 | 24 | 1 |
| Rule findings (data quality + statistical) | 0 | 0 | 2 |
| Isolation Forest windows | 4 | 2 | 5 |

### Observations (exploratory, not fault diagnoses)

* **R1** is a low hover/position flight (max 6.2 m, max 1.9 m/s). The log has no battery telemetry, so battery metrics are N/A. Isolation Forest flagged three short windows of higher angular-rate RMS around 41–48 s and one of higher acceleration variation at 154 s. These are the most unusual windows of an otherwise uniform flight, and they may be ordinary manoeuvres.
* **R2** is described by its uploader as a "test flight", but the data shows **the vehicle never took off**. The land detector stays `landed = 1`, current is ≈ 0 A, and the flight software logged arming refusals, e.g. "Battery 1: failed to arm", "Preflight Fail: Open Drone ID system missing", "No connection to the ground control station", "GPS PDOP too high". The app reports 0 s airborne and keeps these 24 messages in the *recorded* category, separate from its own inferences. This illustrates why airborne time must come from flight-state data, not from log length.
* **R3** is a ~4-minute flight to 30 m with 56.9 A peak current and 41.6 Wh consumed. The **remaining-increase** rule fires at 5.6–13.4 s: the autopilot's battery estimate rises from 44 % to 52 % shortly after take-off. A plausible explanation is estimator convergence or load compensation. This is an inconsistency in an *estimate* that warrants checking the battery-estimation settings, not evidence of a battery fault. Negative current samples near the end were integrated as recorded (noted). The only logged warning ("Preflight Fail: Yaw estimate error") occurs at 237.4 s, after landing and disarm.

## Independent verification

`scripts/verify_real_world_results.py` recomputes the key metrics with a **second, independent implementation** working directly on PyULog arrays with NumPy (no `core/` code), then compares them with the application. As a third check, it computes airborne time from the autopilot's own text messages (`Takeoff detected` → `Landing detected`).

Result (full table: [real_world_verification.md](real_world_verification.md), raw: [real_world_verification.json](real_world_verification.json)):

* **All 30 comparisons agree:** 24 numeric values match within a relative tolerance of 1e-4, and in 6 cases both implementations report N/A because the signal is absent (R1 battery ×4, R2 altitude/speed ×2). Compared metrics: durations, airborne time, max altitude, max speed, energy, min voltage, max current, battery % consumed, warning count, per-axis acceleration std.
* **Text-based check:** R1 commander take-off→landing 199.144 s vs. land-detector airborne time 199.143 s; R3 233.254 s vs. 233.250 s (differences < 5 ms).

**What this verification does and does not show.** Both implementations use the same definitions and the same parsing library, so the check confirms that the app computes its *documented definitions* correctly (no indexing, unit or integration bugs). It cannot show that the definitions are the best possible ones. The commander-message comparison is a partly independent physical cross-check.

## Limitations

* No fault ground truth exists for these logs, so detector precision/recall on real data is unknown.
* Three logs from three vehicles are not a representative sample.
* Uploader descriptions are unverified (R2 shows they can be inaccurate).
* IMU logging at ~200 Hz limits spectral analysis to < 100 Hz.

Reproduce: download the three logs by ID into `data/external/`, then run `python scripts/verify_real_world_results.py data/external/*.ulg`.
