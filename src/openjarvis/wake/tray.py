"""A small tray icon (by the clock) to pause the listener or open the assistant."""

from __future__ import annotations

import logging
import threading

from openjarvis.wake import launcher
from openjarvis.wake.service import WakeService

logger = logging.getLogger(__name__)


def icon_image(listening: bool = True):
    """The tray icon: an ice-blue ring with a dot, dimmed while paused."""
    from PIL import Image, ImageDraw

    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    colour = (128, 220, 232, 255) if listening else (110, 125, 135, 255)
    d.ellipse((6, 6, size - 6, size - 6), outline=colour, width=6)
    d.ellipse((24, 24, size - 24, size - 24), fill=colour)
    return img


def run_with_tray(service: WakeService) -> None:
    """Run the listener in the background and the tray icon in this thread."""
    import pystray

    worker = threading.Thread(target=service.run, name="wake-listener", daemon=True)
    worker.start()

    def toggle(icon, _item):  # noqa: ANN001
        service.state.paused = not service.state.paused
        icon.icon = icon_image(not service.state.paused)
        icon.title = f"{service.state.name}: {service.state.status()}"

    def open_now(_icon, _item):  # noqa: ANN001
        threading.Thread(
            target=launcher.wake_up, args=(service.state.name,), daemon=True
        ).start()

    def quit_(icon, _item):  # noqa: ANN001
        service.stop()
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem(lambda _i: service.state.status(), None, enabled=False),
        pystray.MenuItem(
            lambda _i: f"Open {service.state.name}", open_now, default=True
        ),
        pystray.MenuItem(
            lambda _i: (
                "Resume listening" if service.state.paused else "Pause listening"
            ),
            toggle,
        ),
        pystray.MenuItem("Quit", quit_),
    )
    icon = pystray.Icon(
        "alfred-wake", icon_image(), f"{service.state.name}: listening", menu
    )
    icon.run()
