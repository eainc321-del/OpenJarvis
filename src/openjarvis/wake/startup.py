"""Start the listener when the person logs in (no admin rights needed)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ENTRY = "Alfred listener"


def _pythonw() -> str:
    exe = Path(sys.executable)
    if os.name == "nt":
        windowless = exe.with_name("pythonw.exe")
        if windowless.exists():
            return str(windowless)
    return str(exe)


def startup_file() -> Path:
    if os.name == "nt":
        appdata = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return (
            appdata
            / "Microsoft"
            / "Windows"
            / "Start Menu"
            / "Programs"
            / "Startup"
            / f"{ENTRY}.vbs"
        )
    if sys.platform == "darwin":
        return Path.home() / "Library" / "LaunchAgents" / "com.openjarvis.wake.plist"
    return Path.home() / ".config" / "autostart" / "openjarvis-wake.desktop"


def _system() -> str:
    if os.name == "nt":
        return "windows"
    return "mac" if sys.platform == "darwin" else "linux"


def startup_contents(home: str = "", system: str = "") -> str:
    system = system or _system()
    python = _pythonw()
    home = home or os.environ.get("OPENJARVIS_HOME", "")
    if system == "windows":
        env = (
            f'sh.Environment("Process")("OPENJARVIS_HOME") = "{home}"\n' if home else ""
        )
        # A .vbs runs a program with no console window at all.
        return (
            'Set sh = CreateObject("WScript.Shell")\n'
            + env
            + f'sh.Run """{python}"" -m openjarvis.wake", 0, False\n'
        )
    if system == "mac":
        env = (
            f"<key>EnvironmentVariables</key><dict><key>OPENJARVIS_HOME</key><string>{home}</string></dict>"
            if home
            else ""
        )
        return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>com.openjarvis.wake</string>
<key>ProgramArguments</key><array><string>{python}</string><string>-m</string>
<string>openjarvis.wake</string></array>
{env}<key>RunAtLoad</key><true/>
</dict></plist>
"""
    env = f"env OPENJARVIS_HOME={home} " if home else ""
    return (
        f"[Desktop Entry]\nType=Application\nName={ENTRY}\n"
        f"Exec={env}{python} -m openjarvis.wake\nX-GNOME-Autostart-enabled=true\n"
    )


def install() -> Path:
    path = startup_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(startup_contents(), encoding="utf-8")
    return path


def uninstall() -> bool:
    path = startup_file()
    if path.exists():
        path.unlink()
        return True
    return False
