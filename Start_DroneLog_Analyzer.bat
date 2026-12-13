@echo off
rem ==========================================================================
rem  DroneLog Analyzer - Windows launcher
rem  * creates .venv and installs requirements when needed
rem  * starts Streamlit on http://localhost:8502 (bound to 127.0.0.1 only)
rem  * reuses an already running DroneLog Analyzer server
rem  * never touches other applications (e.g. a different app on port 8501)
rem ==========================================================================
setlocal EnableExtensions
title DroneLog Analyzer launcher
cd /d "%~dp0"

set "PORT=8502"
set "URL=http://localhost:%PORT%"
set "ID_URL=http://127.0.0.1:%PORT%/app/static/dronelog_id.txt"
set "VENV_PY=%CD%\.venv\Scripts\python.exe"

rem ---- 1. Is something already listening on the port? ------------------------
rem A listening socket line looks like:  TCP  127.0.0.1:8502  0.0.0.0:0  LISTENING  1234
set "PORT_BUSY="
netstat -ano | findstr /r /c:":%PORT%  *[^ ]*:0  *LISTENING" >nul && set "PORT_BUSY=1"
if defined PORT_BUSY (
    powershell -NoProfile -ExecutionPolicy Bypass -Command ^
      "try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 '%ID_URL%'; if ($r.Content -match 'DroneLog Analyzer') { exit 0 } else { exit 1 } } catch { exit 1 }"
    if errorlevel 1 (
        echo [ERROR] Port %PORT% is used by another application. DroneLog Analyzer will not interfere with it.
        echo         Close that application or free port %PORT%, then run this launcher again.
        pause
        exit /b 1
    )
    echo DroneLog Analyzer is already running - opening %URL%
    start "" "%URL%"
    exit /b 0
)

rem ---- 2. Virtual environment ---------------------------------------------------
if not exist "%VENV_PY%" (
    echo Creating virtual environment .venv ...
    where py >nul 2>nul && (py -3.12 -m venv .venv) || (python -m venv .venv)
    if not exist "%VENV_PY%" (
        echo [ERROR] Could not create the virtual environment. Install Python 3.12 from https://www.python.org/ and retry.
        pause
        exit /b 1
    )
)

rem ---- 3. Dependencies (re-installed only when requirements.txt changes) --------
fc /b requirements.txt ".venv\requirements.installed" >nul 2>nul
if errorlevel 1 (
    echo Installing dependencies ...
    "%VENV_PY%" -m pip install --disable-pip-version-check -q -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Dependency installation failed. See the messages above.
        pause
        exit /b 1
    )
    copy /y requirements.txt ".venv\requirements.installed" >nul
)

rem ---- 4. Start the server in its own window (keeps running after this closes) --
echo Starting DroneLog Analyzer on %URL% ...
start "DroneLog Analyzer server (port %PORT%) - close this window to stop" /min ^
    "%VENV_PY%" -m streamlit run app.py --server.port %PORT% --server.address 127.0.0.1 --server.headless true

rem ---- 5. Wait until it answers, then open the browser -------------------------
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$deadline = (Get-Date).AddSeconds(90); while ((Get-Date) -lt $deadline) { try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 '%ID_URL%'; if ($r.Content -match 'DroneLog Analyzer') { exit 0 } } catch {} ; Start-Sleep -Milliseconds 700 }; exit 1"
if errorlevel 1 (
    echo [ERROR] The server did not start within 90 s. Check the "DroneLog Analyzer server" window for errors.
    pause
    exit /b 1
)
start "" "%URL%"
echo DroneLog Analyzer is running at %URL%  (close the server window to stop it)
ping -n 4 127.0.0.1 >nul
exit /b 0
