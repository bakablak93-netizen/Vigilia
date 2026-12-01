@echo off
setlocal EnableExtensions
chcp 65001 >nul
:: Version comes from backend\app\config.py (APP_VERSION), the single source.
set "VIGILIA_VERSION="
for /f "tokens=2 delims==" %%v in ('findstr /b /c:"APP_VERSION = " "%~dp0backend\app\config.py"') do set "VIGILIA_VERSION=%%v"
if not defined VIGILIA_VERSION set "VIGILIA_VERSION=?"
set "VIGILIA_VERSION=%VIGILIA_VERSION: =%"
set "VIGILIA_VERSION=%VIGILIA_VERSION:"=%"
title VIGILIA %VIGILIA_VERSION% — Остановка сервисов

cd /d "%~dp0"

set "NO_PAUSE=0"
if /I "%~1"=="--no-pause" set "NO_PAUSE=1"

echo ============================================================
echo   VIGILIA %VIGILIA_VERSION% — Остановка локальных серверов VIGILIA
echo ============================================================
echo.

set "PYTHON_EXE="
if exist "backend\.venv\Scripts\python.exe" (
    set "PYTHON_EXE=%~dp0backend\.venv\Scripts\python.exe"
) else (
    where python >nul 2>&1
    if %ERRORLEVEL%==0 (
        set "PYTHON_EXE=python"
    )
)

if "%PYTHON_EXE%"=="" (
    echo [ОШИБКА] Python не найден. Остановка через скрипт невозможна.
    if "%NO_PAUSE%"=="0" pause
    exit /b 1
)

"%PYTHON_EXE%" "%~dp0scripts\vigilia_service_manager.py" stop
set "RC=%ERRORLEVEL%"

echo.
if "%NO_PAUSE%"=="0" pause
exit /b %RC%
