@echo off
cd /d "%~dp0"
where python >nul 2>nul
if %errorlevel%==0 (python iniciar.py --recalibrar) else (py iniciar.py --recalibrar)
echo.
pause
