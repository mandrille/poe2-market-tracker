@echo off
cd /d %~dp0

if not exist venv (
    echo First run detected - setting things up first...
    echo.
    call install.bat
    if not exist venv (
        echo Setup did not finish successfully. See messages above.
        pause
        exit /b 1
    )
)

call venv\Scripts\activate.bat

echo ============================================
echo  PoE2 Exchange is starting...
echo  Dashboard:  http://localhost:8000
echo.
echo  Keep this window open while you use the app.
echo  Press Ctrl+C in this window to stop the server.
echo ============================================
echo.

REM Open the browser a few seconds after launch, once the server is up.
start "" cmd /c "timeout /t 3 >nul && start http://localhost:8000"

uvicorn backend.main:app --host 127.0.0.1 --port 8000

echo.
echo Server stopped.
pause
