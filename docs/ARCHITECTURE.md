# Architecture

## Design principles

1. **Analysis code is separate from the UI.** `core/` never imports Streamlit, so every calculation can be tested and reused by scripts and by the HTML report.
2. **One analysis object.** `core.analysis.analyze()` returns a `FlightAnalysis` that the pages, the comparison and the report all read, so the report shows the same numbers as the app.
3. **Original samples are preserved.** The canonical `FlightLog` keeps the recorded samples (converted units only). Anything interpolated is computed later, inside a specific analysis, and labelled as such.
4. **Translations are data.** All UI and explanation texts live in `locales/*.json`. Detectors return numeric parameters; `core/explain.py` fills them into translated templates.

## Component diagram

```mermaid
flowchart LR
    subgraph UI["Streamlit UI (app.py, views/, components/)"]
        P1[Flight Overview]; P2[Log Upload]; P3[Flight Telemetry]; P4[Battery]
        P5[Anomaly Detection]; P6[Comparison]; P7[Report]
        S[(session_state<br/>flights, analyses,<br/>detection config)]
    end
    subgraph CORE["core/ (no Streamlit)"]
        V[validation] --> U[ulog_parser]
        V --> C[csv_loader]
        U --> T[telemetry<br/>FlightLog + pipeline]
        C --> T
        T --> M[flight_metrics]
        T --> B[battery]
        T --> SA[signal_analysis]
        T --> A[anomalies]
        M & B & SA & A --> AN[analysis<br/>FlightAnalysis]
        AN --> CMP[comparison]
        AN --> R[reporting]
        CH[charts] --> R
        E[explain + i18n] --> R
    end
    L[(locales/*.json)] --> E
    D[(data/sample<br/>SYNTHETIC)] --> C
    P2 --> V
    UI --> AN
    UI --> CH
    UI --> E
```

## Data-processing flow

```mermaid
flowchart TD
    F[Uploaded file bytes] --> VAL{detect_format<br/>magic bytes / text check / 50 MB}
    VAL -- invalid --> ERR[User-facing error,<br/>nothing stored]
    VAL -- ULog --> PU[PyULog, selected topics only<br/>no lat/lon, no sys_uuid]
    VAL -- CSV --> MAP[Column mapping + units<br/>confirmed by the user]
    PU --> CAN[Canonical streams<br/>t in s since log start, SI units]
    MAP --> CAN
    CAN --> NORM[normalize_stream:<br/>drop invalid t, sort, drop exact duplicates,<br/>notes recorded]
    NORM --> FL[FlightLog]
    FL --> Q[quality_report<br/>rate, jitter, gaps, coverage]
    FL --> AIR[airborne intervals<br/>land detector / altitude fallback]
    FL --> MET[metrics, battery energy]
    FL --> SIG[RMS, rolling stats,<br/>vibration level, Welch PSD]
    FL --> RULES[rule-based detectors]
    FL --> WIN[1 s window features] --> IF[Isolation Forest<br/>+ robust z explanation]
    RULES & IF & MSG[recorded messages] --> FIND[Findings with evidence,<br/>suggestion, limitation]
    Q & AIR & MET & SIG & FIND --> FA[FlightAnalysis]
    FA --> PAGES[7 pages] & REP[HTML report / CSV]
```

## Module responsibilities

| Module | Responsibility |
|---|---|
| `core/validation.py` | Format detection by content, size limit, `LogValidationError` with user-facing messages |
| `core/ulog_parser.py` | PX4 topic extraction, instance selection, unit conversion, take-off altitude reference, logged messages, safe metadata allow-list |
| `core/csv_loader.py` | Delimiter detection, alias-based mapping suggestions, unit conversion, multi-rate rows, synthetic marker |
| `core/telemetry.py` | `FlightLog` model, signal registry, normalisation pipeline, sampling statistics, gap finder, quality report |
| `core/flight_metrics.py` | Airborne intervals, summary metrics (`None` = N/A), per-signal statistics, state transitions |
| `core/battery.py` | Power, trapezoidal energy/charge with gap exclusion, voltage-step and remaining-increase checks |
| `core/signal_analysis.py` | Per-axis RMS/std/peak, rolling statistics, vibration level, Welch PSD with regularity checks |
| `core/anomalies.py` | Rule detectors, Isolation Forest, orchestration, synthetic evaluation (P/R/F1) |
| `core/analysis.py` / `comparison.py` | Shared analysis bundle; side-by-side comparison |
| `core/reporting.py` / `charts.py` / `explain.py` | HTML report, CSV exports with formula-injection protection, Plotly figures, translated explanations |
| `core/synthetic.py` / `demo.py` | Deterministic synthetic flights with labels; demo loading |
| `components/state.py` | Session-scoped flight library and analysis cache; shared cache only for public demo data |

## State and caching

* `st.session_state.flights` holds at most 4 flights per session; the oldest inactive one is dropped first.
* Each uploaded flight keeps one analysis per session, keyed by the detection configuration.
* `st.cache_resource` is used **only** for the two public synthetic demo flights, so uploaded data never enters a cross-session cache.

## Security and privacy

* Upload size limit: 50 MB (`server.maxUploadSize` and `validation.MAX_UPLOAD_BYTES`).
* All report text is HTML-escaped. CSV text cells starting with `= + - @ \t \r \n | %` are prefixed with `'`.
* Text that comes from an uploaded file (file names, CSV column names in error messages, log messages) is Markdown-escaped (`components.ui.md_escape`) before reaching `st.markdown`/`st.error`. Labels in Plotly charts (legend, hover) are HTML-escaped.
* Corrupted timestamps (> 24 h from a stream's median) are dropped during normalisation instead of crashing later analyses.
* The server binds to 127.0.0.1 locally. XSRF protection stays on.
* The launcher identifies its own server through `static/dronelog_id.txt`, so it never kills or reuses other applications.
