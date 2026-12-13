# Analytical methodology

All defaults below are the values of `core.anomalies.DetectionConfig`. All of them can be changed on the Anomaly Detection page.

## 1. Sampling and data quality

For a stream with sorted timestamps `t₁…tₙ` and intervals `Δtᵢ = tᵢ₊₁ − tᵢ`:

* **Rate** = 1 / median(Δt > 0). The median is robust to occasional long intervals.
* **Jitter** = std(Δt) / mean(Δt), the coefficient of variation.
* **Gap**: Δt > max(5 · median Δt, 0.5 s).
* **Coverage** = 100 % · (1 − Σ gap Δt / (tₙ − t₁)).
* **Duplicate timestamps**: Δt = 0.

The state stream is excluded from gap detection, because PX4 publishes state topics on change.

## 2. Flight state and durations

* **Log duration** = last − first sample over all streams.
* **Airborne duration** = Σ intervals where `landed = 0`, treating each state sample as valid until the next one (zero-order hold); the last sample holds to the end of the log. Masks are half-open `[start, end)`.
* **Fallback** (no land detector): relative altitude > 1 m, labelled **ESTIMATE** everywhere.
* Average altitude/speed are sample means over airborne samples. A time-weighted mean helper exists for irregular data.

## 3. Battery

* **Power** `Pᵢ = Vᵢ · Iᵢ` [W], only on samples where both are recorded.
* **Energy** `E = Σ ½ (Pᵢ + Pᵢ₊₁)(tᵢ₊₁ − tᵢ)` [J], trapezoidal rule on the *actual* timestamps, so irregular sampling is handled exactly for piecewise-linear power. Intervals longer than the gap threshold are **not integrated**; their total is reported, so the result is a lower bound. Wh = J / 3600.
* **Charge** `Q = Σ ½ (Iᵢ + Iᵢ₊₁) Δt` [A·s]; mAh = A·s / 3.6.
* **Battery % consumed** = first − last recorded `remaining_pct`. This is the flight controller's estimate, not a measurement.

*Hand check (unit test):* V = 10 V, I = t A on t = {0, 1, 3, 6} s gives ∫ 10t dt = 180 J. The implementation returns exactly 180 J.

## 4. Signal and vibration analysis

* Per axis: mean, **RMS** = √(mean x²), **std** (sample, ddof = 1), peak |x|, peak-to-peak. The RMS of accel z includes gravity, so std is the vibration indicator.
* **Rolling statistics**: trailing time-based windows (`pandas` `"1000ms"`), so irregular sampling is handled correctly.
* **Vibration level**: |a| = √(ax² + ay² + az²); high-pass by subtracting a centred 1 s moving average; then a 1 s moving RMS.
* **Welch PSD** (SciPy): Hann window, 50 % overlap, constant detrend, density scaling. Before computing:
  1. Non-finite values are removed and the data sorted.
  2. Only the **longest continuous segment** is used, with no gap > 3 · median Δt. The excluded time is reported.
  3. If the jitter CV > 0.05, the segment is **linearly resampled** at the median rate and marked `resampled`.
  4. At least 4 · nperseg / 2 samples are required, otherwise no spectrum.
  5. Frequency resolution fs / nperseg and the Nyquist limit fs / 2 are always shown, with a warning about aliasing above Nyquist.

*Check:* the synthetic model puts vibration at 37 Hz and 21.5 Hz. The Welch peak for synthetic flight A is reported at 37.1 Hz (bin width 0.39 Hz).

## 5. Rule-based and statistical detection

| Kind | Category | Rule (defaults) |
|---|---|---|
| `voltage_step` | statistical | ΔVᵢ = V(tᵢ) − V(latest sample ≤ tᵢ − 1 s); flag \|ΔV\| > max(0.5 V, 6 · 1.4826 · MAD(ΔV)). No comparison across gaps (reference must be within 2 s). |
| `telemetry_gap` | data quality | Δt > max(5 · median Δt, 0.5 s), per stream (state excluded) |
| `invalid_value` | data quality | ±∞, or finite values outside generous plausibility bounds: altitude [−200, 10 000] m, speed ≤ 150 m/s, \|accel\| ≤ 160 m/s² (≈16 g), \|gyro\| ≤ 35 rad/s (≈2000 °/s), voltage [0, 100] V, current [−100, 500] A, remaining [0, 100] %, temperatures [−60, 125] °C |
| `high_vibration` | statistical | vibration RMS > 3 × **baseline**, where baseline = median vibration RMS over the airborne period of the same flight. Findings within 3 s of take-off/landing are annotated. |
| `alt_rate_mismatch` | statistical (inconsistency) | \|(alt(t) − alt(t − 1 s)) / Δt − mean(v_z)\| > 3 m/s, requiring 0.5 s < Δt < 2 s |
| `remaining_increase` | statistical (inconsistency) | remaining % rises > 5 percentage points above its running minimum |
| `recorded_message` | recorded | messages logged by the flight software with level ≤ WARNING; never mixed with inferred findings |

1.4826 · MAD estimates the standard deviation for normally distributed data and is robust to outliers. Flagged samples less than 1 s apart are merged into one finding.

## 6. Isolation Forest

**Idea.** An Isolation Forest builds random trees that split the data on random features at random thresholds. Unusual points end up alone after fewer splits, so the average path length is short. The score `−score_samples` is higher for points that are easier to isolate.

**Features**, aggregated per 1 s window from the original samples (no interpolation):

| Feature | Definition |
|---|---|
| `accel_vib` | std of \|a\| in the window |
| `gyro_rms` | √mean(\|ω\|²) |
| `voltage_delta` | last − first voltage in the window |
| `current_mean` | mean current |
| `alt_vz_residual` | \|Δalt/Δt − mean v_z\| |
| optional: `speed_h_mean`, `alt_mean`, `speed_v_mean` | — |

Defaults use the first five. They describe *behaviour* (variation, change, consistency) rather than *level* (altitude, absolute voltage), so normal trends such as gradual battery discharge are not flagged.

**Procedure:** airborne windows only (if known) → drop windows missing any selected feature (count reported) → `RobustScaler` → `IsolationForest(n_estimators=200, contamination=0.02, random_state=42)` → windows predicted −1 are flagged → adjacent windows merged.

**Explanation:** for each flagged interval, the three features with the largest robust z-score `(x − median) / (1.4826 · MAD)` across all used windows are reported with their values.

**Reproducibility:** fixed `random_state`. A unit test verifies identical scores on repeated runs.

## 7. Evaluation on synthetic ground truth

* **Window level:** the timeline is cut into 1 s windows. A window is a true positive if it overlaps both a labelled anomaly and a finding of the method. Precision = TP / (TP + FP), recall = TP / (TP + FN), F1 = 2PR / (P + R).
* **Event level:** recall = labelled events overlapped by ≥ 1 finding; precision = findings overlapping ≥ 1 labelled event.
* Recorded messages are excluded. Results: [synthetic_evaluation.md](synthetic_evaluation.md).

## Limitations

1. Thresholds are documented heuristics chosen for small civilian multirotors, not manufacturer or regulatory limits.
2. Statistical and ML findings mark intervals for investigation. None is a confirmed fault.
3. The vibration baseline is relative to the same flight. A flight that vibrates badly throughout will not be flagged.
4. Spectra cannot resolve content above the logged Nyquist frequency. Default PX4 logging (≈200 Hz IMU in the tested logs) cannot see higher motor harmonics.
5. Energy is a lower bound when gaps exist. Battery % is the autopilot's estimate.
6. Isolation Forest results depend on features, window size and contamination. With contamination 0.02, about 2 % of windows are always flagged, even in a normal flight.
7. Synthetic evaluation is circular to a degree: the same author designed the anomalies and the rules.
8. The real-world logs have no fault ground truth, so real-world detector accuracy is unknown.
9. Supported formats: PX4 ULog (tested on v1.15–v1.18 logs) and CSV only.
