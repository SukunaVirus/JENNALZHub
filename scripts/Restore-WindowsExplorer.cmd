@echo off
setlocal
set "RESTORE=%~dp0Restore-ShellMode.ps1"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%RESTORE%"
echo.
echo If the restore completed, sign out and sign back in.
pause
