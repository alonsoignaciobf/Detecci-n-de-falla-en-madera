@echo off
cd /d "%~dp0"
where python >nul 2>nul
if %errorlevel%==0 (python informe.py %*) else (py informe.py %*)
echo.
pause
