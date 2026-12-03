@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"

:: Main way to show the demo: one Docker container with the app, pitch_kz.html and External Antifraud B.
:: Rules as in START_WINDOWS.bat: !ERRORLEVEL! inside blocks, no parentheses in echo inside blocks, CRLF.

set "VIGILIA_VERSION="
for /f "tokens=2 delims==" %%v in ('findstr /b /c:"APP_VERSION = " "%~dp0backend\app\config.py"') do set "VIGILIA_VERSION=%%v"
if not defined VIGILIA_VERSION set "VIGILIA_VERSION=?"
set "VIGILIA_VERSION=%VIGILIA_VERSION: =%"
set "VIGILIA_VERSION=%VIGILIA_VERSION:"=%"
title VIGILIA %VIGILIA_VERSION% — Запуск через Docker

set "NO_PAUSE=0"
if /I "%~1"=="--no-pause" set "NO_PAUSE=1"

set "IMAGE=vigilia:local"
set "CONTAINER=vigilia"
set "PITCH_URL=http://localhost:5173/pitch_kz.html"

echo ============================================================
echo   VIGILIA %VIGILIA_VERSION% — запуск через Docker
echo ============================================================
echo.

:: ---------------------------------------------------------------- 1. Docker is installed and running
where docker >nul 2>&1
if !ERRORLEVEL! neq 0 (
    echo [ОШИБКА] Docker не установлен. Установите Docker Desktop: https://www.docker.com/products/docker-desktop/
    goto :fail
)
docker info >nul 2>&1
if !ERRORLEVEL! neq 0 (
    echo [ОШИБКА] Docker Desktop не запущен.
    echo          Запустите Docker Desktop, дождитесь статуса "Engine running" и запустите этот файл снова.
    goto :fail
)
echo [1/4] Docker запущен.

:: ---------------------------------------------------------------- 2. Image: build if missing or the code changed
set "SRC_HASH="
for /f "usebackq delims=" %%h in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0docker\source-hash.ps1" 2^>nul`) do set "SRC_HASH=%%h"

set "IMAGE_EXISTS=0"
docker image inspect %IMAGE% >nul 2>&1
if !ERRORLEVEL! equ 0 set "IMAGE_EXISTS=1"

set "IMAGE_CURRENT=0"
if defined SRC_HASH (
    for /f %%i in ('docker images -q --filter "label=vigilia.source_hash=!SRC_HASH!" %IMAGE%') do set "IMAGE_CURRENT=1"
)

if "!IMAGE_CURRENT!"=="1" (
    echo [2/4] Образ %IMAGE% актуален - сборка не нужна.
) else (
    if "!IMAGE_EXISTS!"=="1" (
        echo [2/4] Код изменился - пересобираю образ...
    ) else (
        echo [2/4] Образа нет - собираю. Первая сборка требует интернет и занимает несколько минут...
    )
    docker build --label "vigilia.source_hash=!SRC_HASH!" -t %IMAGE% .
    if !ERRORLEVEL! neq 0 (
        if "!IMAGE_EXISTS!"=="1" (
            echo.
            echo [ВНИМАНИЕ] Сборка не удалась - например, нет интернета. Запускаю уже собранный образ:
            echo            он может не содержать последних изменений кода.
        ) else (
            echo [ОШИБКА] Сборка образа не удалась. Проверьте интернет и сообщения выше,
            echo          или загрузите готовый образ: LOAD_DOCKER_IMAGE.bat
            goto :fail
        )
    )
)

:: ---------------------------------------------------------------- 3. Fresh container on localhost:5173
:: A new container each time: the demo starts from a clean database.
docker rm -f %CONTAINER% >nul 2>&1
docker run -d --name %CONTAINER% -e PORT=5173 -p 5173:5173 %IMAGE% >nul
if !ERRORLEVEL! neq 0 (
    echo [ОШИБКА] Контейнер не запустился. Чаще всего порт 5173 занят:
    echo          остановите STOP_WINDOWS.bat или другую программу на этом порту и повторите.
    goto :fail
)
echo [3/4] Контейнер %CONTAINER% запущен, жду готовности...

:: ---------------------------------------------------------------- 4. Wait until healthy, then open the pitch
set /a WAITED=0
:wait_loop
set "HS="
for /f "usebackq delims=" %%s in (`docker inspect -f "{{.State.Health.Status}}" %CONTAINER% 2^>nul`) do set "HS=%%s"
if "!HS!"=="healthy" goto :ready
set "RUNNING="
for /f "usebackq delims=" %%r in (`docker inspect -f "{{.State.Running}}" %CONTAINER% 2^>nul`) do set "RUNNING=%%r"
if not "!RUNNING!"=="true" (
    echo [ОШИБКА] Контейнер остановился. Последние строки журнала:
    docker logs --tail 30 %CONTAINER%
    goto :fail
)
if !WAITED! geq 120 (
    echo [ОШИБКА] Контейнер не ответил за 120 с. Последние строки журнала:
    docker logs --tail 30 %CONTAINER%
    goto :fail
)
ping -n 2 127.0.0.1 >nul
set /a WAITED+=1
goto :wait_loop

:ready
echo [4/4] Готово за !WAITED! с.
echo.
echo ============================================================
echo   Презентация : %PITCH_URL%
echo   Приложение  : http://localhost:5173/   - кнопка Live Demo на последнем слайде
echo   Остановка   : STOP_DOCKER.bat
echo ============================================================
start "" "%PITCH_URL%"
exit /b 0

:fail
echo.
if "%NO_PAUSE%"=="0" pause
exit /b 1
