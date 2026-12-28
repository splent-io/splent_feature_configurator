@echo off
rem Creates an account that administers __PRODUCT__, which has to be running.
setlocal
echo.
set /p "EMAIL=  Your email: "
docker exec -it __PRODUCT___web_deploy splent feature:auth create-user "%EMAIL%" --role admin
echo.
pause
