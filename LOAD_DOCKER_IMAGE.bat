@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"
:: Loads an image saved by SAVE_DOCKER_IMAGE.bat — no internet needed.
:: Usage: LOAD_DOCKER_IMAGE.bat [file.tar]   (default: vigilia-image.tar next to this file)

set "IN=%~1"
if "%IN%"=="" set "IN=%~dp0vigilia-image.tar"

if not exist "%IN%" (
    echo [ОШИБКА] Файл образа не найден: %IN%
    echo          Создайте его на компьютере с интернетом: SAVE_DOCKER_IMAGE.bat
    goto :fail
)
docker info >nul 2>&1
if !ERRORLEVEL! neq 0 (
    echo [ОШИБКА] Docker Desktop не запущен. Запустите его, дождитесь "Engine running" и повторите.
    goto :fail
)
echo Загружаю образ из %IN%...
docker load -i "%IN%"
if !ERRORLEVEL! neq 0 (
    echo [ОШИБКА] docker load завершился с ошибкой. Файл повреждён или скопирован не полностью.
    goto :fail
)
echo Готово. Запустите START_DOCKER.bat - он возьмёт этот образ без сборки и без интернета.
pause
exit /b 0

:fail
pause
exit /b 1
