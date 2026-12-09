@echo off
REM build_windows.bat — Build a portable Windows .exe
REM Creates: dist\AI Chat Exporter.exe (one-file, no Python needed)
setlocal enabledelayedexpansion
cd /d "%~dp0"

REM --- Find Python ---
set "PYTHON_BIN="
where python3 >nul 2>&1 && set "PYTHON_BIN=python3" && goto :found_python
where python >nul 2>&1 && set "PYTHON_BIN=python" && goto :found_python
echo Python 3.9+ is required. Install Python and try again.
pause
exit /b 1
:found_python

REM --- Verify Python version ---
%PYTHON_BIN% -c "import sys; assert sys.version_info >= (3, 9)" >nul 2>&1
if errorlevel 1 (
    echo Python 3.9+ is required. Current version is too old.
    pause
    exit /b 1
)

REM --- Create build venv ---
set "BUILD_ENV=.build_windows_venv"
set "BUILD_PY=%BUILD_ENV%\Scripts\python.exe"

if not exist "%BUILD_PY%" (
    echo Creating build environment...
    %PYTHON_BIN% -m venv "%BUILD_ENV%"
    if errorlevel 1 (
        echo Could not create the build environment.
        pause
        exit /b 1
    )
)

REM --- Install PyInstaller ---
"%BUILD_PY%" -c "import PyInstaller" >nul 2>&1
if errorlevel 1 (
    echo Installing PyInstaller...
    "%BUILD_PY%" -m pip install --quiet pyinstaller
    if errorlevel 1 (
        echo Could not install PyInstaller.
        pause
        exit /b 1
    )
)

REM --- Build one-file executable ---
echo Building AI Chat Exporter for Windows...
"%BUILD_PY%" -m PyInstaller ^
    --noconfirm --clean --onefile --windowed ^
    --name "AI Chat Exporter" ^
    --icon "assets\AppIcon.ico" ^
    --strip ^
    --exclude-module unittest ^
    --exclude-module pydoc ^
    --exclude-module doctest ^
    --exclude-module test ^
    --add-data "chatgpt_share_to_txt.py;." ^
    --add-data "assets;assets" ^
    app.py

if errorlevel 1 (
    echo Build failed.
    pause
    exit /b 1
)

echo.
echo Build complete: dist\AI Chat Exporter.exe
echo.
pause
