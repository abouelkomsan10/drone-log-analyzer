# Test report

**Environment:** Windows 11 Home (10.0.26300), Python 3.12.10, pytest 9.2.0, Streamlit 1.68.0, pandas 3.1.2, NumPy 2.5.5, SciPy 1.18.1, scikit-learn 1.10.0, PyULog 1.4.0.
**Command:** `python -m pytest -q -rA tests`
**Result (2026-12-13):** **88 passed, 0 failed, 0 skipped** in ≈ 26 s. Raw output: [test_results.txt](test_results.txt).

Linux/CI: `.github/workflows/ci.yml` runs the same suite on `ubuntu-latest` with Python 3.12. It **has not been executed yet**, because the repository has not been pushed to GitHub.

## Automated tests

| File | Tests | Covers |
|---|---|---|
| `tests/test_parsing.py` | 26 | ULog parsing on a hand-built log (timestamps, take-off altitude reference, unit conversions, messages/levels, privacy: no lat/lon or `sys_uuid`, missing topics, truncated file, corrupt header); invalid uploads (empty, wrong type, binary CSV, no delimiter, size limit); format detection by content; CSV delimiter detection, mapping suggestions, unit conversions (ft, km/h, g, deg/s, fraction → %), vertical sign, ISO 8601 datetimes, unsorted/duplicate rows, multi-rate rows without interpolation, missing time column, message levels; sampling statistics with known values |
| `tests/test_analysis.py` | 29 | Flight durations, airborne time (land detector, altitude fallback, unavailable → N/A), zero-order-hold intervals, time-weighted mean; **energy exact for constant power** (16 V · 10 A · 20 s = 0.8889 Wh), **trapezoid on irregular samples** (180 J), gap exclusion, missing current, battery % consumed, power; voltage-step and remaining-increase detection; RMS of a 1 m/s² sine (1/√2), **Welch peak at 10 Hz**, irregular sampling → resampled + warning, insufficient data, gap → longest segment; rolling statistics; vibration level; **no false rule alarms on a clean signal**; detection of injected gap/vibration/spike/altitude glitch; recorded-message separation; **Isolation Forest reproducibility** and explanation naming the right feature; too few windows; P/R/F1 arithmetic and evaluation; comparison incl. missing signals |
| `tests/test_reporting_and_app.py` | 33 | Formula-injection sanitising (8 cases); CSV round trip; telemetry export of original samples (no interpolation); HTML report escaping, disclaimer and value equality with the app; Russian report with charts; exports; translation completeness (en, ru); translator fallback; synthetic determinism and sample-file consistency; **page rendering of all 7 pages in English and Russian** with Streamlit `AppTest` (14 tests); widget/session key collision regression |

Hand-verifiable fixtures: `tests/ulog_writer.py` writes minimal valid ULog files (format, info, subscription, data and logging messages) with exactly known values. It is used instead of opaque binary fixtures.

## Browser testing (real browser)

Performed against the running app (`http://localhost:8502`), in the Claude desktop browser pane and in headless Microsoft Edge driven through the Chrome DevTools Protocol (`scripts/capture_screenshots.py`):

| Workflow | Result |
|---|---|
| All 7 pages render with the synthetic demo flights, dark and light theme | ✔ |
| CSV upload through the real file input → column mapping UI → *Import CSV* → success message | ✔ (`CSV import via browser: OK`) |
| ULog upload (real 14.7 MB PX4 log R3) → *Parse ULog file* → overview, battery, anomaly pages | ✔ |
| Telemetry tab switching, vibration and Welch spectrum | ✔ |
| HTML report generation and download button | ✔ |
| Russian UI via `?lang=ru` | ✔ |

### Defects found by testing and fixed

| Found by | Defect | Fix |
|---|---|---|
| unit test | Mixed-precision ISO timestamps parsed as NaT (pandas infers one format) | `format="ISO8601"` with `"mixed"` fallback |
| unit test | Airborne mask was a closed interval and counted the landing sample | half-open `[start, end)` |
| AppTest | `t("upload.download_demo", key=…)` clashed with the translator's parameter | positional-only parameter |
| AppTest | Sidebar selectbox `format_func` + session value incompatible | options are unique display labels |
| browser | `st.form("det_cfg")` reused a session-state key → crash on first visit to Anomaly Detection | renamed + regression test (AppTest bare mode does not enforce this rule) |
| browser | Uploading a new file after an import lost the file (uploader identity changed) | fresh uploader key after each import |
| browser | Scroll-zoom on charts trapped page scrolling | disabled scroll-zoom |
| browser | White logo text invisible in the light theme | logo with its own dark background |
| real logs | Isolation Forest scope message said "airborne state unavailable" for a log that never took off | distinct message |
| launcher run | Port check never matched (trailing space from `echo`) and relied on Streamlit refusing the port | single anchored `findstr` |

## Launcher (actually executed)

| Scenario | Observed |
|---|---|
| Fresh start (no server) | existing `.venv` reused; no install marker yet → `pip install -r requirements.txt` ran (already satisfied) and wrote the marker → server window started on 127.0.0.1:8502 → identity check → browser opened. The creation of a brand-new `.venv` by the launcher was not exercised (the venv already existed). |
| Second run while running | "DroneLog Analyzer is already running" in ≈ 2 s, no second server process |
| Port held by another application (tested on a copy pointed at port 8501) | refused with an error; the other application kept running |

## Not tested

* Linux execution (CI prepared, not run); Streamlit Community Cloud deployment (not deployed, awaiting approval).
* Logs from PX4 versions older than v1.15, and very large logs (> 50 MB are rejected by design).
* Screen-reader accessibility was not formally audited. Chart colours were validated for colour-vision deficiency with the dataviz palette checker (all-pairs, both themes).
