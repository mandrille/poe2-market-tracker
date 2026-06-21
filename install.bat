@echo off
cd /d %~dp0
echo ============================================
echo  PoE2 Exchange - First-time setup
echo ============================================
echo.

where python >nul 2>nul
if %errorlevel% equ 0 (
    set PYTHON_CMD=python
) else (
    where py >nul 2>nul
    if %errorlevel% equ 0 (
        set PYTHON_CMD=py
    ) else (
        echo ERROR: Python was not found on your PATH.
        echo.
        echo Install Python 3.11 or newer from https://python.org/downloads/
        echo IMPORTANT: tick "Add python.exe to PATH" during installation.
        echo Then run this file again.
        pause
        exit /b 1
    )
)

echo Using Python command: %PYTHON_CMD%
%PYTHON_CMD% --version
echo.

echo Creating virtual environment in .\venv ...
%PYTHON_CMD% -m venv venv
if %errorlevel% neq 0 (
    echo ERROR: Failed to create the virtual environment.
    pause
    exit /b 1
)

echo.
echo Installing dependencies - this can take a minute...
call venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r backend\requirements.txt
if %errorlevel% neq 0 (
    echo.
    echo ERROR: Dependency installation failed. Check your internet connection
    echo and try running install.bat again.
    pause
    exit /b 1
)

echo.
echo ============================================
echo  Setup complete!
echo  Double-click start.bat any time to run the app.
echo ============================================
pause
