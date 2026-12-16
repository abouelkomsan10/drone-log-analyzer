# Test report

Final QA: 2026-12-15; session-isolation fix and re-run of all suites: 2026-12-16. Windows 11 Home (10.0.26300), Python 3.12.10, Google Chrome 159, Streamlit 1.68.0, pandas 3.1.2, NumPy 2.5.5, SciPy 1.18.1, scikit-learn 1.10.0, PyULog 1.4.0, pytest 9.2.0.

| Suite | Command | Result |
|---|---|---|
| Automated unit/integration/UI tests | `python -m pytest -q tests` | **128 passed, 0 failed, 0 skipped** ([raw output](test_results.txt)) |
| Real-browser end-to-end suite | `python scripts/e2e_browser_qa.py` | **232 passed, 0 failed** of 232 checks ([results](qa/e2e_results.md)) |
| Independent verification, real logs | `python scripts/verify_real_world_results.py data/external/*.ulg` | 30/30 comparisons agree + 2 text cross-checks ([table](real_world_verification.md)) |
| Independent verification, synthetic | `python scripts/verify_synthetic_calculations.py` | 22/22 values match ([table](synthetic_verification.md)) |
| Synthetic detection evaluation | `python scripts/evaluate_synthetic.py` | see [synthetic_evaluation.md](synthetic_evaluation.md) |
| Linux installability | `pip download --platform manylinux… --python-version 3.12 --only-binary=:all: -r requirements.txt` | binary wheels found for all 7 packages |
| GitHub Actions CI (Ubuntu) | `.github/workflows/ci.yml` | **124 passed, 4 skipped** (real-log tests; the logs are not in the repository) |
| Public app, real-browser suite | `python scripts/e2e_browser_qa.py --base https://dronelog-analytics.streamlit.app/~/+` | **232 passed, 0 failed** of 232 checks, 16 Dec 2026, revision 1.0.1 ([results](qa/cloud/e2e_results.md)) |

## 1. Automated tests (pytest)

| File | Tests | Covers |
|---|---|---|
| `test_parsing.py` | 26 | ULog parsing on a hand-built log (timestamps, take-off altitude reference, unit conversions, messages, privacy: no lat/lon or `sys_uuid`, missing topics, truncation, corrupt header); invalid uploads; format detection; CSV delimiter/mapping/unit conversions, ISO 8601, unsorted/duplicate rows, multi-rate rows, missing time column, message levels; sampling statistics |
| `test_analysis.py` | 29 | durations, airborne time (land detector, altitude fallback, N/A); **exact energy** (constant power; trapezoid on irregular samples = 180 J); gap exclusion; voltage-step and battery-estimate checks; RMS of a sine; **Welch peak at 10 Hz**; irregular sampling; rolling statistics; vibration level; no false alarms on clean signals; detection of injected anomalies; Isolation Forest reproducibility and explanation; P/R/F1; comparison |
| `test_reporting_and_app.py` | 35 | formula-injection sanitising; CSV export of original samples; HTML report escaping and value equality; Russian report; translation completeness; synthetic determinism; **all 7 pages render in English and Russian (AppTest)**; widget/session key collisions; **Streamlit config contains only valid options**; flight-library cap |
| `test_edge_cases.py` | 23 | single samples, identical timestamps, all-NaN signals, negative time, state-only and never-airborne logs, constant signals, ±∞ and absurd values, huge gaps, odd CSVs (one row, only duplicates, empty column, decimal commas, UTF-16), **truncated real logs (10/50/90 %)**, **bit-flipped real log**, implausible timestamps; each through analyze → HTML report (EN/RU) → CSV exports → comparison |
| `test_security.py` | 8 | Markdown/LaTeX escaping of file-derived text; Plotly hover-label escaping; crafted file name + log message rendered on Overview, Anomaly Detection and Battery pages without active links/images/HTML |
| `test_session_isolation.py` | 7 | independent sessions in one process (shared caches really shared): two users upload a ULog and a CSV through the real Upload page and see only their own flight, analysis and HTML report; CSV preview cache per session; same file in two sessions = two separate copies; shared demo data not modified by any page; static guards: only the synthetic demo loaders are cached across sessions, no module-level containers in pages |

The `test_edge_cases.py` real-log tests use the git-ignored logs in `data/external/`. Where those logs are missing (CI), they are skipped, not faked.

## 2. Real-browser end-to-end suite

`scripts/e2e_browser_qa.py` starts a separate headless Google Chrome with a temporary profile and drives the running app at `http://localhost:8502` with **real mouse and keyboard events** through the Chrome DevTools Protocol. Button labels come from the locale files. Displayed values are compared with the analysis core, and downloaded files are parsed.

| Area | What is exercised |
|---|---|
| Pages × languages × themes | all 7 pages in English and Russian, dark and light: title, no exception or dialog, every chart drawn, no untranslated keys, theme background colour, no console errors |
| Language switch | sidebar selector EN → RU → EN; translation persists across pages |
| Controls | overview values = core; expanders; sidebar active-flight switch; telemetry toggle, signal multiselect, **time-range slider (keyboard)**, CSV export limited to the selected range, all 4 tabs, sensor/statistic radios, axis selector, Welch segment slider, spectrum axes; battery values = core; anomaly list = detector count, finding details, **category filter**, *max shown*, CSV export; **settings form apply** (recount matches core) **and propagation to the Overview**, **reset**; comparison charts, same-flight warning, CSV (Δ duration = 120 s); report CSV downloads, HTML with/without charts; template and demo downloads (byte-identical), *load demo*, library *make active* / *remove* |
| Responsive | 1024×768, 768×1024 (touch) and 390×844 (mobile emulation): every page renders, no horizontal overflow; on phones the first load shows the content (sidebar collapsed) |
| Uploads | synthetic A/B as `.csv.gz` through the mapping UI; the **three real PX4 logs**: parse, Overview shows the independently verified airborne time and energy, Telemetry/Signal/Battery/Anomaly/Report pages render; comparison of real flights; library cap |
| Invalid files / edge cases | empty CSV, fake `.ulg`, binary `.csv`, CSV without time column, header only, single column, random bytes behind a ULog header, truncated real log, `.bin` extension, 51 MB file |
| Privacy | three independent Chrome instances: users 1 and 2 upload different real logs and each sees only its own flight and its verified Overview values; a third session opened afterwards sees only the public demo flights |

## 3. Defects found during final QA and fixed

| # | Found by | Defect | Fix | Regression test |
|---|---|---|---|---|
| 1 | security review | File-derived text (file names, CSV column names in errors, log messages) rendered as **Markdown** → a crafted file could show links/images (external requests) or LaTeX | `md_escape()` on all file-derived text in Markdown elements | `test_security.py` (fails on the old code, verified) |
| 2 | security review | Log-message text and flight names in **Plotly** hover/legend labels (HTML subset rendered) | `html.escape` for those labels | `test_plotly_hover_text_is_escaped` |
| 3 | edge-case tests | A **bit-flipped real ULog** produced timestamps of −7·10¹⁰ s and **crashed** the rolling-window analysis (`OutOfBoundsTimedelta`) | samples > 24 h from the stream median and messages outside the data span are removed and noted | `test_implausible_timestamps_removed_and_noted`, `test_bitflipped_real_log…` |
| 4 | browser timing | First visit after a server start showed only a blank skeleton for ~15–25 s (imports read from the OneDrive-synced `.venv`). This most likely explains the "blank page in Chrome" report: the page was opened ≈ 4 s after the server started. | a translated loading notice now appears ≈ 1.4 s after opening, before the heavy imports | measured in the browser (see §5) |
| 5 | server log | `theme.dark.base` / `theme.light.base` are **invalid** in Streamlit 1.68 and were silently ignored (warnings in the log) | removed (themes are set by explicit colours) | `test_streamlit_config_has_only_valid_options` (fails on the old config, verified) |
| 6 | QA harness review | One E2E check ("library keeps at most 4 flights") was hard-coded to pass | replaced by a real assertion; pytest for the cap logic added | `test_flight_library_is_capped_and_keeps_active` |
| 7 | mobile screenshot review | On phones the sidebar opened **expanded and covered the whole page** (`initial_sidebar_state="expanded"`) | `"auto"`: expanded on desktop, collapsed on phones | E2E check "first load: sidebar collapsed, page content not covered" (390×844, fresh visitor) |
| 8 | mobile screenshot review | Timeline legend and chart toolbar overlapped the first subplot title on narrow screens | legend below the time axis; top margin for the toolbar | visual check of desktop and mobile screenshots |
| 9 | online E2E run | "Upload visible in its own session" failed on Streamlit Cloud. Cause: a **test-harness race**, not a data leak: the harness clicked *Parse ULog file* before the 14.7 MB file had reached the remote server, so the button did not exist yet; the missed click and the import timeout were not checked. The cross-session check passed. | the harness waits for the import button (or an error) and reports a missed click or timeout as FAIL; the isolation scenario now uses three sessions and two datasets; the app code was audited (uploads, analyses, CSV cache and reports only in `st.session_state`; the shared cache holds only synthetic demo data, which is copied before modification) | `test_session_isolation.py` (7 tests; three injected leaks — shared flight library, shared analysis cache, in-place change of demo data — each make at least one test fail) |

Earlier development defects (10, fixed before this QA pass) are listed in the git history: mixed-precision ISO timestamps, closed vs. half-open airborne mask, translator keyword clash, sidebar selectbox/AppTest incompatibility, form/session key clash, uploader reset after import, scroll-zoom trap, light-theme logo contrast, Isolation Forest scope wording, launcher port check.

## 4. Independent verification of calculations

* **Real logs:** a second implementation (PyULog + NumPy, no `core/` code) agrees on 30/30 comparisons (24 numeric within 1e-4 relative, 6 both N/A). Airborne time matches the autopilot's `Takeoff/Landing detected` messages to within 5 ms. Re-run after the timestamp fix: byte-identical output.
* **Synthetic flights:** NumPy on the raw CSV agrees on 22/22 values, including energy, charge, gap time and per-axis std (1e-6 relative). The vibration peak from an independent `numpy.fft` periodogram (37.00 Hz) agrees with the app's Welch estimate (37.01 Hz) for flight A. For flight B the accel-X spectrum is dominated by the injected 400 m/s² spike (peak near 0 Hz in both), so that comparison is degenerate.
* **In the browser:** Overview/Battery values for synthetic flight A and for all three real logs equal the core's values (E2E checks).

## 5. Performance and memory (this machine)

| Measure | Value |
|---|---|
| Parse + analyse one flight (warm process) | ≈ 0.4–4 s to load (ULog parse up to 4 s), ≈ 1 s analysis, ≈ 2–3 s HTML report with embedded charts (5–6 MB) |
| Peak Python allocation per flight (tracemalloc) | 36–59 MB |
| Real 8–15 MB ULog: upload → parse → success message in the browser | 8.0–8.5 s |
| Second and later sessions: full Overview script run | 0.8 s (AppTest) |
| **First visit after server start** | loading notice ≈ 1.4 s; metrics ≈ 11 s; all charts 15–25 s. Dominated by first-time imports from the OneDrive-synced folder (≈ 15 s of file reads in the profile) |
| Server working set | 300 MB at the start of the final browser suite → 369 MB after all uploads (several sessions alive), 333 MB at the end |

## 6. Security and privacy review

* Uploads: size limit 50 MB (server config and code), content-based format detection, PyULog errors caught and shown as messages.
* No file is written to disk; uploaded data lives in `st.session_state`; `st.cache_resource` is used only for the public synthetic demo; **session isolation verified in a real browser**.
* ULog: only allow-listed metadata; coordinates and `sys_uuid` never imported (tested).
* Output encoding: HTML report escaped; Markdown and Plotly labels escaped (fixed in this pass); CSV formula injection neutralised.
* Raw HTML (`unsafe_allow_html`) is used only for constant CSS, translated page titles and HTML-escaped category pills.
* Local server binds to 127.0.0.1; XSRF protection on; the launcher never touches processes it did not start (identity file check).
* Repository scan: no local paths, e-mail addresses, coordinates, device IDs or real logs in tracked files.

## Known limitations and open items

* **"Blank page" in your Chrome:** not reproduced in clean Chrome profiles, which render fully. The most likely cause was the cold-start skeleton (fixed by the loading notice). A browser extension in your profile (several extensions there modify pages or traffic) cannot be excluded without access to that profile, because Chrome 159 does not allow loading extensions into a test profile.
* The cold first load is slow (15–25 s) when the project and `.venv` live in OneDrive; moving them to a non-synced folder would help. On the public app, the first Flight Overview render in a fresh browser session took 12.1 s in the run of 16 Dec 2026 (app already awake).
* In one of three local full runs the second browser of the isolation scenario reported "file input not found" (its upload page had no file input within 30 s); the cross-session check in that run passed. It did not recur in two further full runs, an isolation-only run, or the online run; the harness now records page state for this case.
* Accessibility was not formally audited (keyboard navigation of sliders works; chart colours pass the colour-vision-deficiency palette check).
* Analytical limitations: [ANALYTICAL_METHODOLOGY.md#limitations](ANALYTICAL_METHODOLOGY.md#limitations).
