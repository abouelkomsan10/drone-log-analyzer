# DroneLog Analyzer

**Understand your flight. Investigate anomalies.**
*Система анализа полётных данных и диагностики беспилотных летательных аппаратов* — [Русская версия](README.ru.md)

**Live demo:** [https://dronelog-analytics.streamlit.app/](https://dronelog-analytics.streamlit.app/) (Streamlit Community Cloud)

DroneLog Analyzer is a post-flight analysis tool for civilian drone telemetry. It reads **PX4 ULog** files and **CSV** telemetry, then computes flight metrics, battery energy, vibration statistics and spectra, and flags intervals worth investigating with **explainable rule-based checks** and an **Isolation Forest** model. It produces a downloadable **HTML diagnostic report** and CSV exports.

> ⚠️ This is an experimental post-flight analysis tool for educational and engineering investigation. It is not a certified aviation safety or maintenance decision system.

![Flight overview of a real PX4 flight](screenshots/09_overview_real_px4_log.png)

## Features

| Page | What it does |
|---|---|
| **Flight Overview** | Log vs. airborne duration (from the land detector), altitude/speed statistics, battery start/end, energy, logged warnings, anomaly count, data coverage, interactive timeline |
| **Log Upload** | PX4 `.ulg` (PyULog) and `.csv`/`.csv.gz` with a column-mapping and unit-conversion UI; content-based validation; synthetic demo flights; CSV template |
| **Flight Telemetry** | Interactive time series with time-range selection; min/max/median/std, sampling rate, missing data; RMS/rolling statistics; vibration level vs. baseline; Welch PSD with sampling checks; states, messages, GPS quality, data-quality table; CSV export |
| **Battery Analysis** | Voltage, current, remaining %, power `P = V·I`, energy by trapezoidal integration on irregular timestamps (gaps excluded), voltage-step and battery-estimate consistency checks |
| **Anomaly Detection** | 6 documented rules + Isolation Forest (configurable features, contamination, trees, seed) with robust z-score explanations; recorded warnings kept separate; precision/recall/F1 against synthetic ground truth |
| **Flight Comparison** | Two flights side by side: metrics table, overlays aligned at take-off, vibration and findings charts |
| **Diagnostic Report** | Self-contained HTML report (provenance, summary, statistics, battery, signals, findings, data quality, suggestions, limitations) and CSV exports protected against formula injection |

Also included: English/Russian UI, light/dark themes, a Windows launcher, 121 automated tests, an automated real-browser QA suite, and GitHub Actions CI.

## Verified results

* **Real PX4 logs** (three public CC-BY logs from PX4 Flight Review, kept outside the repository): every key metric matches an **independent re-implementation** written directly against PyULog/NumPy. On the two logs where the flight software logged `Takeoff detected` / `Landing detected`, the computed airborne time agrees with those messages to within 4 ms. See [docs/REAL_WORLD_EVALUATION.md](docs/REAL_WORLD_EVALUATION.md).
* **Synthetic ground truth** (9 labelled anomalies in 2 flights): rules found 9/9 events. Isolation Forest found 3/9 events with higher window precision (0.86–0.89). See [docs/synthetic_evaluation.md](docs/synthetic_evaluation.md). These synthetic scores show that the detectors work as designed. They are **not** a real-world accuracy claim.
* **Synthetic verification:** an independent NumPy implementation agrees on 22/22 values. See [docs/synthetic_verification.md](docs/synthetic_verification.md).
* **Tests:** 121 automated tests passed (`pytest`), and 226 real-browser checks passed in headless Google Chrome, covering every page and control, EN/RU, light/dark, mobile/tablet viewports, real and invalid uploads, and downloads (Windows 11, Python 3.12.10). See [docs/TEST_REPORT.md](docs/TEST_REPORT.md).
* **Online check (16 Dec 2026):** the public app at https://dronelog-analytics.streamlit.app/ was opened from a fresh, signed-out browser profile; it loads without sign-in, and its identity file matches this project. The full real-browser suite against the public URL was **not completed**: it was stopped early, after 190 checks passed and 1 failed (the session-isolation check did not see an uploaded file appear in its own session; cause not investigated). All other test results come from the local application.

## Screenshots

All screenshots were captured from the running application (`scripts/capture_screenshots.py`); real-log screenshots use the public PX4 log R3 (no coordinates are shown or imported).

| Telemetry: vibration and Welch spectrum | Anomaly detection with synthetic ground truth |
|---|---|
| ![Vibration and spectrum](screenshots/04_telemetry_vibration_spectrum.png) | ![Anomaly detection](screenshots/06_anomaly_detection_synthetic.png) |
| **Battery analysis of a real PX4 flight** | **Flight comparison** |
| ![Battery](screenshots/10_battery_real_px4_log.png) | ![Comparison](screenshots/07_flight_comparison.png) |
| **CSV column mapping** | **Russian UI · light theme · phone** |
| ![CSV mapping](screenshots/02b_csv_column_mapping.png) | ![Russian](screenshots/12_anomalies_russian_ui.png) ![Light](screenshots/01_overview_synthetic_light.png) ![Mobile](screenshots/13_mobile_overview.png) |

## Quick start (Windows)

Double-click **`Start_DroneLog_Analyzer.bat`**. On first run it creates `.venv` and installs the pinned dependencies. It then starts the server on **http://localhost:8502** (bound to 127.0.0.1 only) and opens your browser. If DroneLog Analyzer is already running, it reuses that server. If port 8502 belongs to another program, it stops with a message and leaves that program alone.

Manual start (any OS):

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt      # Linux/macOS: .venv/bin/python
.venv/Scripts/python -m streamlit run app.py --server.port 8502 --server.address 127.0.0.1
```

Run the tests: `python -m pip install -r requirements-dev.txt && python -m pytest -q`

## Usage

1. **Log Upload** — drop a `.ulg` file and click *Parse ULog file*, or drop a CSV, check the suggested column mapping and units, and click *Import CSV*. Two synthetic demo flights are loaded automatically.
2. Choose the **active flight** in the sidebar and move through the pages.
3. **Anomaly Detection → Detection settings** changes thresholds and Isolation Forest parameters. Every page and the report use the same settings.
4. **Diagnostic Report** — click *Generate HTML report* and download it, plus the CSV exports.

Light/dark theme: ⋮ menu → *Settings*. Language: sidebar selector (or `?lang=ru` in the URL).

**Troubleshooting.** The first visit after starting the server shows a loading notice. Loading can take 10–25 s when the project folder is synced by OneDrive; later visits are fast. If a page stays empty, try a private/incognito window: browser extensions that translate or rewrite pages can break Streamlit apps.

## Project structure

```
app.py                  Streamlit entry point (navigation, sidebar, theme CSS)
views/                  the 7 pages (UI only)
components/             session state, UI helpers
core/                   analysis code, no Streamlit imports
  ulog_parser.py csv_loader.py validation.py telemetry.py
  flight_metrics.py battery.py signal_analysis.py anomalies.py
  analysis.py comparison.py reporting.py charts.py explain.py i18n.py synthetic.py demo.py
locales/                en.json, ru.json (404 keys each)
data/sample/            SYNTHETIC demo flights + ground-truth labels
data/templates/         CSV template
scripts/                generate_demo_data, verify_real_world_results, verify_synthetic_calculations,
                        evaluate_synthetic, e2e_browser_qa, capture_screenshots, cdp_browser
tests/                  pytest suite + a minimal ULog writer for hand-verifiable logs
docs/                   documentation (see below)
```

## Documentation

[Project overview](docs/PROJECT_OVERVIEW.md) · [Architecture](docs/ARCHITECTURE.md) · [Data schema](docs/DATA_SCHEMA.md) · [Analytical methodology](docs/ANALYTICAL_METHODOLOGY.md) · [Academic case study](docs/ACADEMIC_CASE_STUDY.md) · [Real-world evaluation](docs/REAL_WORLD_EVALUATION.md) · [Test report](docs/TEST_REPORT.md) · [Deployment](docs/DEPLOYMENT.md) · [Portfolio materials](docs/PORTFOLIO_MATERIALS.md) · [Defense questions](docs/DEFENSE_QUESTIONS.md) · [Implementation plan](IMPLEMENTATION_PLAN.md)

**Portfolio reports (PDF):** [English](docs/reports/DroneLog_Analyzer_Portfolio_Report_EN.pdf) · [Русский](docs/reports/DroneLog_Analyzer_Portfolio_Report_RU.pdf)

## Privacy

Uploaded files are processed in memory, per browser session, and are never written to disk. Only the public synthetic demo data is cached across sessions. Latitude/longitude and device identifiers (`sys_uuid`) are never imported from ULog files. Real flight logs used for evaluation are **not** in this repository.

## Limitations (summary)

Supported formats are PX4 ULog and CSV only (no DJI/ArduPilot). Thresholds are documented heuristics, not manufacturer limits. Statistical and ML findings are leads to investigate, not fault diagnoses. Vibration baselines are relative to the same flight. Battery health is not assessed. The real-world evaluation has no fault ground truth. Details: [docs/ANALYTICAL_METHODOLOGY.md](docs/ANALYTICAL_METHODOLOGY.md#limitations).

## License

Code: MIT ([LICENSE](LICENSE)). Third-party libraries keep their own licenses. Real-world logs referenced in the docs belong to their uploaders and are published on PX4 Flight Review under "CC-BY PX4" (CC BY 4.0). They are attributed, not redistributed.
