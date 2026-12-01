@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"

:: Rules for editing this file:
::  - inside ( ... ) blocks read the exit code as !ERRORLEVEL! (delayed), never %ERRORLEVEL%;
::  - no parentheses and no exclamation marks inside echo text in blocks;
::  - the file must keep CRLF line endings (see .gitattributes), labels break with LF.

:: Version comes from backend\app\config.py (APP_VERSION), the single source.
set "VIGILIA_VERSION="
for /f "tokens=2 delims==" %%v in ('findstr /b /c:"APP_VERSION = " "%~dp0backend\app\config.py"') do set "VIGILIA_VERSION=%%v"
if not defined VIGILIA_VERSION set "VIGILIA_VERSION=?"
set "VIGILIA_VERSION=%VIGILIA_VERSION: =%"
set "VIGILIA_VERSION=%VIGILIA_VERSION:"=%"
title VIGILIA %VIGILIA_VERSION% — Запуск локальной лаборатории

set "NO_PAUSE=0"
if /I "%~1"=="--no-pause" set "NO_PAUSE=1"

set "ROOT=%~dp0"
set "VENV_PY=%ROOT%backend\.venv\Scripts\python.exe"
set "REQ=%ROOT%backend\requirements.txt"
set "REQ_STAMP=%ROOT%backend\.venv\requirements.installed.txt"
set "APP_URL=http://localhost:5173/"

echo ============================================================
echo   VIGILIA %VIGILIA_VERSION% — Лаборатория безопасности банковских систем
echo   Запуск: Backend API + External Antifraud B + интерфейс
echo ============================================================
echo.

if not exist "%ROOT%logs" mkdir "%ROOT%logs"

:: ---------------------------------------------------------------- 1. Python environment
if exist "%VENV_PY%" (
    echo [1/4] Окружение backend\.venv найдено.
) else (
    call :find_system_python
    if not defined SYS_PY (
        echo [ОШИБКА] Не найден Python 3.11 или новее.
        echo          Установите Python с https://www.python.org/downloads/
        echo          и отметьте "Add python.exe to PATH", затем запустите этот файл снова.
        goto :fail
    )
    echo [1/4] Создаю окружение backend\.venv через: !SYS_PY!
    !SYS_PY! -m venv "%ROOT%backend\.venv"
    if !ERRORLEVEL! neq 0 (
        echo [ОШИБКА] Не удалось создать backend\.venv. Код: !ERRORLEVEL!
        goto :fail
    )
    if not exist "%VENV_PY%" (
        echo [ОШИБКА] backend\.venv создан без python.exe.
        goto :fail
    )
)

:: ---------------------------------------------------------------- 2. Backend dependencies
:: Installed on first launch and again whenever requirements.txt changes.
fc /b "%REQ%" "%REQ_STAMP%" >nul 2>&1
if !ERRORLEVEL! neq 0 (
    echo [2/4] Устанавливаю зависимости backend - первый запуск, это займёт несколько минут...
    "%VENV_PY%" -m pip install --disable-pip-version-check -r "%REQ%"
    if !ERRORLEVEL! neq 0 (
        echo [ОШИБКА] pip install завершился с ошибкой. Проверьте интернет и сообщения выше.
        goto :fail
    )
    copy /y "%REQ%" "%REQ_STAMP%" >nul
) else (
    echo [2/4] Зависимости backend уже установлены.
)

:: ---------------------------------------------------------------- 3. Node.js and frontend
where npm.cmd >nul 2>&1
if !ERRORLEVEL! neq 0 (
    echo [ОШИБКА] Не найден Node.js - npm.cmd отсутствует в PATH.
    echo          Установите Node.js 18 или новее: https://nodejs.org/
    goto :fail
)
if exist "%ROOT%frontend\node_modules\" (
    echo [3/4] Зависимости frontend уже установлены.
) else (
    echo [3/4] Устанавливаю зависимости frontend - npm ci...
    pushd "%ROOT%frontend"
    call npm.cmd ci --no-audit --no-fund
    set "NPM_RC=!ERRORLEVEL!"
    popd
    if !NPM_RC! neq 0 (
        echo [ОШИБКА] npm ci завершился с кодом !NPM_RC!. Проверьте интернет и сообщения выше.
        goto :fail
    )
)

:: ---------------------------------------------------------------- 4. Services
:: The service manager starts what is not running yet and returns only when every service
:: answers HTTP 200 (or the timeout passes). First launch on Windows can be slow.
echo [4/4] Запускаю сервисы и жду, пока все ответят...
"%VENV_PY%" "%ROOT%scripts\vigilia_service_manager.py" start --timeout 120
if !ERRORLEVEL! neq 0 (
    echo.
    echo [ОШИБКА] Не все сервисы ответили. Логи: %ROOT%logs\
    goto :fail
)

echo.
echo ============================================================
echo   VIGILIA %VIGILIA_VERSION% готова. Открываю браузер: %APP_URL%
echo   Backend API          : http://127.0.0.1:8001
echo   Документация API     : http://127.0.0.1:8001/docs
echo   External Antifraud B : http://127.0.0.1:8010
echo   Логи                 : %ROOT%logs\
echo   Остановка            : STOP_WINDOWS.bat
echo ============================================================
start "" "%APP_URL%"
exit /b 0

:: ---------------------------------------------------------------- helpers
:find_system_python
:: Sets SYS_PY to a Python 3.11+ launcher command, or leaves it undefined.
set "SYS_PY="
where py >nul 2>&1
if !ERRORLEVEL! equ 0 (
    py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
    if !ERRORLEVEL! equ 0 set "SYS_PY=py -3"
)
if defined SYS_PY exit /b 0
where python >nul 2>&1
if !ERRORLEVEL! equ 0 (
    python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
    if !ERRORLEVEL! equ 0 set "SYS_PY=python"
)
exit /b 0

:fail
echo.
echo ============================================================
echo   [ОШИБКА] VIGILIA %VIGILIA_VERSION% не запущена. Подробности выше и в папке logs\
echo ============================================================
if "%NO_PAUSE%"=="0" pause
exit /b 1
