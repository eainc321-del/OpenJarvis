@echo off
rem Double-click to remove Alfred (your settings and chats are kept).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0uninstall-alfred.ps1" %*
echo.
pause
