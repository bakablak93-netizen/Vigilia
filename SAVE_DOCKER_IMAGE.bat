@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"
:: Saves the built image to a file for a computer without internet: LOAD_DOCKER_IMAGE.bat there.
:: Usage: SAVE_DOCKER_IMAGE.bat [file.tar]   (default: vigilia-image.tar next to this file)

set "OUT=%~1"
if "%OUT%"=="" set "OUT=%~dp0vigilia-image.tar"

docker info >nul 2>&1
if !ERRORLEVEL! neq 0 (
    echo [ОШИБКА] Docker Desktop не запущен. Запустите его и повторите.
    goto :fail
)
docker image inspect vigilia:local >nul 2>&1
if !ERRORLEVEL! neq 0 (
    echo [ОШИБКА] Образ vigilia:local ещё не собран. Сначала запустите START_DOCKER.bat - нужен интернет.
    goto :fail
)
echo Сохраняю образ vigilia:local в %OUT% - обычно 200–800 МБ, это займёт минуту...
docker save -o "%OUT%" vigilia:local
if !ERRORLEVEL! neq 0 (
    echo [ОШИБКА] docker save завершился с ошибкой. Проверьте свободное место на диске.
    goto :fail
)
for %%F in ("%OUT%") do set "SIZE=%%~zF"
set /a SIZE_MB=!SIZE:~0,-6!+0
echo Готово: %OUT%, примерно !SIZE_MB! МБ.
echo На другом компьютере: скопируйте весь каталог VIGILIA вместе с этим файлом и запустите LOAD_DOCKER_IMAGE.bat.
pause
exit /b 0

:fail
pause
exit /b 1
