# Installs Alfred (this OpenJarvis fork) for the person who runs it, on Windows 10/11.
#
#   - copies the app to %LOCALAPPDATA%\Alfred\app (no admin rights needed)
#   - installs uv and (optionally) Ollama with winget if missing; Node.js too,
#     but only when the app's screens aren't already built (the shared zip
#     from the Releases page comes with them built)
#   - installs the Python packages, and builds the screens if needed
#   - starts the "Hey Alfred" listener now and every time you log in
#   - puts an "Alfred" shortcut on the desktop
#
# Run it by double-clicking "Install Alfred.cmd" in the same folder.
# Running it again updates the app and keeps your settings and chats,
# which live in %USERPROFILE%\.openjarvis.

param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA "Alfred"),
    [string]$Model = "qwen3.5:2b",
    [switch]$NoOllama,
    [switch]$NoWakeWord
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # makes downloads much faster in PS 5.1

function Step($text) { Write-Host ""; Write-Host "==> $text" -ForegroundColor Cyan }
function Note($text) { Write-Host "    $text" -ForegroundColor DarkGray }
function Warn($text) { Write-Host "    $text" -ForegroundColor Yellow }

function Refresh-Path {
    $machine = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $user = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = "$machine;$user;$env:USERPROFILE\.local\bin"
}

function Have($command) { return [bool](Get-Command $command -ErrorAction SilentlyContinue) }

function Winget-Install($id, $name) {
    if (-not (Have "winget")) {
        throw "$name is needed, and winget (App Installer) isn't available to install it. Install $name yourself, then run this again."
    }
    Note "Installing $name..."
    winget install -e --id $id --silent --accept-source-agreements --accept-package-agreements | Out-Host
    Refresh-Path
}

function Run($what, [scriptblock]$block) {
    & $block
    if ($LASTEXITCODE -ne 0) { throw "$what failed (exit code $LASTEXITCODE). Scroll up for the reason." }
}

$source = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
if (-not (Test-Path (Join-Path $source "pyproject.toml"))) {
    throw "Run this from inside the downloaded Alfred folder (scripts\windows)."
}
$app = Join-Path $InstallDir "app"
$prebuilt = Test-Path (Join-Path $source "src\openjarvis\server\static\index.html")

Write-Host ""
Write-Host "  Installing Alfred" -ForegroundColor White
Write-Host "  App folder:      $app"
Write-Host "  Your data stays: $env:USERPROFILE\.openjarvis"

# 1. Tools --------------------------------------------------------------------
Step "Checking tools"
Refresh-Path
if (-not (Have "uv")) {
    Note "Installing uv (Python manager)..."
    powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex" | Out-Host
    Refresh-Path
    if (-not (Have "uv")) { throw "uv didn't install. Open a new PowerShell window and run this again." }
}
Note "uv ok"
if (-not $prebuilt) {
    if (-not (Have "node")) { Winget-Install "OpenJS.NodeJS.LTS" "Node.js" }
    if (-not (Have "node")) { throw "Node.js didn't install. Restart the computer and run this again." }
    Note "Node.js ok"
}
if (-not $NoOllama -and -not (Have "ollama")) {
    try { Winget-Install "Ollama.Ollama" "Ollama (free local AI)" } catch { Warn "Couldn't install Ollama: $_" }
}

# 2. Copy the app --------------------------------------------------------------
Step "Copying the app"
if ($source -ne $app) {
    New-Item -ItemType Directory -Force -Path $app | Out-Null
    # /MIR keeps the copy identical; the excluded folders are left alone in both places.
    robocopy $source $app /MIR /XD .git .venv node_modules voice-samples /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "Copying the app failed (robocopy code $LASTEXITCODE)." }
    $global:LASTEXITCODE = 0
}
Set-Location $app

# 3. Python packages -------------------------------------------------------------
Step "Installing the app (first time: several minutes, about 2 GB)"
$extras = @("--extra", "server", "--extra", "speech", "--extra", "voice", "--extra", "inference-cloud", "--extra", "alfred")
if (-not $NoWakeWord) { $extras += @("--extra", "wake") }
Run "Installing the Python packages" { uv sync --python 3.12 @extras }
$python = Join-Path $app ".venv\Scripts\python.exe"
$pythonw = Join-Path $app ".venv\Scripts\pythonw.exe"

Step "Downloading speech models (about 300 MB)"
$fetch = "import faster_whisper as fw; [fw.WhisperModel(m, device='cpu', compute_type='int8') for m in ('base', 'base.en')]"
& $python -c $fetch
if ($LASTEXITCODE -ne 0) { Warn "Couldn't download them now; Alfred will fetch them the first time it listens." }

# 4. Screens ---------------------------------------------------------------------
if ($prebuilt) {
    Note "The app's screens came ready-built."
} else {
    Step "Building the screens"
    Push-Location (Join-Path $app "frontend")
    Run "Installing the screen packages" { npx -y npm@11 ci --no-audit --no-fund }
    Run "Building the screens" { npm run build }
    Pop-Location
}

# 5. AI model ---------------------------------------------------------------------
if (-not $NoOllama -and (Have "ollama")) {
    Step "Downloading the free local AI model ($Model)"
    Note "This is a one-time download. You can pick a different model in the app later."
    try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 http://127.0.0.1:11434 | Out-Null }
    catch { Start-Process -FilePath "ollama" -ArgumentList "serve" -WindowStyle Hidden; Start-Sleep -Seconds 5 }
    ollama pull $Model | Out-Host
    if ($LASTEXITCODE -ne 0) { Warn "The model download didn't finish. Open Ollama, then run: ollama pull $Model" }
}

Step "Optional: Claude for smarter answers"
$current = [Environment]::GetEnvironmentVariable("ANTHROPIC_API_KEY", "User")
if ($current) {
    Note "An Anthropic API key is already saved for your account."
} else {
    $secure = Read-Host "    Paste an Anthropic API key, or just press Enter to skip" -AsSecureString
    $key = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
    if ($key) {
        [Environment]::SetEnvironmentVariable("ANTHROPIC_API_KEY", $key.Trim(), "User")
        $env:ANTHROPIC_API_KEY = $key.Trim()
        Note "Saved for your Windows account."
    } else {
        Note "Skipped. Alfred will use the free local model."
    }
}

# 6. Shortcut and listener ---------------------------------------------------------
Step "Adding the Alfred shortcut to your desktop"
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "Alfred.lnk"))
$link.TargetPath = $pythonw
$link.Arguments = "-m openjarvis.wake --open"
$link.WorkingDirectory = $app
$link.Description = "Open Alfred"
$icon = Join-Path $app "frontend\public\favicon.ico"
if (Test-Path $icon) { $link.IconLocation = $icon }
$link.Save()

if (-not $NoWakeWord) {
    Step "Starting the 'Hey Alfred' listener"
    Run "Adding the listener to startup" { & $python -m openjarvis.wake --install }
    Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -like "*openjarvis.wake*" -and $_.CommandLine -notlike "*--open*" } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Process -FilePath $pythonw -ArgumentList "-m", "openjarvis.wake" -WorkingDirectory $app
    Note "Look for the round icon by the clock (you may need to click the ^ arrow)."
}

Step "Opening Alfred"
Start-Process -FilePath $pythonw -ArgumentList "-m", "openjarvis.wake", "--open" -WorkingDirectory $app

Write-Host ""
Write-Host "  Done." -ForegroundColor Green
Write-Host "  - The first start takes a minute or two while speech models download."
Write-Host "  - Type your name when it asks, then go to Assistant > Voice to add your ElevenLabs key."
if (-not $NoWakeWord) {
    Write-Host "  - Say 'Hey Alfred' any time. Windows will ask once to allow the microphone."
}
Write-Host "  - To uninstall: run 'Uninstall Alfred.cmd' in this folder."
Write-Host ""
