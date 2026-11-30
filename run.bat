@echo off
setlocal EnableExtensions

cd /d "%~dp0"

set "LMSTUDIO_EXE=C:\Program Files\LM Studio\LM Studio.exe"
set "LMS=C:\Users\ni6hant\.lmstudio\bin\lms.exe"
set "MODEL=nvidia/nemotron-3-nano-4b"
set "PYTHON_URL=https://www.python.org/ftp/python/3.15.2/python-3.15.2-amd64.exe"
set "NODE_URL=https://nodejs.org/dist/v22.11.0/node-v22.11.0-x64.msi"

echo ============================================================
echo  Local PDF Intelligence
echo  (created with Agentic AI: Beam Free)
echo ============================================================
echo.

:: ============================================================
:: 1. Ensure Python 3.15.2 is installed
:: ============================================================
where python >nul 2>&1
if errorlevel 1 (
    echo [INFO] Python not found. Installing Python 3.15.2...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "try { Invoke-WebRequest -Uri '%PYTHON_URL%' -OutFile '%TEMP%\python-installer.exe' -UseBasicParsing } catch { Write-Host 'Download failed:' $_.Exception.Message; exit 1 }"
    if not exist "%TEMP%\python-installer.exe" (
        echo [ERROR] Could not download Python installer. Install Python 3.15.2 manually from https://www.python.org/downloads/
        pause
        exit /b 1
    )
    "%TEMP%\python-installer.exe" /quiet InstallAllUsers=1 PrependPath=1 Include_test=0
    if errorlevel 1 (
        echo [ERROR] Python installation failed. Run the installer manually: %TEMP%\python-installer.exe
        pause
        exit /b 1
    )
    del "%TEMP%\python-installer.exe" 2>nul
    echo [INFO] Python installed. Refreshing PATH...
    set "PATH=C:\Program Files\Python315;C:\Program Files\Python315\Scripts;%PATH%"
)

python --version 2>&1 | findstr /I "3.15" >nul
if errorlevel 1 (
    echo [WARN] Python 3.15.x not detected on PATH. Continuing with available python.
)

:: ============================================================
:: 2. Ensure Node.js / npm is installed (for the frontend)
:: ============================================================
where npm >nul 2>&1
if errorlevel 1 (
    echo [INFO] Node.js/npm not found. Installing Node.js LTS...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "try { Invoke-WebRequest -Uri '%NODE_URL%' -OutFile '%TEMP%\node-installer.msi' -UseBasicParsing } catch { Write-Host 'Download failed:' $_.Exception.Message; exit 1 }"
    if not exist "%TEMP%\node-installer.msi" (
        echo [ERROR] Could not download Node.js installer. Install Node.js LTS manually from https://nodejs.org/
        pause
        exit /b 1
    )
    msiexec /i "%TEMP%\node-installer.msi" /qn /norestart
    if errorlevel 1 (
        echo [ERROR] Node.js installation failed. Run the installer manually: %TEMP%\node-installer.msi
        pause
        exit /b 1
    )
    del "%TEMP%\node-installer.msi" 2>nul
    echo [INFO] Node.js installed. Refreshing PATH...
    set "PATH=C:\Program Files\nodejs;%PATH%"
)

:: ============================================================
:: 3. Create venv and install Python dependencies
:: ============================================================
if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Creating virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
)
echo [INFO] Installing/updating Python dependencies...
.venv\Scripts\python.exe -m pip install --upgrade pip >nul 2>&1
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Failed to install Python dependencies.
    pause
    exit /b 1
)

:: ============================================================
:: 4. Install frontend dependencies
:: ============================================================
if not exist "frontend\node_modules" (
    echo [INFO] Installing frontend dependencies...
    pushd frontend
    call npm install
    popd
    if errorlevel 1 (
        echo [ERROR] Failed to install frontend dependencies.
        pause
        exit /b 1
    )
)

:: ============================================================
:: 5. Start LM Studio and load the model
:: ============================================================
tasklist /FI "IMAGENAME eq LM Studio.exe" 2>nul | find /I "LM Studio.exe" >nul
if errorlevel 1 (
    echo [INFO] Starting LM Studio application...
    if exist %LMSTUDIO_EXE% (
        start "" %LMSTUDIO_EXE%
        timeout /t 12 /nobreak >nul
    ) else (
        echo [WARN] LM Studio not found at %LMSTUDIO_EXE%. Please start it manually.
    )
) else (
    echo [INFO] LM Studio is already running.
)

if exist %LMS% (
    echo [INFO] Ensuring LM Studio local server is running on port 1234...
    %LMS% server start --port 1234 >nul 2>&1
    timeout /t 4 /nobreak >nul
    echo [INFO] Loading model %MODEL%...
    echo y | %LMS% unload --all >nul 2>&1
    timeout /t 2 /nobreak >nul
    %LMS% load %MODEL% -y >nul 2>&1
    timeout /t 2 /nobreak >nul
    echo [INFO] Loaded models:
    %LMS% ps 2>&1
) else (
    echo [WARN] lms CLI not found at %LMS%. Skipping server/model automation.
    echo [WARN] Make sure LM Studio is running with a model loaded on port 1234.
)

:: ============================================================
:: 6. Launch backend and frontend
:: ============================================================
echo.
echo [INFO] Launching backend on http://127.0.0.1:8000
start "Local PDF Intelligence - Backend" cmd /k "cd /d %~dp0 && .venv\Scripts\python.exe -m uvicorn src.main:app --host 127.0.0.1 --port 8000"

echo [INFO] Launching frontend on http://localhost:5173
start "Local PDF Intelligence - Frontend" cmd /k "cd /d %~dp0\frontend && npm run dev"

echo.
echo Backend:  http://127.0.0.1:8000
echo Frontend: http://localhost:5173
echo UI (built): http://127.0.0.1:8000/ui
echo.
echo Close the two opened windows to stop the application.
timeout /t 4 /nobreak >nul
start "" "http://localhost:5173"
endlocal