@echo off
setlocal

cd /d "%~dp0"

set "LMSTUDIO_EXE=C:\Program Files\LM Studio\LM Studio.exe"
set "LMS=C:\Users\ni6hant\.lmstudio\bin\lms.exe"
set "MODEL=nvidia/nemotron-3-nano-4b"

echo ============================================================
echo  Local PDF Intelligence
echo  (created with Agentic AI: Beam Free)
echo ============================================================
echo.

:: ---- 1. Ensure LM Studio is running ----
tasklist /FI "IMAGENAME eq LM Studio.exe" 2>nul | find /I "LM Studio.exe" >nul
if errorlevel 1 (
    echo [INFO] Starting LM Studio application...
    if exist %LMSTUDIO_EXE% (
        start "" %LMSTUDIO_EXE%
        timeout /t 10 /nobreak >nul
    ) else (
        echo [WARN] LM Studio not found at %LMSTUDIO_EXE%. Please start it manually.
    )
) else (
    echo [INFO] LM Studio is already running.
)

:: ---- 2. Start LM Studio local server (idempotent) ----
if exist %LMS% (
    echo [INFO] Ensuring LM Studio local server is running on port 1234...
    %LMS% server start --port 1234 >nul 2>&1
    timeout /t 3 /nobreak >nul
    echo [INFO] Loading model %MODEL%...
    %LMS% load %MODEL% -y --auto >nul 2>&1
    timeout /t 2 /nobreak >nul
    echo [INFO] Loaded models:
    %LMS% ps 2>&1
) else (
    echo [WARN] lms CLI not found at %LMS%. Skipping server/model automation.
)

:: ---- 3. Python venv check ----
if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment not found. Run setup first:
    echo    python -m venv .venv
    echo    .venv\Scripts\python.exe -m pip install -r requirements.txt
    pause
    exit /b 1
)

:: ---- 4. Frontend deps ----
if not exist "frontend\node_modules" (
    echo [INFO] Installing frontend dependencies...
    pushd frontend
    call npm install
    popd
)

:: ---- 5. Launch backend and frontend ----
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