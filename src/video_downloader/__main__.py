"""Entry point for the Video Downloader GUI."""

from __future__ import annotations

import io
import logging
import sys
from logging.handlers import RotatingFileHandler

from .config import Config, config_dir


def _guard_std_streams() -> None:
    """Give stdout/stderr somewhere to go.

    A PyInstaller --windowed build has no console, so sys.stdout is None and
    any stray write inside a dependency raises AttributeError.
    """
    if sys.stdout is None:
        sys.stdout = io.StringIO()
    if sys.stderr is None:
        sys.stderr = io.StringIO()


def _setup_logging() -> None:
    """Log to a rotating file -- the only diagnostics a windowed .exe has."""
    try:
        directory = config_dir()
        directory.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            directory / "video-downloader.log",
            maxBytes=512 * 1024,
            backupCount=2,
            encoding="utf-8",
        )
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
        )
        root = logging.getLogger()
        root.setLevel(logging.INFO)
        root.addHandler(handler)
    except OSError:
        pass  # never let logging setup stop the app from opening


def main() -> int:
    _guard_std_streams()
    _setup_logging()
    log = logging.getLogger("video_downloader")

    try:
        import tkinter  # noqa: F401  -- availability check
    except ImportError:
        print("This application requires Python with tkinter installed.", file=sys.stderr)
        return 1

    from .ui_app import App

    config = Config.load()

    try:
        app = App(config)
    except Exception:
        log.exception("Failed to start the application")
        raise

    try:
        app.mainloop()
    except Exception:
        log.exception("Unhandled error in the main loop")
        raise

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
