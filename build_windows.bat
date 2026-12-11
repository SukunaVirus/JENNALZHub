@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\build_windows.ps1" %*
if errorlevel 1 (
  echo.
  echo JENNALZHub build failed. Read the error above.
  pause
  exit /b 1
)
echo.
echo JENNALZHub build completed. Open the artifacts folder.
pause
