@echo off
rem Starts the PoE2 Build Assistant and opens it in the browser.
cd /d "%~dp0"
if not exist python\python.exe (
  echo Run setup.cmd first.
  pause
  exit /b 1
)
start "" cmd /c "timeout /t 4 /nobreak >nul & start http://127.0.0.1:8766"
python\python.exe -m poe2_assistant --serve
pause
