# DroneLog Analyzer v1.0.0

First public release of a post-flight analysis tool for civilian UAV telemetry (PX4 ULog and CSV).

> ⚠️ Experimental post-flight analysis tool for educational and engineering investigation. Not a certified aviation safety or maintenance decision system.

## Highlights

* **Seven pages:** Flight Overview, Log Upload (PX4 ULog + CSV column mapping), Flight Telemetry (time series, statistics, vibration, Welch spectrum, states, data quality), Battery Analysis (power, energy on irregular timestamps), Anomaly Detection (6 documented rules + explainable Isolation Forest), Flight Comparison, Diagnostic Report (self-contained HTML + CSV).
* **Verification:** every key metric on three public PX4 logs matches an independent NumPy re-implementation, and airborne time matches the autopilot's own take-off/landing messages to within 5 ms. Synthetic flights are also checked against an independent implementation (all 22 values match).
* **Evaluation:** on synthetic ground truth (9 labelled anomalies), the rules find 9/9 events and Isolation Forest finds 3/9 at higher window precision. These numbers check the implementation; they are not a real-world accuracy claim.
* **Privacy:** uploads are processed in memory per session; coordinates and device IDs are never imported; text from uploaded files is escaped (Markdown, HTML); CSV exports are protected against formula injection.
* **Quality:** 121 automated tests (pytest + Streamlit AppTest) and an automated real-browser suite (`scripts/e2e_browser_qa.py`): 226 checks across 7 pages, English/Russian, light/dark, 4 viewport sizes, real and invalid uploads, all downloads.
* **Bilingual:** English and Russian UI (404 translation keys, parity tested).

## Requirements

Python 3.12; dependencies pinned in `requirements.txt` (Linux and Windows wheels verified). Windows users can start the app with `Start_DroneLog_Analyzer.bat` (port 8502, localhost only).

## Known limitations

See [ANALYTICAL_METHODOLOGY.md#limitations](ANALYTICAL_METHODOLOGY.md#limitations) and [TEST_REPORT.md](TEST_REPORT.md#known-limitations-and-open-items). In short: PX4 and CSV only; heuristic thresholds; findings are leads, not diagnoses; no real-world fault ground truth; the first page load after a server start can take 10–25 s on slow disks.
