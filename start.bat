@echo off
rem Windows: starts the player and opens it in the browser.
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
where py >nul 2>nul && (py -3 server.py --open & goto end)
python server.py --open
if errorlevel 1 echo Python 3 is required: https://www.python.org/downloads/
:end
pause
