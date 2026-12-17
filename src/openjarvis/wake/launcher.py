"""Start the assistant if needed, then bring it to the front in talk mode."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

DEFAULT_URL = "http://127.0.0.1:8000"


def server_url() -> str:
    return os.environ.get("OPENJARVIS_WAKE_URL", DEFAULT_URL).rstrip("/")


def _request(
    path: str, method: str = "GET", body: Optional[dict] = None, timeout: float = 3.0
):
    """JSON request to the local server; None when it isn't reachable."""
    headers = {"Content-Type": "application/json"}
    key = os.environ.get("OPENJARVIS_API_KEY", "")
    if key:
        headers["Authorization"] = f"Bearer {key}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        server_url() + path, data=data, method=method, headers=headers
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            raw = res.read()
            return json.loads(raw) if raw else {}
    except (urllib.error.URLError, OSError, ValueError):
        return None


def server_running() -> bool:
    return _request("/health", timeout=1.5) is not None


def start_server(wait: float = 90.0) -> bool:
    """Start the server in the background (no window) and wait until it answers."""
    if server_running():
        return True
    python = Path(sys.executable)
    if os.name == "nt" and python.name.lower() == "pythonw.exe":
        console = python.with_name("python.exe")
        python = console if console.exists() else python
    env = {
        **os.environ,
        "OPENJARVIS_DISABLE_ANALYTICS": os.environ.get(
            "OPENJARVIS_DISABLE_ANALYTICS", "1"
        ),
    }
    log_dir = _log_dir()
    log = open(log_dir / "server.log", "ab")  # noqa: SIM115 - handed to the child process
    kwargs: dict = {
        "stdout": log,
        "stderr": log,
        "stdin": subprocess.DEVNULL,
        "env": env,
    }
    if os.name == "nt":
        kwargs["creationflags"] = (
            0x08000000 | 0x00000200
        )  # CREATE_NO_WINDOW | NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    logger.info("Starting the assistant's server")
    subprocess.Popen([str(python), "-m", "openjarvis.cli", "serve"], **kwargs)
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if server_running():
            return True
        time.sleep(1.0)
    return False


def _log_dir() -> Path:
    from openjarvis.core.paths import get_config_dir

    path = get_config_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def settings() -> dict:
    """Wake settings from the server, or straight from the settings file."""
    state = _request("/v1/personal/wake/state", timeout=1.5)
    if state is not None:
        return state
    from openjarvis.personal.store import PersonalStore

    s = PersonalStore().get_settings()
    return {
        "enabled": s.voice.wake_word,
        "sensitivity": s.voice.wake_sensitivity,
        "busy": False,
        "assistant_name": s.personality.assistant_name,
        "listeners": 0,
    }


def heartbeat() -> None:
    _request("/v1/personal/wake/heartbeat", "POST", {}, timeout=1.5)


def wake_up(name: str = "Alfred") -> None:
    """Tell an open window to start talking, or open one."""
    if not start_server():
        logger.error("The assistant's server didn't start; see the server log")
        return
    result = _request("/v1/personal/wake/trigger", "POST", {}, timeout=3.0) or {}
    if result.get("delivered", 0) > 0:
        if not focus_window(name):
            logger.info("Couldn't bring the window to the front")
        return
    open_app(f"{server_url()}/chat?talk=1&greet=1")


def open_home(name: str = "Alfred") -> bool:
    """The desktop shortcut: start the server if needed and show the app."""
    if not start_server():
        logger.error("The assistant's server didn't start; see the server log")
        return False
    state = _request("/v1/personal/wake/state", timeout=3.0) or {}
    if state.get("windows", 0) > 0 and focus_window(name):
        return True
    open_app(f"{server_url()}/")
    return True


def open_app(url: str) -> None:
    """Open the assistant as a full-screen app window (Edge or Chrome), else a tab."""
    browser = find_browser()
    if browser:
        try:
            subprocess.Popen(
                [
                    browser,
                    f"--app={url}",
                    "--start-fullscreen",
                    "--autoplay-policy=no-user-gesture-required",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return
        except OSError:
            logger.debug("Couldn't start %s", browser, exc_info=True)
    webbrowser.open(url)


def find_browser() -> Optional[str]:
    """Edge or Chrome, which can open a page as a window of its own."""
    if os.name == "nt":
        roots = [
            os.environ.get(v, "")
            for v in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")
        ]
        for root in filter(None, roots):
            for rel in (
                r"Microsoft\Edge\Application\msedge.exe",
                r"Google\Chrome\Application\chrome.exe",
            ):
                path = Path(root) / rel
                if path.exists():
                    return str(path)
        return None
    if sys.platform == "darwin":
        for app in ("Google Chrome", "Microsoft Edge"):
            path = Path(f"/Applications/{app}.app/Contents/MacOS/{app}")
            if path.exists():
                return str(path)
        return None
    for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
        found = shutil.which(name)
        if found:
            return found
    return None


def focus_window(name: str) -> bool:
    """Bring the assistant's window to the front (Windows only)."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        found: list[int] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def each(hwnd, _):
            if user32.IsWindowVisible(hwnd):
                length = user32.GetWindowTextLengthW(hwnd)
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                if buf.value.startswith(name):
                    found.append(hwnd)
            return True

        user32.EnumWindows(each, 0)
        if not found:
            return False
        hwnd = found[0]
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        # Windows only lets the foreground app hand over focus; a simulated
        # Alt key press is the usual, harmless way to be allowed to.
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, 2, 0)
        return bool(user32.SetForegroundWindow(hwnd))
    except Exception:
        logger.debug("Couldn't focus the window", exc_info=True)
        return False
