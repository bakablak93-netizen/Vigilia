@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"

:: Same rules as START_WINDOWS.bat: !ERRORLEVEL! inside blocks, CRLF line endings.

:: Version comes from backend\app\config.py (APP_VERSION), the single source.
set "VIGILIA_VERSION="
for /f "tokens=2 delims==" %%v in ('findstr /b /c:"APP_VERSION = " "%~dp0backend\app\config.py"') do set "VIGILIA_VERSION=%%v"
if not defined VIGILIA_VERSION set "VIGILIA_VERSION=?"
set "VIGILIA_VERSION=%VIGILIA_VERSION: =%"
set "VIGILIA_VERSION=%VIGILIA_VERSION:"=%"
title VIGILIA %VIGILIA_VERSION% — Остановка сервисов

set "NO_PAUSE=0"
if /I "%~1"=="--no-pause" set "NO_PAUSE=1"

echo ============================================================
echo   VIGILIA %VIGILIA_VERSION% — Остановка локальных серверов VIGILIA
echo ============================================================
echo.

set "PYTHON_EXE="
if exist "%~dp0backend\.venv\Scripts\python.exe" (
    set "PYTHON_EXE=%~dp0backend\.venv\Scripts\python.exe"
) else (
    where python >nul 2>&1
    if !ERRORLEVEL! equ 0 set "PYTHON_EXE=python"
)

if not defined PYTHON_EXE (
    echo [ОШИБКА] Python не найден. Остановка через скрипт невозможна.
    goto :fail
)

"%PYTHON_EXE%" "%~dp0scripts\vigilia_service_manager.py" stop
if !ERRORLEVEL! neq 0 goto :fail
exit /b 0

:fail
if "%NO_PAUSE%"=="0" pause
exit /b 1
