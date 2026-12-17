@echo off
rem Double-click to install or update Alfred for this Windows account.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-alfred.ps1" %*
echo.
pause
