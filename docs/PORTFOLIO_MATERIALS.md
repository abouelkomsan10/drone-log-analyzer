# Portfolio materials

All statements below describe work that was actually completed and verified.

> **Disclosure of AI assistance.** This project was developed with substantial help from an AI coding assistant (Claude, Anthropic). Many universities and scholarship programmes require such assistance to be disclosed, so check the rules of each programme. Suggested sentence (EN): *"I developed this project with the help of an AI coding assistant; I defined the requirements, reviewed the design and verified the results, including the independent checks and tests described here."* (RU): *«Проект разработан с помощью ИИ-ассистента для программирования; я сформулировал требования, проверял архитектуру и результаты, включая описанные независимые проверки и тесты.»* Be ready to explain every part in an interview (see [DEFENSE_QUESTIONS.md](DEFENSE_QUESTIONS.md)). Links: GitHub https://github.com/abouelkomsan10/drone-log-analyzer · Live demo https://dronelog-analytics.streamlit.app/

---

## English

### Portfolio description

**DroneLog Analyzer: post-flight telemetry analysis for civilian drones** (Python, Streamlit, PyULog, pandas, SciPy, scikit-learn, Plotly)

With the help of an AI coding assistant, I built a web application for retrospective analysis of PX4 ULog and CSV flight logs. It reconstructs flight state from the land detector, computes altitude, speed, battery and energy metrics (trapezoidal integration on irregular timestamps), analyses accelerometer and gyroscope signals (RMS, rolling statistics, Welch power spectra with sampling checks), and flags intervals for investigation using six documented rules and an explainable Isolation Forest model. Each finding states its evidence, threshold, suggested check and limitations. Recorded autopilot warnings are kept separate from the tool's own inferences.

I evaluated it on synthetic flights with labelled anomalies (rules: 9/9 events found; Isolation Forest: 3/9 at higher window precision) and on three public PX4 logs. There, every key metric matched an independent re-implementation, and airborne time agreed with the autopilot's own take-off/landing messages to within 5 ms. The project includes 128 automated tests, an automated real-browser QA suite (232 checks), an English/Russian interface, HTML/CSV reports and full documentation of methods and limitations.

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
> I built it with an AI coding assistant and focused on requirements, verification and testing.
>
> It's an educational/engineering tool, not a certified safety system. Built with Python, Streamlit, PyULog, SciPy, scikit-learn and Plotly; 128 automated tests plus a real-browser QA suite.
>
> #Python #DataScience #UAV #PX4 #SignalProcessing #AnomalyDetection

### CV entry

**DroneLog Analyzer**: UAV flight-log analysis tool (personal project, 2026)
* Built a Python/Streamlit application for PX4 ULog and CSV telemetry with a modular analysis core (≈ 2 900 lines) separated from the UI.
* Implemented flight-state reconstruction, trapezoidal energy integration on irregular samples, vibration RMS and Welch spectral analysis with sampling-quality checks.
* Developed explainable anomaly detection (6 rule-based detectors + Isolation Forest with robust z-score explanations) and evaluated it on synthetic ground truth (precision/recall/F1).
* Verified results on three public PX4 logs against an independent implementation (all comparisons agree); 128 automated tests and 232 automated real-browser checks; EN/RU interface; HTML/CSV reporting.

### University scholarship / admission portfolio description

**Project: DroneLog Analyzer, retrospective analysis of civilian UAV flight logs**

*Motivation.* After a drone flight, the flight controller leaves behind a log with hundreds of signals recorded at different rates. Engineers and students need to know what actually happened: how long the aircraft was airborne, how much energy it used, whether the battery and sensors behaved consistently, and where to look first. I wanted to build a tool that answers these questions **with verifiable numbers**, and that is explicit about what the data cannot show.

*What I did.* I specified, directed and validated the development of a Python application that reads PX4 ULog and CSV telemetry, converts it to a documented canonical format without inventing missing data, and computes flight metrics, battery energy (trapezoidal integration on irregular timestamps), vibration statistics and Welch frequency spectra with sampling-quality checks. For anomaly detection I combined six documented statistical rules with an unsupervised Isolation Forest model. Every finding is explained by the features behind it and carries a suggested engineering check and its limitations.

*How I verified it.* On synthetic flights with labelled anomalies, the rules found 9/9 events and the Isolation Forest 3/9, at higher precision. On three public PX4 flight logs, all key metrics matched a second, independent implementation, and the computed airborne time agreed with the autopilot's own take-off/landing messages to within 5 ms. The software has 128 automated tests and an automated real-browser test suite (232 checks across both languages, both themes, mobile layouts, real and corrupted files). Final quality assurance found and fixed eight defects, including a crash on corrupted logs and a content-injection risk.

*What I learned.* Correct software is not enough. Results must be verified independently, limitations stated openly, and measurement kept separate from interpretation. One public log described as a "test flight" turned out never to have left the ground, which the analysis made obvious. I would like to continue this work in a master's programme: collecting labelled real-world flight data and studying how far data-driven methods can reliably support UAV maintenance and safety investigations.

---

## Русский

### Описание для портфолио

**DroneLog Analyzer — послеполётный анализ телеметрии гражданских БПЛА** (Python, Streamlit, PyULog, pandas, SciPy, scikit-learn, Plotly)

С помощью ИИ-ассистента для программирования я создал веб-приложение для ретроспективного анализа полётных журналов PX4 ULog и CSV. Приложение восстанавливает состояние полёта по детектору посадки и вычисляет метрики высоты, скорости, батареи и энергии (интегрирование методом трапеций по нерегулярным отметкам времени). Оно анализирует сигналы акселерометра и гироскопа (СКЗ, скользящая статистика, спектры Уэлча с проверкой дискретизации) и отмечает интервалы для проверки с помощью шести документированных правил и объяснимой модели Isolation Forest. Для каждой находки указаны обоснование, порог, рекомендуемая проверка и ограничения. Предупреждения, записанные автопилотом, отделены от выводов инструмента.

Проект оценён на синтетических полётах с размеченными аномалиями (правила нашли 9 из 9 событий, Isolation Forest — 3 из 9 при более высокой точности по окнам) и на трёх публичных журналах PX4. На них все ключевые метрики совпали с независимой реализацией, а время в воздухе совпало с сообщениями автопилота о взлёте и посадке с точностью до 5 мс. В проекте 128 автотестов, автоматическая проверка в реальном браузере (232 проверки), интерфейс на английском и русском, HTML/CSV-отчёты и полная документация методов и ограничений.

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
> Проект создан с помощью ИИ-ассистента для программирования; я сосредоточился на требованиях, проверке и тестировании.
>
> Это учебный и инженерный инструмент, а не сертифицированная система безопасности. Python, Streamlit, PyULog, SciPy, scikit-learn, Plotly; 128 автотестов и проверка в реальном браузере.

### Строка для резюме

**DroneLog Analyzer** — инструмент анализа полётных журналов БПЛА (личный проект, 2026)
* Разработал приложение на Python/Streamlit для телеметрии PX4 ULog и CSV с модульным аналитическим ядром (≈ 2 900 строк), отделённым от интерфейса.
* Реализовал восстановление состояния полёта, интегрирование энергии методом трапеций по нерегулярным отсчётам, анализ вибрации (СКЗ, спектры Уэлча) с проверкой качества дискретизации.
* Создал объяснимое обнаружение аномалий (6 правил + Isolation Forest с робастными z-оценками) и оценил его на синтетической эталонной разметке (точность, полнота, F1).
* Проверил результаты на трёх публичных журналах PX4 с помощью независимой реализации (все сравнения совпали); 128 автотестов и 232 автоматических проверок в реальном браузере; интерфейс EN/RU; HTML/CSV-отчёты.

### Описание для стипендии / поступления в магистратуру

**Проект: DroneLog Analyzer — ретроспективный анализ полётных журналов гражданских БПЛА**

*Мотивация.* После полёта дрона полётный контроллер оставляет журнал с сотнями сигналов, записанных с разной частотой. Инженерам и студентам важно понять, что произошло на самом деле: сколько аппарат был в воздухе, сколько энергии израсходовал, вели ли себя батарея и датчики согласованно и где искать причину в первую очередь. Я хотел создать инструмент, который отвечает на эти вопросы **проверяемыми числами** и прямо говорит о том, чего данные показать не могут.

*Что я сделал.* Я сформулировал требования, руководил разработкой и проверил результаты приложения на Python. Оно читает телеметрию PX4 ULog и CSV, переводит её в документированный канонический формат без выдумывания отсутствующих данных и вычисляет полётные метрики, энергию батареи (метод трапеций по нерегулярным отметкам времени), статистику вибрации и спектры Уэлча с проверкой качества дискретизации. Для обнаружения аномалий я объединил шесть документированных статистических правил и модель Isolation Forest (обучение без учителя). Каждая находка объясняется признаками, которые её вызвали, и сопровождается рекомендуемой инженерной проверкой и ограничениями.

*Как я это проверил.* На синтетических полётах с размеченными аномалиями правила нашли 9 из 9 событий, Isolation Forest — 3 из 9 при более высокой точности. На трёх публичных журналах PX4 все ключевые метрики совпали со второй, независимой реализацией, а время в воздухе совпало с сообщениями автопилота о взлёте и посадке с точностью до 5 мс. У программы 128 автотестов и автоматическая проверка в реальном браузере (232 проверки: оба языка, обе темы, мобильные экраны, реальные и повреждённые файлы). Итоговая проверка качества выявила и устранила восемь дефектов, включая сбой на повреждённых журналах и риск внедрения содержимого.

*Чему я научился.* Правильно работающего кода недостаточно. Результаты нужно проверять независимо, ограничения — открыто называть, а измерение отделять от интерпретации. Один публичный журнал с подписью «тестовый полёт» оказался полётом, в котором аппарат так и не взлетел, и анализ сразу это показал. Я хотел бы продолжить эту работу в магистратуре: собирать размеченные реальные полётные данные и исследовать, насколько надёжно методы анализа данных могут поддерживать техническое обслуживание БПЛА и расследование инцидентов.
