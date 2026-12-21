@echo off
rem Sets up everything the assistant needs (Python, Path of Building). See setup.ps1.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0system\setup.ps1" %*
pause
