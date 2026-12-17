"""Run the wake-word listener: ``python -m openjarvis.wake``.

Options:
  --install     start the listener automatically when you log in
  --uninstall   stop starting it at login
  --no-tray     run in this terminal without a tray icon
  --test        print the detector's score as you speak (to check the mic)
  --open        start the assistant if needed and open its window (for a shortcut)
"""

from __future__ import annotations

import argparse
import logging
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m openjarvis.wake", description="“Hey Alfred” listener"
    )
    parser.add_argument("--install", action="store_true", help="start when you log in")
    parser.add_argument(
        "--uninstall", action="store_true", help="stop starting at login"
    )
    parser.add_argument("--no-tray", action="store_true", help="no tray icon")
    parser.add_argument(
        "--test", action="store_true", help="show live scores; doesn't open anything"
    )
    parser.add_argument(
        "--open", action="store_true", help="open the assistant's window and exit"
    )
    args = parser.parse_args(argv)

    from openjarvis.wake import startup

    if args.install:
        print(f"Will start at login: {startup.install()}")
        return 0
    if args.uninstall:
        print(
            "Removed from login items."
            if startup.uninstall()
            else "It wasn't set to start at login."
        )
        return 0

    from openjarvis.wake.launcher import _log_dir, open_home, settings

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.FileHandler(_log_dir() / "wake.log", encoding="utf-8")]
        + ([logging.StreamHandler()] if sys.stderr else []),
    )

    if args.open:
        return 0 if open_home(settings().get("assistant_name") or "Alfred") else 1

    from openjarvis.wake.service import WakeService

    if args.test:
        return _test()

    service = WakeService()
    if args.no_tray:
        try:
            service.run()
        except KeyboardInterrupt:
            pass
        return 0
    try:
        from openjarvis.wake.tray import run_with_tray

        run_with_tray(service)
    except ImportError:
        logging.getLogger(__name__).warning(
            "Tray icon unavailable (pystray not installed); running without it"
        )
        service.run()
    return 0


def _test() -> int:
    """Show the score live so the person can see it react to "Hey Alfred"."""
    from openjarvis.wake.service import WakeService

    woke = []
    service = WakeService(on_wake=lambda: woke.append(1), chime=True)
    service.refresh_settings = lambda force=False: None  # type: ignore[method-assign]
    original = service.process

    def process(chunk):  # noqa: ANN001
        hit = original(chunk)
        score = service.state.last_score
        bar = "#" * int(score * 40)
        print(
            f"\r{score:4.2f} {bar:<40} {'  WAKE!' if hit else '       '}",
            end="",
            flush=True,
        )
        return hit

    service.process = process  # type: ignore[method-assign]
    print("Say “Hey Alfred”. Press Ctrl+C to stop.")
    try:
        service.run()
    except KeyboardInterrupt:
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
