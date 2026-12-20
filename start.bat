@echo off
REM Double-click to start Bill Decoder. Or run: start.bat batch / start.bat zip
cd /d "%~dp0"
where python >nul 2>nul
if %errorlevel%==0 (
    python run.py %*
) else (
    py -3 run.py %*
)
pause
