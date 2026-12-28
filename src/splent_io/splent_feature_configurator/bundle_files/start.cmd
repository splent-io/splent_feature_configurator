@echo off
rem Starts __PRODUCT__. Builds it first when it is not built yet.
setlocal
cd /d "%~dp0"

docker info >nul 2>&1
if errorlevel 1 (
    echo.
    echo   Docker is not running.
    echo   Open Docker Desktop, wait until it says it is running, and try again.
    echo   If you do not have it: https://docs.docker.com/get-docker/
    goto failed
)

docker run --rm -v "%cd%:/out" python:3.13-trixie bash /out/setup/setup.sh
if %errorlevel% equ 3 goto failed
if errorlevel 1 (
    echo.
    echo   __PRODUCT__ could not be built. The reason is in the lines above.
    echo   Check your internet connection and run this again: nothing is half done.
    goto failed
)

echo.
echo   [2/3] Preparing its image. The first time takes several minutes.
echo.
cd product\deploy
docker compose build
if errorlevel 1 (
    echo.
    echo   The image could not be built. The reason is in the lines above.
    goto failed
)

echo.
echo   [3/3] Starting __PRODUCT__.
echo.
docker compose up -d --wait
if errorlevel 1 (
    docker compose logs --tail 15 __PRODUCT___web_deploy
    echo.
    echo   __PRODUCT__ did not start.
    echo.
    echo   If the lines above say that a port or an address is already in use,
    echo   another program has it. Open this file with a text editor:
    echo       product\deploy\.env
    echo   Add this line at the end, save it, and start again:
    echo       SPLENT_WEB_PORT=8080
    goto failed
)

set "PORT="
for /f "tokens=2 delims=:" %%p in ('docker compose port __PRODUCT___web_deploy 5000') do set "PORT=%%p"
echo.
echo   __PRODUCT__ is running at http://localhost:%PORT%
echo.
if defined SPLENT_NO_BROWSER exit /b 0
start "" "http://localhost:%PORT%"
pause
exit /b 0

:failed
echo.
if not defined SPLENT_NO_BROWSER pause
exit /b 1
