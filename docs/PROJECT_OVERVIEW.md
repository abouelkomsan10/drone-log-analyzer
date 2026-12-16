# Project overview

**DroneLog Analyzer** is a post-flight analysis tool for civilian UAV telemetry, built as a master's admission portfolio project. It demonstrates software engineering, UAV telemetry processing, signal processing, explainable anomaly detection, data visualisation and technical reporting.

## Scope

| In scope | Out of scope |
|---|---|
| Retrospective analysis of recorded logs (PX4 ULog, CSV) | Real-time monitoring, flight control, navigation |
| Measurements with documented definitions | Certified airworthiness or maintenance decisions |
| Explainable anomaly *leads* for engineering investigation | Confirmed fault diagnosis, battery health estimation |
| Education, research, maintenance support | DJI/ArduPilot formats, composite "safety scores" |

## Users and typical questions

* **Student / researcher:** What do the telemetry signals look like? How is energy computed? What does a vibration spectrum show?
* **Maintainer / test pilot:** Was this flight different from the last one? Where did voltage drop abruptly? Is data missing?
* **Reviewer:** Can I trust the numbers? (Provenance, field mapping, verification, limitations in every report.)

## What was built

* 7-page Streamlit application, English and Russian, light and dark themes.
* `core/` analysis package (≈ 2 900 lines) with no UI dependency.
* Synthetic data generator with ground-truth labels, and an evaluation script.
* Real-world evaluation on three public PX4 logs with independent verification.
* 128 automated tests, including rendering tests for all pages in both languages, plus an automated real-browser QA suite (232 checks).
* Windows launcher, CI workflow, Streamlit Community Cloud preparation.

## Technology

Python 3.12 · Streamlit 1.68 · PyULog 1.4 · pandas 3.1 · NumPy 2.5 · SciPy 1.18 · scikit-learn 1.10 · Plotly 7.2 · pytest 9.2. No external APIs, database or paid services.

## Where to look next

[Architecture](ARCHITECTURE.md) → [Methodology](ANALYTICAL_METHODOLOGY.md) → [Case study](ACADEMIC_CASE_STUDY.md) → [Real-world evaluation](REAL_WORLD_EVALUATION.md) → [Tests](TEST_REPORT.md).
