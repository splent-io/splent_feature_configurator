@echo off
rem Stops __PRODUCT__. Its data stays, and start brings it back as it was.
setlocal
cd /d "%~dp0"
if not exist product\deploy\docker-compose.yml (
    echo   __PRODUCT__ is not built yet, so there is nothing to stop.
    goto end
)
cd product\deploy
docker compose stop
echo.
echo   __PRODUCT__ is stopped. Its data is kept.
:end
echo.
if not defined SPLENT_NO_BROWSER pause
