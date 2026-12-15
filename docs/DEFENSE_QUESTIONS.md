# Technical interview / defense questions

**1. Why separate `core/` from the Streamlit pages?**
So every calculation can be unit-tested without a UI, reused by scripts (verification, evaluation, screenshots) and by the HTML report. `core/` never imports Streamlit. `analyze()` returns one `FlightAnalysis` object that both the pages and the report read, which guarantees that the report shows the app's numbers.

**2. How do you compute airborne time, and why not just use log length?**
From `vehicle_land_detected.landed`: the sum of intervals with `landed = 0`, where each state sample holds until the next (zero-order hold). Log length includes pre-arm and post-landing time. Real log R2 was 216 s long but 0 s airborne. Without a land detector, I fall back to altitude > 1 m and label the result an estimate.

**3. How is relative altitude derived from PX4 data?**
`vehicle_local_position.z` is NED (down positive) relative to the estimator origin, which can differ from the take-off point. I use `−z` and subtract the median of `−z` over the 2 s before the first take-off. Samples with `z_valid = 0` become missing.

**4. How do you integrate energy with irregular sampling?**
With the trapezoidal rule on the real timestamps: E = Σ ½(Pᵢ+Pᵢ₊₁)(tᵢ₊₁−tᵢ). It is exact for piecewise-linear power and needs no resampling. A unit test with P = 10t on t = {0, 1, 3, 6} gives exactly 180 J.

**5. What happens to energy across data gaps?**
Intervals longer than max(5·median Δt, 0.5 s) are not integrated, because the power during the gap is unknown. The skipped time is reported, so the result is explicitly a lower bound.

**6. Why the median for sampling rate and MAD for thresholds?**
Both are robust: one long gap or a few outliers barely move them, while the mean and standard deviation would be distorted by exactly the anomalies I want to find. 1.4826·MAD estimates σ for normally distributed data.

**7. What does Welch's method assume, and how do you check it?**
Uniform sampling and a long enough stationary segment. I use the longest gap-free segment, measure timestamp jitter, linearly resample if the CV exceeds 0.05 (and label the result), require at least 4·nperseg/2 samples, and always display the frequency resolution and the Nyquist limit.

**8. What is aliasing, and why does it matter here?**
Signal content above fs/2 appears at wrong, lower frequencies. PX4 logs IMU data at about 200 Hz by default, so motor harmonics above 100 Hz cannot be resolved. The app warns about this instead of interpreting such peaks.

**9. Why is the vibration baseline relative to the same flight?**
Absolute acceptable vibration depends on the airframe, IMU mounting and filtering, and I have no validated universal threshold. A relative baseline (3× the airborne median) finds *changes within a flight*. The limitation: a flight that vibrates badly throughout is not flagged.

**10. Why does the altitude-rate check exist?**
Altitude and vertical speed should agree physically: Δh/Δt ≈ v_z. A large mismatch points to a sensor glitch or estimator reset. In the synthetic data it detected the +8 m altitude step, while vertical speed stayed smooth.

**11. How does Isolation Forest work?**
It builds random trees that split on random features at random thresholds. Anomalous points get isolated in fewer splits, so the average path length is short and the anomaly score is high. It needs no labels, which fits logs without fault ground truth.

**12. Which features did you choose, and why not raw altitude or voltage?**
Window std of |a|, angular-rate RMS, voltage change, mean current and the altitude-rate residual. They describe behaviour, not level. With level features, the highest altitude or the end of the battery discharge would always look "anomalous".

**13. How do you explain an Isolation Forest result?**
For each flagged window I report the three features with the largest robust z-score relative to all windows of the flight, with their values. A test checks that the vibration burst is explained by `accel_vib`.

**14. What does `contamination = 0.02` mean, and what is its downside?**
The model flags the most unusual ~2 % of windows. Even a perfectly normal flight therefore gets a few flags. That is why ML findings are labelled as exploratory leads and shown separately from recorded warnings.

**15. How did you evaluate the detectors?**
On synthetic flights with nine labelled anomalies: window-level P/R/F1 (1 s windows) and event-level P/R. Rules: 9/9 events, window precision ≈ 0.7, limited by ~1 s temporal smearing. Isolation Forest: 3/9 events at window precision ≈ 0.86–0.89. I state clearly that this is partly circular, because I designed both the anomalies and the rules.

**16. How did you verify results on real logs without ground truth?**
With a second implementation working directly on PyULog arrays in NumPy, compared against the app: all 30 comparisons agree. As a cross-check from a different source, airborne time matched the autopilot's own "Takeoff/Landing detected" messages to within 5 ms. That verifies my definitions are computed correctly, but not that they are the best definitions.

**17. How do you avoid fabricating data?**
Missing topics stay missing and show as N/A. The canonical streams keep the original samples; only unit conversion, sorting and exact-duplicate removal are applied, and each is logged. CSV rows with empty cells are not filled. Resampling happens only inside the spectrum analysis and is labelled there.

**18. What privacy and security measures are there?**
Coordinates and `sys_uuid` are never imported. Uploads stay in session memory, and only the public demo data is cached across sessions. Uploads are limited to 50 MB and validated by content. Report text is HTML-escaped. CSV exports neutralise formula injection (`=`, `+`, `−`, `@`, …). The local server binds to 127.0.0.1.

**19. Which bugs did testing find?**
Examples: pandas parsed mixed-precision ISO timestamps as NaT; the airborne mask counted the landing sample (closed vs. half-open interval); a Streamlit form key collided with a session-state key and crashed the anomaly page on first visit (found only in a real browser, so I added a regression test); the uploader lost files after an import; and the launcher's port check never matched because of a trailing space. The final QA pass found eight more, among them a crash on a bit-flipped (corrupted) real log, file-derived text rendered as Markdown (a content-injection risk), and invalid Streamlit theme options that were silently ignored. Each now has a regression test that fails on the old code.

**20. What would you do next with more time and data?**
Collect a labelled real-world dataset (e.g. documented propeller damage, battery faults) to measure real precision and recall. Use high-rate IMU topics for better spectra, estimator innovation topics for stronger consistency checks, and per-cell battery voltages where they are logged.
