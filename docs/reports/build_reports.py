"""Build the English and Russian portfolio reports (PDF) from verified project facts.

HTML is rendered and printed to A4 PDF by headless Chrome (scripts/cdp_browser.py).
Every number below comes from the project's generated result files (docs/*.md, docs/qa/).

Usage:  python docs/reports/build_reports.py
"""

from __future__ import annotations

import asyncio
import base64
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from cdp_browser import Browser  # noqa: E402

REPO = "https://github.com/abouelkomsan10/drone-log-analyzer"
APP = "https://dronelog-analytics.streamlit.app/"

CSS = """
@page { size: A4; margin: 16mm 15mm 16mm 15mm; }
* { box-sizing: border-box; }
body { font-family: 'Segoe UI', 'Calibri', Arial, sans-serif; font-size: 9.6pt; line-height: 1.38; color: #0f172a; margin: 0; }
h1 { font-size: 21pt; margin: 0 0 2mm; color: #0b1220; }
h2 { font-size: 12.6pt; margin: 5.5mm 0 2mm; padding-bottom: 1mm; border-bottom: 1.6px solid #0e7490; color: #0b3b4a; break-after: avoid; }
h3 { font-size: 10.4pt; margin: 3mm 0 1mm; color: #0b3b4a; break-after: avoid; }
p { margin: 0 0 2mm; }
ul { margin: 0 0 2mm 4.5mm; padding: 0; } li { margin: 0 0 0.8mm; }
.sub { font-size: 11pt; color: #334155; margin-bottom: 3mm; }
.meta { font-size: 8.6pt; color: #475569; }
.banner { background: #0b1220; color: #e2e8f0; padding: 6mm 7mm; border-radius: 3mm; margin-bottom: 4mm; }
.banner h1 { color: #ffffff; } .banner .sub { color: #94d6e6; } .banner .meta { color: #cbd5e1; }
.note { background: #fff7ed; border-left: 3px solid #f59e0b; padding: 2mm 3mm; margin: 2mm 0; font-size: 9pt; }
.ok { background: #ecfdf5; border-left: 3px solid #059669; padding: 2mm 3mm; margin: 2mm 0; font-size: 9pt; }
table { border-collapse: collapse; width: 100%; margin: 1mm 0 2.5mm; font-size: 8.6pt; break-inside: avoid; }
th, td { border: 1px solid #cbd5e1; padding: 1.1mm 1.6mm; text-align: left; vertical-align: top; }
th { background: #e2e8f0; }
td.n { text-align: right; font-variant-numeric: tabular-nums; }
.grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 4mm; }
figure { margin: 1.5mm 0 3mm; break-inside: avoid; text-align: center; }
figure img { max-width: 100%; max-height: 112mm; border: 1px solid #cbd5e1; border-radius: 1.5mm; }
figcaption { font-size: 8.4pt; color: #475569; margin-top: 1mm; }
.flow { display: flex; flex-wrap: wrap; gap: 1.5mm; align-items: center; font-size: 8.4pt; margin: 2mm 0 3mm; }
.flow span.b { background: #e0f2fe; border: 1px solid #7dd3fc; border-radius: 1.5mm; padding: 1mm 2mm; }
.flow span.a { color: #0e7490; font-weight: 700; }
.qa p { margin: 0 0 1.6mm; } .qa b { color: #0b3b4a; }
.pb { break-before: page; }
code { font-family: Consolas, monospace; font-size: 8.4pt; background: #f1f5f9; padding: 0 1mm; border-radius: 1mm; }
"""


def table(head: list[str], rows: list[list[str]], num_cols: tuple[int, ...] = ()) -> str:
    h = "".join(f"<th>{x}</th>" for x in head)
    body = "".join("<tr>" + "".join(f"<td class='n'>{c}</td>" if i in num_cols else f"<td>{c}</td>"
                                    for i, c in enumerate(r)) + "</tr>" for r in rows)
    return f"<table><tr>{h}</tr>{body}</table>"


def fig(name: str, caption: str) -> str:
    data = base64.b64encode((HERE / "img" / name).read_bytes()).decode()
    return f"<figure><img src='data:image/png;base64,{data}'><figcaption>{caption}</figcaption></figure>"


def flow(steps: list[str]) -> str:
    out = []
    for i, s in enumerate(steps):
        out.append(f"<span class='b'>{s}</span>")
        if i < len(steps) - 1:
            out.append("<span class='a'>→</span>")
    return f"<div class='flow'>{''.join(out)}</div>"


# ----------------------------------------------------------------------------- shared verified data
SYN = [["A", "Rules", "0.684", "1.000", "0.813", "3 / 3"],
       ["A", "Isolation Forest", "0.857", "0.462", "0.600", "1 / 3"],
       ["A", "Combined", "0.650", "1.000", "0.788", "3 / 3"],
       ["B", "Rules", "0.697", "1.000", "0.821", "6 / 6"],
       ["B", "Isolation Forest", "0.889", "0.348", "0.500", "2 / 6"],
       ["B", "Combined", "0.676", "1.000", "0.807", "6 / 6"]]


def real_rows(lang: str) -> list[list[str]]:
    na = "N/A"
    l = {"en": ["Log duration", "Airborne time (land detector)", "Max relative altitude", "Max horizontal speed",
                "Energy ∫V·I dt", "Battery % (start → end)", "Logged warnings/errors", "Rule findings",
                "Isolation Forest windows"],
         "ru": ["Длительность журнала", "Время в воздухе (детектор посадки)", "Макс. относительная высота",
                "Макс. горизонтальная скорость", "Энергия ∫V·I dt", "Заряд, % (начало → конец)",
                "Записанные предупреждения/ошибки", "Находки правил", "Окна Isolation Forest"]}[lang]
    vals = [["204.41 s", "216.24 s", "238.83 s"], ["199.14 s", "0.00 s", "233.25 s"], ["6.20 m", na, "29.98 m"],
            ["1.88 m/s", na, "6.25 m/s"], [na, "0.0003 Wh", "41.59 Wh"], [na, "70 → 70", "43.97 → 26.05"],
            ["0", "24", "1"], ["0", "0", "2"], ["4", "2", "5"]]
    if lang == "ru":
        vals = [[v.replace(" s", " с").replace(" m/s", " м/с").replace(" m", " м").replace("Wh", "Вт·ч")
                 .replace("N/A", "н/д").replace(".", ",") for v in r] for r in vals]
    return [[l[i]] + vals[i] for i in range(len(l))]


# ----------------------------------------------------------------------------- English
EN = {
    "lang": "en",
    "title": "DroneLog Analyzer",
    "subtitle": "Post-flight telemetry analysis and anomaly investigation for civilian drones. Technical and academic portfolio report",
    "meta": f"Version 1.0.0 · Report date 16 December 2026 · Source code: {REPO} · Author of the project: Ahmed AboAlkomsan (developed with an AI coding assistant, see §12)",
    "body": lambda: f"""
<h2>1. Project name and objective</h2>
<p><b>DroneLog Analyzer</b> is a web application for <b>retrospective (post-flight) analysis</b> of civilian drone flight logs. Its objective is to turn a raw autopilot log into verifiable measurements (flight time, altitude, speed, battery energy, vibration) and into a short, explained list of time intervals that are worth investigating. It is an educational and engineering tool, <b>not</b> a certified aviation safety or maintenance system.</p>

<h2>2. Problem addressed and proposed solution</h2>
<p><b>Problem.</b> A small PX4 multirotor records hundreds of signals at rates from about 1 Hz to over 200 Hz. After a flight, students, test pilots and maintainers want to know how long the aircraft was really airborne, how much energy it used, whether battery and sensor readings were consistent, whether data is missing, and where to look first. Reading raw topics by hand is slow and error-prone, and "automatic fault detection" without ground truth easily overstates what the data can show.</p>
<p><b>Solution.</b> A pipeline that (1) parses PX4 ULog and CSV files into one documented format <i>without inventing missing data</i>, (2) computes measurements with explicit formulas, (3) flags unusual intervals with six documented rules plus an explainable machine-learning model, and (4) keeps what the autopilot itself recorded separate from what the tool infers. Every finding carries its evidence, threshold, a suggested engineering check and its limitations.</p>

<h2>3. Main features and functionality</h2>
{table(["Page", "What it does"], [
    ["Flight Overview", "Log vs. airborne duration (from the land detector), altitude/speed statistics, battery start/end, energy, warnings, anomaly count, data coverage, interactive timeline"],
    ["Log Upload", "PX4 <code>.ulg</code> and CSV/CSV.GZ (≤ 50 MB) with a column-mapping and unit-conversion screen; content-based validation; two synthetic demo flights"],
    ["Flight Telemetry", "Time series with time-range selection; min/max/median/std, sampling rate, gaps; rolling statistics; vibration level; Welch frequency spectrum with sampling checks; CSV export"],
    ["Battery Analysis", "Voltage, current, remaining %, power P = V·I, energy by trapezoidal integration on irregular timestamps (data gaps excluded), consistency checks"],
    ["Anomaly Detection", "6 rules + Isolation Forest with configurable settings and explanations; precision/recall/F1 against synthetic ground truth"],
    ["Flight Comparison", "Two flights side by side: metrics, overlays aligned at take-off, vibration and findings charts"],
    ["Diagnostic Report", "Self-contained HTML report and CSV exports (protected against spreadsheet formula injection)"]])}
<p>Additional: English and Russian interface (404 translation keys each), light and dark themes, phone/tablet layouts, a one-click Windows launcher, privacy safeguards (no GPS coordinates or device IDs imported; uploads processed in memory per session).</p>

<h2>4. Technologies and programming languages</h2>
<p><b>Language:</b> Python 3.12 (application, analysis, tests, tooling). Small amounts of HTML/CSS (report template, styling), TOML/JSON (configuration, translations) and a Windows batch script (launcher).<br>
<b>Libraries:</b> Streamlit 1.68 (web UI), PyULog 1.4 (PX4 log parsing), pandas 3.1 and NumPy 2.5 (data processing), SciPy 1.18 (Welch spectrum), scikit-learn 1.10 (Isolation Forest), Plotly 7.2 (interactive charts), pytest 9.2 (tests). <b>Tooling:</b> Git, GitHub Actions CI (Ubuntu), headless Google Chrome via the DevTools Protocol for browser testing. No paid APIs, no database.</p>

<h2>5. System architecture and data-processing workflow</h2>
<p>The code is split into an <b>analysis core</b> (<code>core/</code>, ≈ 2 900 lines, no user-interface code) and a <b>user interface</b> (<code>app.py</code>, <code>views/</code>, <code>components/</code>). One function, <code>analyze()</code>, produces a single result object that every page and the HTML report read, so the report always shows the same numbers as the screen.</p>
{flow(["Upload (ULog/CSV)", "Validation (content, size)", "Parsing + unit conversion", "Normalisation (sort, duplicates, corrupt timestamps)", "Canonical flight data", "Quality · flight state · metrics · battery · signals", "Rules + Isolation Forest", "Pages · HTML report · CSV"])}
<p><b>Design rules:</b> original samples are preserved (no interpolation in stored data; resampling only inside the spectrum, and labelled); missing signals are shown as N/A; uploaded data stays in the user's session memory, and only the public synthetic demo data is shared between sessions.</p>

<h2>6. Algorithms and mathematical methods (simple explanations)</h2>
<ul>
<li><b>Airborne time.</b> The autopilot's land detector publishes <i>landed = 1/0</i>. Each value is assumed valid until the next one; airborne time is the total time with landed = 0.</li>
<li><b>Power and energy.</b> Power P = V × I. Energy is the area under the power curve, computed with the <b>trapezoidal rule</b>: E = Σ ½(P<sub>i</sub> + P<sub>i+1</sub>)(t<sub>i+1</sub> − t<sub>i</sub>). Using the real time stamps makes it correct even when samples are irregular; intervals inside data gaps are skipped and reported.</li>
<li><b>Robust statistics.</b> The median and the MAD (median absolute deviation) describe "typical" values without being distorted by outliers; 1.4826 × MAD estimates a standard deviation.</li>
<li><b>Vibration.</b> Total acceleration |a| minus its 1-second moving average (removes slow motion), then a moving RMS. A window is flagged when it exceeds 3 × the flight's own airborne median.</li>
<li><b>Frequency spectrum (Welch).</b> The signal is cut into overlapping pieces; each is transformed to frequencies and the results are averaged. The tool first checks that sampling is regular and long enough, and always shows the resolution and the Nyquist limit (half the sampling rate).</li>
<li><b>Consistency checks.</b> Altitude change per second should equal the recorded vertical speed; battery % should not rise during discharge.</li>
<li><b>Isolation Forest.</b> Random trees split the data at random points; unusual 1-second windows are separated after few splits. Each flagged window is explained by the features with the largest robust z-score: (value − median) / (1.4826 · MAD).</li>
<li><b>Evaluation.</b> Precision = correct flags / all flags; recall = found anomalies / all anomalies; F1 = their harmonic mean.</li>
</ul>

<h2>7. Datasets and actual analytical results</h2>
<h3>7.1 Synthetic flights (with ground truth)</h3>
<p>Two reproducible synthetic flights (fixed random seeds; 6 and 8 minutes) contain 9 labelled artificial anomalies: voltage sags, vibration bursts, missing telemetry, an invalid sensor value, an altitude glitch and a battery-estimate jump.</p>
{table(["Flight", "Method", "Window precision", "Window recall", "Window F1", "Events found"], SYN, (2, 3, 4))}
<p>Rules found all 9 events; Isolation Forest found 3 at higher precision. <b>Caveat:</b> the same author designed the anomalies and the rules, so these scores show that the detectors work as intended; they are not a real-world accuracy estimate.</p>
<h3>7.2 Real PX4 flight logs (exploratory)</h3>
<p>Three public logs from PX4 Flight Review (licence CC BY 4.0, not redistributed): R1 <code>60f0a65f</code> (PX4 v1.18), R2 <code>814f3d40</code> (v1.15.0), R3 <code>26f5070c</code> (v1.15.4). No coordinates were imported.</p>
{table(["Metric", "R1", "R2", "R3"], real_rows("en"), (1, 2, 3))}
<p><b>Observations:</b> R2 is labelled "test flight" by its uploader but never took off (arming refusals were logged). In R3 the autopilot's battery estimate rose from 44 % to 52 % after take-off, flagged as an inconsistency of an <i>estimate</i>, not a battery fault. Without fault labels, real-world detection accuracy is unknown.</p>

<h2>8. Verified automated test results</h2>
{table(["Check", "Result"], [
    ["pytest (Windows 11, Python 3.12.10, 16 Dec 2026)", "<b>128 passed</b>, 0 failed"],
    ["GitHub Actions CI (Ubuntu, Python 3.12, 16 Dec 2026)", "<b>124 passed</b>, 4 skipped (tests that need the real logs, which are not in the repository)"],
    ["Real-browser suite, headless Chrome (pages, controls, EN/RU, themes, 4 screen sizes, uploads, downloads, session isolation)", "<b>232 / 232 checks passed</b> (local app, localhost:8502)"],
    ["Same suite against the public URL (16 Dec 2026)", "<b>232 / 232 checks passed</b>, including three independent browser sessions with different uploaded logs"],
    ["Independent re-implementation, real logs", "30 / 30 comparisons agree; airborne time = autopilot take-off/landing messages ± 5 ms"],
    ["Independent re-implementation, synthetic flights", "22 / 22 values agree (incl. FFT peak 37.00 Hz vs. Welch 37.01 Hz)"]])}
<p>Final quality assurance found and fixed 8 defects (e.g. a crash on a corrupted log, a content-injection risk in displayed file text, the phone layout); each now has a regression check. The first online run exposed a timing error in the test harness itself (a click sent before the uploaded file had reached the server); it was fixed, and seven session-isolation tests were added.</p>

<h2>9. Repository and public application</h2>
<p><b>GitHub:</b> <a href="{REPO}">{REPO}</a> (public, release v1.0.0).<br>
<b>Public application:</b> <a href="{APP}">{APP}</a> (Streamlit Community Cloud).<br>
On 16 Dec 2026 the URL was opened from a fresh, signed-out browser profile: it loads without sign-in, and the app's identity file matches this project. The full real-browser test suite was then run against the public URL: 232 of 232 checks passed (see §8).</p>

<h2>10. Screenshots (captured from the running application)</h2>
{fig("fig1_overview_real.png", "Figure 1. Flight Overview of real PX4 flight R3: 3.89 min airborne, 41.59 Wh, timeline with airborne band.")}
<div class="grid2">
{fig("fig2_vibration_spectrum.png", "Figure 2. Vibration level vs. baseline and Welch spectrum (synthetic flight A; peaks at 21.5 and 37 Hz).")}
{fig("fig3_anomalies_synthetic.png", "Figure 3. Anomaly Detection: findings by category vs. synthetic ground truth.")}
</div>
<div class="grid2">
{fig("fig4_battery_real.png", "Figure 4. Battery Analysis of real flight R3 (voltage, current, remaining).")}
{fig("fig5_russian_ui.png", "Figure 5. Russian interface (Anomaly Detection page).")}
</div>

<h2>11. Known limitations</h2>
<ul>
<li>Only PX4 ULog (tested on v1.15–v1.18) and CSV are supported; DJI and ArduPilot logs are not.</li>
<li>Thresholds are documented rules of thumb, not manufacturer or regulatory limits; findings are leads for investigation, never fault diagnoses.</li>
<li>No real-world fault ground truth: detection accuracy on real flights is unknown; synthetic scores are partly circular.</li>
<li>Vibration baselines are relative to the same flight; spectra cannot show content above the logged Nyquist frequency (≈ 100 Hz for 200 Hz logging).</li>
<li>Energy is a lower bound when data gaps exist; battery % is the autopilot's estimate; battery health is not assessed.</li>
<li>The first page load after a server start can take 15–25 s on this computer (libraries loaded from a OneDrive-synchronised folder); a loading notice is shown.</li>
<li>No formal accessibility audit.</li>
</ul>

<h2>12. Transparent explanation of AI-assisted development</h2>
<p>This project was developed with substantial help from an AI coding assistant (<b>Claude, by Anthropic</b>, used through Claude Code). The project owner wrote the specification (objectives, required features, scientific and privacy constraints, technology choices), set the rules (e.g. no invented results, no publication without approval), made decisions at each milestone and approved publication. <b>The AI assistant wrote most of the source code, tests, documentation and this report</b> under that direction, and also ran the tests, browser checks and verifications.</p>
<p>Reliability was not taken on trust: results were checked by 128 automated tests, 232 real-browser checks, and independent re-implementations on real and synthetic data; defects found along the way are documented in the test report. The owner's responsibility is to understand and be able to explain every part of the system; the questions in §13 are intended for that preparation. Applicants should follow each university's rules on disclosing AI assistance.</p>

<h2 class="pb">13. Twenty admission-interview questions with beginner-friendly answers</h2>
<div class="qa">
<p><b>1. What does your project do, in one sentence?</b> It reads a drone's flight log after the flight and shows how the flight went, with measurements and a short list of moments worth checking.</p>
<p><b>2. Why is this useful?</b> Raw logs contain hundreds of signals; a clear summary saves time and helps engineers notice problems such as unusual vibration, data gaps or inconsistent battery readings.</p>
<p><b>3. What is a PX4 ULog file?</b> The binary log format of the open-source PX4 autopilot. It stores many "topics" (position, battery, sensors) with time stamps in microseconds.</p>
<p><b>4. Why not just use the log length as flight time?</b> Logs include time on the ground. One real log was 216 s long but the drone never took off, so I use the autopilot's land detector instead.</p>
<p><b>5. How do you calculate energy?</b> Power is voltage × current; energy is the area under the power curve over time, added up with the trapezoidal rule using the real time stamps.</p>
<p><b>6. What if some data is missing?</b> The tool never fills it in. Missing signals show "N/A", and data gaps are excluded from energy and reported.</p>
<p><b>7. What is an anomaly here?</b> A time interval that behaves unusually, for example a sudden voltage drop. It is a lead for investigation, not proof of a failure.</p>
<p><b>8. How do the rule-based checks work?</b> Each rule compares a signal with a documented threshold, e.g. "vibration more than 3 times this flight's typical level".</p>
<p><b>9. What is Isolation Forest?</b> A machine-learning method that builds random decision trees; unusual data points are isolated after fewer splits, so they get a higher anomaly score.</p>
<p><b>10. Why use unsupervised learning?</b> Real flight logs come without labels saying where faults are, so the model must find unusual behaviour without examples.</p>
<p><b>11. How do you explain what the model found?</b> For each flagged window I list the features that differ most from the flight's median, measured in robust z-scores.</p>
<p><b>12. What are precision and recall?</b> Precision: how many of my flags were correct. Recall: how many of the real anomalies I found.</p>
<p><b>13. What were your results?</b> On synthetic data the rules found 9/9 labelled events and Isolation Forest 3/9 with higher precision; I explain why these numbers are optimistic.</p>
<p><b>14. How did you check the calculations?</b> A second, independent program recomputed the key values from the raw files: all 30 real-log and 22 synthetic comparisons agreed.</p>
<p><b>15. What is a frequency spectrum used for?</b> It shows which vibration frequencies are strongest, which can point to propellers or motors. It cannot prove that a part has failed.</p>
<p><b>16. What is the Nyquist limit?</b> A signal sampled at f Hz can only show frequencies up to f/2; faster vibrations are invisible or appear at wrong frequencies.</p>
<p><b>17. How did you test the software?</b> 128 automated tests, 232 automated checks in a real browser (locally and on the public deployment), tests with corrupted files, and continuous integration on Linux.</p>
<p><b>18. How do you protect privacy?</b> GPS coordinates and device IDs are never imported, uploads stay in memory for one session only, and text from files is escaped before display.</p>
<p><b>19. What was the hardest problem?</b> Making results trustworthy: handling irregular sampling and gaps correctly and proving the numbers with independent checks, not just producing charts.</p>
<p><b>20. What would you improve next?</b> Collect real flights with documented faults to measure real accuracy, and support more autopilot formats and higher-rate sensor data.</p>
</div>
"""}

# ----------------------------------------------------------------------------- Russian
RU = {
    "lang": "ru",
    "title": "DroneLog Analyzer",
    "subtitle": "Система анализа полётных данных и диагностики БПЛА. Технический и академический отчёт для портфолио",
    "meta": f"Версия 1.0.0 · Дата отчёта: 16 декабря 2026 · Исходный код: {REPO} · Автор проекта: Ahmed AboAlkomsan (разработка с ИИ-ассистентом, см. §12)",
    "body": lambda: f"""
<h2>1. Название и цель проекта</h2>
<p><b>DroneLog Analyzer</b> — веб-приложение для <b>ретроспективного (послеполётного) анализа</b> журналов гражданских дронов. Цель — превратить «сырой» журнал автопилота в проверяемые измерения (время полёта, высота, скорость, энергия батареи, вибрация) и в краткий объяснённый список интервалов, которые стоит изучить. Это учебный и инженерный инструмент, <b>а не</b> сертифицированная система авиационной безопасности или технического обслуживания.</p>

<h2>2. Решаемая проблема и предложенное решение</h2>
<p><b>Проблема.</b> Небольшой мультикоптер на PX4 записывает сотни сигналов с частотой от ~1 Гц до более чем 200 Гц. После полёта студентам, испытателям и техникам нужно знать, сколько аппарат действительно был в воздухе, сколько энергии израсходовал, согласованы ли показания батареи и датчиков, есть ли пропуски данных и где искать в первую очередь. Ручной просмотр медленный и чреват ошибками, а «автоматическое обнаружение неисправностей» без эталонных данных легко переоценивает возможности данных.</p>
<p><b>Решение.</b> Конвейер, который (1) переводит файлы PX4 ULog и CSV в единый документированный формат <i>без выдумывания отсутствующих данных</i>, (2) вычисляет измерения по явным формулам, (3) отмечает необычные интервалы шестью документированными правилами и объяснимой моделью машинного обучения и (4) отделяет то, что записал сам автопилот, от выводов инструмента. Каждая находка содержит обоснование, порог, рекомендуемую проверку и ограничения.</p>

<h2>3. Основные возможности</h2>
{table(["Страница", "Назначение"], [
    ["Обзор полёта", "Длительность журнала и время в воздухе (по детектору посадки), высота и скорость, заряд в начале/конце, энергия, предупреждения, число аномалий, покрытие данных, интерактивная шкала времени"],
    ["Загрузка журнала", "PX4 <code>.ulg</code> и CSV/CSV.GZ (≤ 50 МБ) с сопоставлением столбцов и единиц; проверка по содержимому файла; два синтетических демо-полёта"],
    ["Телеметрия полёта", "Временные ряды с выбором диапазона; мин/макс/медиана/СКО, частота дискретизации, пропуски; скользящая статистика; уровень вибрации; спектр Уэлча с проверкой дискретизации; экспорт CSV"],
    ["Анализ батареи", "Напряжение, ток, остаток заряда, мощность P = V·I, энергия методом трапеций по нерегулярным отметкам времени (пропуски исключаются), проверки согласованности"],
    ["Обнаружение аномалий", "6 правил + Isolation Forest с настройками и объяснениями; точность/полнота/F1 по синтетической разметке"],
    ["Сравнение полётов", "Два полёта рядом: метрики, наложение графиков от взлёта, вибрация и находки"],
    ["Диагностический отчёт", "Автономный HTML-отчёт и CSV-выгрузки (с защитой от внедрения формул в таблицы)"]])}
<p>Дополнительно: интерфейс на английском и русском (по 404 ключа перевода), светлая и тёмная темы, адаптация для телефонов и планшетов, запуск одним файлом в Windows, защита конфиденциальности (координаты GPS и идентификаторы устройств не импортируются; загрузки обрабатываются в памяти одного сеанса).</p>

<h2>4. Технологии и языки программирования</h2>
<p><b>Язык:</b> Python 3.12 (приложение, анализ, тесты, инструменты). Немного HTML/CSS (шаблон отчёта, стили), TOML/JSON (конфигурация, переводы) и пакетный файл Windows (запуск).<br>
<b>Библиотеки:</b> Streamlit 1.68 (веб-интерфейс), PyULog 1.4 (журналы PX4), pandas 3.1 и NumPy 2.5 (обработка данных), SciPy 1.18 (спектр Уэлча), scikit-learn 1.10 (Isolation Forest), Plotly 7.2 (интерактивные графики), pytest 9.2 (тесты). <b>Инструменты:</b> Git, CI на GitHub Actions (Ubuntu), Google Chrome в фоновом режиме через DevTools Protocol для тестирования в браузере. Без платных API и без базы данных.</p>

<h2>5. Архитектура и последовательность обработки данных</h2>
<p>Код разделён на <b>аналитическое ядро</b> (<code>core/</code>, ≈ 2 900 строк, без кода интерфейса) и <b>интерфейс</b> (<code>app.py</code>, <code>views/</code>, <code>components/</code>). Одна функция <code>analyze()</code> создаёт единый объект результатов, который читают все страницы и HTML-отчёт, поэтому отчёт всегда содержит те же числа, что и экран.</p>
{flow(["Загрузка (ULog/CSV)", "Проверка (содержимое, размер)", "Разбор + перевод единиц", "Нормализация (сортировка, дубликаты, повреждённые метки времени)", "Канонические данные полёта", "Качество · состояние полёта · метрики · батарея · сигналы", "Правила + Isolation Forest", "Страницы · HTML-отчёт · CSV"])}
<p><b>Принципы:</b> исходные отсчёты сохраняются (без интерполяции в хранимых данных; передискретизация только внутри расчёта спектра и с пометкой); отсутствующие сигналы показываются как «н/д»; загруженные данные остаются в памяти сеанса пользователя, общими между сеансами являются только публичные синтетические демо-данные.</p>

<h2>6. Алгоритмы и математические методы (простыми словами)</h2>
<ul>
<li><b>Время в воздухе.</b> Детектор посадки автопилота публикует <i>landed = 1/0</i>. Каждое значение считается действующим до следующего; время в воздухе — суммарное время с landed = 0.</li>
<li><b>Мощность и энергия.</b> Мощность P = V × I. Энергия — площадь под кривой мощности, вычисленная <b>методом трапеций</b>: E = Σ ½(P<sub>i</sub> + P<sub>i+1</sub>)(t<sub>i+1</sub> − t<sub>i</sub>). Использование реальных отметок времени делает расчёт верным даже при нерегулярной записи; интервалы внутри пропусков исключаются и указываются.</li>
<li><b>Робастная статистика.</b> Медиана и MAD (медиана абсолютных отклонений) описывают «типичные» значения и не искажаются выбросами; 1,4826 × MAD оценивает стандартное отклонение.</li>
<li><b>Вибрация.</b> Модуль ускорения |a| минус его скользящее среднее за 1 с (убирает медленное движение), затем скользящее СКЗ. Окно отмечается, если превышает 3 × медиану этого же полёта в воздухе.</li>
<li><b>Частотный спектр (метод Уэлча).</b> Сигнал делится на перекрывающиеся отрезки, каждый переводится в частоты, результаты усредняются. Сначала проверяется, что дискретизация регулярна и данных достаточно; всегда показываются разрешение и предел Найквиста (половина частоты записи).</li>
<li><b>Проверки согласованности.</b> Изменение высоты за секунду должно совпадать с записанной вертикальной скоростью; процент заряда не должен расти при разряде.</li>
<li><b>Isolation Forest.</b> Случайные деревья делят данные в случайных точках; необычные секундные окна отделяются за меньшее число разбиений. Каждое отмеченное окно объясняется признаками с наибольшей робастной z-оценкой: (значение − медиана) / (1,4826 · MAD).</li>
<li><b>Оценка качества.</b> Точность = верные отметки / все отметки; полнота = найденные аномалии / все аномалии; F1 — их среднее гармоническое.</li>
</ul>

<h2>7. Данные и фактические результаты</h2>
<h3>7.1 Синтетические полёты (с эталонной разметкой)</h3>
<p>Два воспроизводимых синтетических полёта (фиксированные зёрна генератора; 6 и 8 минут) содержат 9 размеченных искусственных аномалий: просадки напряжения, всплески вибрации, пропуски телеметрии, недопустимое значение датчика, сбой высоты и скачок оценки заряда.</p>
{table(["Полёт", "Метод", "Точность (окна)", "Полнота (окна)", "F1 (окна)", "Найдено событий"],
       [[r[0], {"Rules": "Правила", "Isolation Forest": "Isolation Forest", "Combined": "Вместе"}[r[1]],
         r[2].replace(".", ","), r[3].replace(".", ","), r[4].replace(".", ","), r[5]] for r in SYN], (2, 3, 4))}
<p>Правила нашли все 9 событий, Isolation Forest — 3 при более высокой точности. <b>Оговорка:</b> аномалии и правила разработаны одним автором, поэтому оценки показывают, что детекторы работают как задумано, но не являются оценкой точности на реальных данных.</p>
<h3>7.2 Реальные журналы PX4 (исследовательский анализ)</h3>
<p>Три публичных журнала из PX4 Flight Review (лицензия CC BY 4.0, не распространяются повторно): R1 <code>60f0a65f</code> (PX4 v1.18), R2 <code>814f3d40</code> (v1.15.0), R3 <code>26f5070c</code> (v1.15.4). Координаты не импортировались.</p>
{table(["Метрика", "R1", "R2", "R3"], real_rows("ru"), (1, 2, 3))}
<p><b>Наблюдения:</b> R2 подписан загрузившим как «тестовый полёт», но аппарат не взлетел (записаны отказы взведения). В R3 оценка заряда автопилотом выросла с 44 % до 52 % после взлёта — это отмечено как несогласованность <i>оценки</i>, а не неисправность батареи. Без размеченных отказов точность обнаружения на реальных полётах неизвестна.</p>

<h2>8. Подтверждённые результаты автоматического тестирования</h2>
{table(["Проверка", "Результат"], [
    ["pytest (Windows 11, Python 3.12.10, 16.12.2026)", "<b>128 пройдено</b>, 0 ошибок"],
    ["CI на GitHub Actions (Ubuntu, Python 3.12, 16.12.2026)", "<b>124 пройдено</b>, 4 пропущено (тесты на реальных журналах, которых нет в репозитории)"],
    ["Проверка в реальном браузере, Chrome (страницы, элементы управления, EN/RU, темы, 4 размера экрана, загрузки, выгрузки, изоляция сеансов)", "<b>232 / 232 проверки пройдено</b> (локальное приложение, localhost:8502)"],
    ["Тот же набор для публичного адреса (16.12.2026)", "<b>232 / 232 проверки пройдено</b>, включая три независимых сеанса браузера с разными загруженными журналами"],
    ["Независимая реализация, реальные журналы", "30 / 30 сравнений совпали; время в воздухе = сообщения автопилота о взлёте/посадке ± 5 мс"],
    ["Независимая реализация, синтетические полёты", "22 / 22 значения совпали (включая пик БПФ 37,00 Гц и Уэлча 37,01 Гц)"]])}
<p>Итоговая проверка качества выявила и устранила 8 дефектов (например, сбой на повреждённом журнале, риск внедрения содержимого в отображаемый текст файла, макет для телефона); для каждого есть регрессионная проверка. Первый прогон на публичном адресе выявил ошибку синхронизации в самом наборе проверок (нажатие отправлялось до того, как загруженный файл дошёл до сервера); она исправлена, добавлено семь тестов изоляции сеансов.</p>

<h2>9. Репозиторий и публичное приложение</h2>
<p><b>GitHub:</b> <a href="{REPO}">{REPO}</a> (публичный, выпуск v1.0.0).<br>
<b>Публичное приложение:</b> <a href="{APP}">{APP}</a> (Streamlit Community Cloud).<br>
16.12.2026 адрес открыт в новом профиле браузера без входа в аккаунт: приложение загружается без авторизации, его идентификационный файл совпадает с этим проектом. Затем полный набор браузерных проверок выполнен для публичного адреса: пройдено 232 из 232 (см. §8).</p>

<h2>10. Снимки экрана (получены из работающего приложения)</h2>
{fig("fig1_overview_real.png", "Рис. 1. Обзор реального полёта PX4 R3: 3,89 мин в воздухе, 41,59 Вт·ч, шкала времени с полосой полёта.")}
<div class="grid2">
{fig("fig2_vibration_spectrum.png", "Рис. 2. Уровень вибрации относительно базы и спектр Уэлча (синтетический полёт A; пики 21,5 и 37 Гц).")}
{fig("fig3_anomalies_synthetic.png", "Рис. 3. Обнаружение аномалий: находки по категориям и синтетическая разметка.")}
</div>
<div class="grid2">
{fig("fig4_battery_real.png", "Рис. 4. Анализ батареи реального полёта R3 (напряжение, ток, остаток заряда).")}
{fig("fig5_russian_ui.png", "Рис. 5. Русский интерфейс (страница «Обнаружение аномалий»).")}
</div>

<h2>11. Известные ограничения</h2>
<ul>
<li>Поддерживаются только PX4 ULog (проверено на v1.15–v1.18) и CSV; журналы DJI и ArduPilot не поддерживаются.</li>
<li>Пороги — документированные эмпирические правила, а не ограничения производителя или регулятора; находки — поводы для проверки, а не диагноз неисправности.</li>
<li>Нет эталонной разметки отказов в реальных данных: точность на реальных полётах неизвестна; синтетические оценки отчасти «замкнуты на себя».</li>
<li>База вибрации относится к тому же полёту; спектр не показывает частоты выше предела Найквиста записи (≈ 100 Гц при записи 200 Гц).</li>
<li>При пропусках энергия является нижней оценкой; процент заряда — оценка автопилота; состояние батареи не оценивается.</li>
<li>Первое открытие после запуска сервера на этом компьютере может занимать 15–25 с (библиотеки загружаются из папки, синхронизируемой OneDrive); показывается сообщение о загрузке.</li>
<li>Формальный аудит доступности не проводился.</li>
</ul>

<h2>12. Прозрачное описание разработки с помощью ИИ</h2>
<p>Проект разработан со значительной помощью ИИ-ассистента для программирования (<b>Claude, Anthropic</b>, через Claude Code). Владелец проекта написал техническое задание (цели, требуемые функции, научные ограничения и требования к конфиденциальности, выбор технологий), установил правила (например, не выдумывать результаты, не публиковать без согласия), принимал решения на этапах работы и одобрил публикацию. <b>ИИ-ассистент написал большую часть исходного кода, тестов, документации и этого отчёта</b> по этим указаниям, а также запускал тесты, проверки в браузере и сверки.</p>
<p>Надёжность не принималась на веру: результаты проверены 128 автотестами, 232 проверками в реальном браузере и независимыми реализациями на реальных и синтетических данных; найденные дефекты описаны в отчёте о тестировании. Ответственность владельца — понимать и уметь объяснить каждую часть системы; вопросы в §13 предназначены для такой подготовки. Следует соблюдать правила каждого университета о раскрытии помощи ИИ.</p>

<h2 class="pb">13. Двадцать вопросов для собеседования при поступлении — с простыми ответами</h2>
<div class="qa">
<p><b>1. Что делает ваш проект в одном предложении?</b> Он читает журнал полёта дрона после полёта и показывает, как прошёл полёт: измерения и короткий список моментов, которые стоит проверить.</p>
<p><b>2. Чем это полезно?</b> В журналах сотни сигналов; понятная сводка экономит время и помогает заметить проблемы — необычную вибрацию, пропуски данных, противоречивые показания батареи.</p>
<p><b>3. Что такое файл PX4 ULog?</b> Двоичный формат журнала открытого автопилота PX4. Он хранит множество «топиков» (положение, батарея, датчики) с метками времени в микросекундах.</p>
<p><b>4. Почему не считать временем полёта длину журнала?</b> Журнал включает время на земле. Один реальный журнал длился 216 с, но дрон не взлетал, поэтому я использую детектор посадки автопилота.</p>
<p><b>5. Как вы считаете энергию?</b> Мощность = напряжение × ток; энергия — площадь под кривой мощности, которая суммируется методом трапеций по реальным отметкам времени.</p>
<p><b>6. Что, если части данных нет?</b> Инструмент никогда их не дорисовывает: отсутствующие сигналы помечаются «н/д», пропуски исключаются из расчёта энергии и указываются.</p>
<p><b>7. Что здесь означает «аномалия»?</b> Интервал времени с необычным поведением, например резкое падение напряжения. Это повод для проверки, а не доказательство отказа.</p>
<p><b>8. Как работают правила?</b> Каждое правило сравнивает сигнал с документированным порогом, например «вибрация более чем в 3 раза выше типичной для этого полёта».</p>
<p><b>9. Что такое Isolation Forest?</b> Метод машинного обучения, строящий случайные деревья решений; необычные точки отделяются за меньшее число разбиений и получают более высокую оценку аномальности.</p>
<p><b>10. Почему обучение без учителя?</b> В реальных журналах нет пометок, где были отказы, поэтому модель должна находить необычное поведение без примеров.</p>
<p><b>11. Как объяснить, что нашла модель?</b> Для каждого отмеченного окна я показываю признаки, которые сильнее всего отличаются от медианы полёта, в робастных z-оценках.</p>
<p><b>12. Что такое точность и полнота?</b> Точность — какая доля моих отметок верна. Полнота — какую долю настоящих аномалий я нашёл.</p>
<p><b>13. Каковы результаты?</b> На синтетических данных правила нашли 9 из 9 событий, Isolation Forest — 3 из 9 при более высокой точности; я объясняю, почему эти числа оптимистичны.</p>
<p><b>14. Как вы проверяли расчёты?</b> Вторая, независимая программа пересчитала ключевые значения из исходных файлов: все 30 сравнений на реальных и 22 на синтетических данных совпали.</p>
<p><b>15. Зачем нужен частотный спектр?</b> Он показывает, какие частоты вибрации сильнее всего, что может указать на винты или моторы. Доказать отказ детали он не может.</p>
<p><b>16. Что такое предел Найквиста?</b> Сигнал, записанный с частотой f Гц, показывает частоты только до f/2; более быстрые колебания не видны или проявляются на неверных частотах.</p>
<p><b>17. Как вы тестировали программу?</b> 128 автотестов, 232 автоматические проверки в реальном браузере (локально и на публичном размещении), тесты с повреждёнными файлами и непрерывная интеграция на Linux.</p>
<p><b>18. Как защищена конфиденциальность?</b> Координаты GPS и идентификаторы устройств не импортируются, загрузки хранятся в памяти только одного сеанса, а текст из файлов экранируется перед показом.</p>
<p><b>19. Что было самым сложным?</b> Сделать результаты достойными доверия: правильно обработать нерегулярную запись и пропуски и подтвердить числа независимыми проверками, а не просто построить графики.</p>
<p><b>20. Что бы вы улучшили дальше?</b> Собрал бы реальные полёты с документированными отказами, чтобы измерить реальную точность, и добавил бы поддержку других автопилотов и датчиков с большей частотой.</p>
</div>
"""}


def html(doc: dict) -> str:
    return (f"<!DOCTYPE html><html lang='{doc['lang']}'><head><meta charset='utf-8'><title>{doc['title']}</title>"
            f"<style>{CSS}</style></head><body><div class='banner'><h1>{doc['title']}</h1>"
            f"<div class='sub'>{doc['subtitle']}</div><div class='meta'>{doc['meta']}</div></div>"
            f"{doc['body']()}</body></html>")


async def render(doc: dict, out: Path) -> None:
    src = HERE / f"_report_{doc['lang']}.html"
    src.write_text(html(doc), encoding="utf-8")
    footer = ("<div style='font-size:7.5pt;color:#64748b;width:100%;text-align:center;font-family:Segoe UI,Arial'>"
              "DroneLog Analyzer · <span class='pageNumber'></span> / <span class='totalPages'></span></div>")
    async with Browser(port=9370 if doc["lang"] == "en" else 9371) as b:
        await b.call("Page.navigate", url=src.as_uri())
        await b.pump(3)
        pdf = await b.call("Page.printToPDF", printBackground=True, preferCSSPageSize=True,
                           displayHeaderFooter=True, headerTemplate="<span></span>", footerTemplate=footer,
                           marginTop=0.6, marginBottom=0.65, marginLeft=0.55, marginRight=0.55)
    out.write_bytes(base64.b64decode(pdf["data"]))
    src.unlink()
    print(f"wrote {out.relative_to(ROOT)} ({out.stat().st_size / 1024:.0f} KB)")


def main() -> None:
    asyncio.run(render(EN, HERE / "DroneLog_Analyzer_Portfolio_Report_EN.pdf"))
    asyncio.run(render(RU, HERE / "DroneLog_Analyzer_Portfolio_Report_RU.pdf"))


if __name__ == "__main__":
    main()
