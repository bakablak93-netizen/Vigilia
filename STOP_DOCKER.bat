@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"
:: Stops and removes the demo container (the image stays, so the next START_DOCKER.bat is fast).

set "NO_PAUSE=0"
if /I "%~1"=="--no-pause" set "NO_PAUSE=1"

docker info >nul 2>&1
if !ERRORLEVEL! neq 0 (
    echo [ОШИБКА] Docker Desktop не запущен - контейнер VIGILIA сейчас точно не работает.
    goto :fail
)
docker inspect vigilia >nul 2>&1
if !ERRORLEVEL! neq 0 (
    echo Контейнер vigilia не запущен.
    exit /b 0
)
docker rm -f vigilia >nul
if !ERRORLEVEL! neq 0 (
    echo [ОШИБКА] Не удалось остановить контейнер vigilia.
    goto :fail
)
echo Контейнер vigilia остановлен. Образ сохранён: следующий запуск START_DOCKER.bat будет быстрым.
exit /b 0

:fail
if "%NO_PAUSE%"=="0" pause
exit /b 1
