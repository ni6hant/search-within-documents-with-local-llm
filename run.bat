@echo off
setlocal

cd /d "%~dp0"

echo ============================================================
echo  Local PDF Intelligence - starting backend and frontend
echo ============================================================

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment not found. Run setup first:
    echo    python -m venv .venv
    echo    .venv\Scripts\python.exe -m pip install -r requirements.txt
    pause
    exit /b 1
)

if not exist "frontend\node_modules" (
    echo [INFO] Installing frontend dependencies...
    pushd frontend
    call npm install
    popd
)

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
timeout /t 3 /nobreak >nul
start "" "http://localhost:5173"
endlocal