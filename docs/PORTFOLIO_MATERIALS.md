# Portfolio materials

All statements below describe work that was actually completed and verified. Add the GitHub and Live Demo links only after the repository has been published and the deployment verified.

---

## English

### Portfolio description

**DroneLog Analyzer: post-flight telemetry analysis for civilian drones** (Python, Streamlit, PyULog, pandas, SciPy, scikit-learn, Plotly)

I designed and built a web application for retrospective analysis of PX4 ULog and CSV flight logs. It reconstructs flight state from the land detector, computes altitude, speed, battery and energy metrics (trapezoidal integration on irregular timestamps), analyses accelerometer and gyroscope signals (RMS, rolling statistics, Welch power spectra with sampling checks), and flags intervals for investigation using six documented rules and an explainable Isolation Forest model. Each finding states its evidence, threshold, suggested check and limitations. Recorded autopilot warnings are kept separate from the tool's own inferences.

I evaluated it on synthetic flights with labelled anomalies (rules: 9/9 events found; Isolation Forest: 3/9 at higher window precision) and on three public PX4 logs. There, every key metric matched an independent re-implementation, and airborne time agreed with the autopilot's own take-off/landing messages to within 5 ms. The project includes 88 automated tests, an English/Russian interface, HTML/CSV reports and full documentation of methods and limitations.

### LinkedIn announcement

> I've finished **DroneLog Analyzer**, a post-flight analysis tool for drone telemetry (PX4 ULog and CSV).
>
> What it does:
> ✈️ reconstructs airborne time from the flight controller's land detector
> 🔋 computes power and energy from voltage × current, handling irregular sampling and data gaps
> 📈 vibration statistics and Welch spectra, with checks for sampling problems
> 🔎 explainable anomaly detection: documented rules plus an Isolation Forest whose flags come with the features that caused them
> 📄 HTML diagnostic reports, English and Russian UI
>
> What I learned: verifying results matters as much as computing them. On three public PX4 logs, I checked every key metric against an independent implementation, and airborne time against the autopilot's own messages (within 5 ms). One log labelled "test flight" turned out never to have taken off.
>
> It's an educational/engineering tool, not a certified safety system. Built with Python, Streamlit, PyULog, SciPy, scikit-learn and Plotly; 88 automated tests.
>
> #Python #DataScience #UAV #PX4 #SignalProcessing #AnomalyDetection

### CV entry

**DroneLog Analyzer**: UAV flight-log analysis tool (personal project, 2026)
* Built a Python/Streamlit application for PX4 ULog and CSV telemetry with a modular analysis core (≈ 2 900 lines) separated from the UI.
* Implemented flight-state reconstruction, trapezoidal energy integration on irregular samples, vibration RMS and Welch spectral analysis with sampling-quality checks.
* Developed explainable anomaly detection (6 rule-based detectors + Isolation Forest with robust z-score explanations) and evaluated it on synthetic ground truth (precision/recall/F1).
* Verified results on three public PX4 logs against an independent implementation (all comparisons agree); 88 automated tests including UI rendering; EN/RU interface; HTML/CSV reporting.

---

## Русский

### Описание для портфолио

**DroneLog Analyzer — послеполётный анализ телеметрии гражданских БПЛА** (Python, Streamlit, PyULog, pandas, SciPy, scikit-learn, Plotly)

Я спроектировал и разработал веб-приложение для ретроспективного анализа полётных журналов PX4 ULog и CSV. Приложение восстанавливает состояние полёта по детектору посадки и вычисляет метрики высоты, скорости, батареи и энергии (интегрирование методом трапеций по нерегулярным отметкам времени). Оно анализирует сигналы акселерометра и гироскопа (СКЗ, скользящая статистика, спектры Уэлча с проверкой дискретизации) и отмечает интервалы для проверки с помощью шести документированных правил и объяснимой модели Isolation Forest. Для каждой находки указаны обоснование, порог, рекомендуемая проверка и ограничения. Предупреждения, записанные автопилотом, отделены от выводов инструмента.

Проект оценён на синтетических полётах с размеченными аномалиями (правила нашли 9 из 9 событий, Isolation Forest — 3 из 9 при более высокой точности по окнам) и на трёх публичных журналах PX4. На них все ключевые метрики совпали с независимой реализацией, а время в воздухе совпало с сообщениями автопилота о взлёте и посадке с точностью до 5 мс. В проекте 88 автотестов, интерфейс на английском и русском, HTML/CSV-отчёты и полная документация методов и ограничений.

### Публикация для LinkedIn

> Завершил **DroneLog Analyzer** — инструмент послеполётного анализа телеметрии дронов (PX4 ULog и CSV).
>
> Возможности:
> ✈️ восстановление времени в воздухе по детектору посадки полётного контроллера
> 🔋 мощность и энергия по напряжению и току с учётом нерегулярной дискретизации и пропусков
> 📈 статистика вибрации и спектры Уэлча с проверкой качества дискретизации
> 🔎 объяснимое обнаружение аномалий: документированные правила и Isolation Forest с указанием признаков, вызвавших отметку
> 📄 HTML-отчёты, интерфейс на русском и английском
>
> Главный вывод: проверка результатов важна не меньше, чем их вычисление. На трёх публичных журналах PX4 каждая ключевая метрика сверена с независимой реализацией, а время в воздухе — с сообщениями автопилота (расхождение менее 5 мс). Один журнал с подписью «тестовый полёт» оказался полётом, в котором аппарат так и не взлетел.
>
> Это учебный и инженерный инструмент, а не сертифицированная система безопасности. Python, Streamlit, PyULog, SciPy, scikit-learn, Plotly; 88 автотестов.

### Строка для резюме

**DroneLog Analyzer** — инструмент анализа полётных журналов БПЛА (личный проект, 2026)
* Разработал приложение на Python/Streamlit для телеметрии PX4 ULog и CSV с модульным аналитическим ядром (≈ 2 900 строк), отделённым от интерфейса.
* Реализовал восстановление состояния полёта, интегрирование энергии методом трапеций по нерегулярным отсчётам, анализ вибрации (СКЗ, спектры Уэлча) с проверкой качества дискретизации.
* Создал объяснимое обнаружение аномалий (6 правил + Isolation Forest с робастными z-оценками) и оценил его на синтетической эталонной разметке (точность, полнота, F1).
* Проверил результаты на трёх публичных журналах PX4 с помощью независимой реализации (все сравнения совпали); 88 автотестов, включая отрисовку интерфейса; интерфейс EN/RU; HTML/CSV-отчёты.
