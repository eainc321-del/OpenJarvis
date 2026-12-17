#!/usr/bin/env bash
# Builds dist/Alfred-Windows.zip: the app with its screens already built, plus
# "Install Alfred.cmd" at the top so a family member can download, extract
# and double-click. Run from the repository root on a committed tree.
set -euo pipefail

root="$(git rev-parse --show-toplevel)"
cd "$root"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

echo "Building the screens (analytics locked off)..."
(cd frontend && VITE_OPENJARVIS_DISABLE_ANALYTICS=1 npm run build >/dev/null)
git checkout -- frontend/tsconfig.tsbuildinfo 2>/dev/null || true

echo "Packing $(git rev-parse --short HEAD)..."
git archive --format=tar --prefix=Alfred/ HEAD | tar -x -C "$work"
mkdir -p "$work/Alfred/src/openjarvis/server"
cp -r src/openjarvis/server/static "$work/Alfred/src/openjarvis/server/static"

crlf() { sed 's/$/\r/'; }
cat <<'EOF' | crlf > "$work/Alfred/Install Alfred.cmd"
@echo off
rem Double-click to install or update Alfred for this Windows account.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\windows\install-alfred.ps1" %*
echo.
pause
EOF
cat <<'EOF' | crlf > "$work/Alfred/Uninstall Alfred.cmd"
@echo off
rem Double-click to remove Alfred (your settings and chats are kept).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\windows\uninstall-alfred.ps1" %*
echo.
pause
EOF
cat <<'EOF' | crlf > "$work/Alfred/READ ME FIRST.txt"
ALFRED - your own private AI assistant (Windows 10 or 11)

To install:
  1. Double-click "Install Alfred.cmd" in this folder.
     If Windows says "Windows protected your PC", click "More info", then "Run anyway".
  2. Wait. The first install takes 10 to 30 minutes and downloads about 2 GB.
  3. Alfred opens by itself when it's done. Type your name when it asks.

Then say "Hey Alfred" any time, or double-click the Alfred icon on your desktop.

Everything stays on your own computer: your chats, settings and keys are
yours only. Optional extras (set them in Alfred under Assistant):
  - an ElevenLabs API key for the Butler voice
  - an Anthropic API key for smarter answers (the installer asks for it)

Full guide: scripts\windows\README.md
To remove it: double-click "Uninstall Alfred.cmd".
EOF

mkdir -p dist
rm -f dist/Alfred-Windows.zip
(cd "$work" && zip -qr -X "$root/dist/Alfred-Windows.zip" Alfred)
ls -lh dist/Alfred-Windows.zip
