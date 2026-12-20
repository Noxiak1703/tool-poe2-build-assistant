@echo off
rem Restarts the PoE2 Build Assistant: stops the server on port 8766 (only if it is this
rem tool's Python) and starts it again with start.cmd. Use it after an update.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$c = Get-NetTCPConnection -LocalPort 8766 -State Listen -ErrorAction SilentlyContinue;" ^
  "foreach ($id in @($c | Select-Object -ExpandProperty OwningProcess -Unique)) {" ^
  "  $p = Get-CimInstance Win32_Process -Filter \"ProcessId=$id\";" ^
  "  if ($p -and $p.Name -match '^pythonw?\.exe$' -and $p.CommandLine -match 'poe2_assistant') {" ^
  "    Write-Host ('Stopping the assistant (process ' + $id + ')');" ^
  "    Stop-Process -Id $id -Force;" ^
  "    $parent = Get-CimInstance Win32_Process -Filter \"ProcessId=$($p.ParentProcessId)\";" ^
  "    if ($parent -and $parent.Name -eq 'cmd.exe' -and $parent.CommandLine -match 'start\.cmd') { Stop-Process -Id $parent.ProcessId -Force }" ^
  "  } elseif ($p) { Write-Host ('Port 8766 is used by ' + $p.Name + ', not by the assistant. Not stopped.'); exit 1 }" ^
  "}" ^
  "for ($i = 0; $i -lt 20 -and (Get-NetTCPConnection -LocalPort 8766 -State Listen -ErrorAction SilentlyContinue); $i++) { Start-Sleep -Milliseconds 250 }"
if errorlevel 1 (
  pause
  exit /b 1
)
rem In its own window, so the server keeps running when this was started without a console
rem (e.g. from a script or a scheduled task) or when this window closes
echo Starting the assistant in a new window.
start "PoE2 Build Assistant" "%~dp0start.cmd"
