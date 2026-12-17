# Removes Alfred's app, listener and shortcut. Keeps your data (settings, chats,
# keys) in %USERPROFILE%\.openjarvis unless you pass -RemoveData.

param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA "Alfred"),
    [switch]$RemoveData
)

$ErrorActionPreference = "Continue"
$app = Join-Path $InstallDir "app"
$python = Join-Path $app ".venv\Scripts\python.exe"

Write-Host "Stopping Alfred..."
Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe' OR Name = 'python.exe'" |
    Where-Object { $_.CommandLine -like "*openjarvis*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

if (Test-Path $python) { & $python -m openjarvis.wake --uninstall }
$startup = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Startup\Alfred listener.vbs"
Remove-Item $startup -ErrorAction SilentlyContinue
Remove-Item (Join-Path ([Environment]::GetFolderPath("Desktop")) "Alfred.lnk") -ErrorAction SilentlyContinue

Write-Host "Removing the app..."
Remove-Item -Recurse -Force $InstallDir -ErrorAction SilentlyContinue

if ($RemoveData) {
    Write-Host "Removing your data..."
    Remove-Item -Recurse -Force (Join-Path $env:USERPROFILE ".openjarvis") -ErrorAction SilentlyContinue
} else {
    Write-Host "Your settings and chats are kept in $env:USERPROFILE\.openjarvis"
}
Write-Host "Done."
