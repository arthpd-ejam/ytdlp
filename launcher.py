"""PyInstaller entry point.

PyInstaller executes the entry script as the top-level ``__main__`` module
rather than as a member of its package, so relative imports inside it fail
with "attempted relative import with no known parent package". This launcher
therefore imports the package absolutely and hands off to it.

Running ``python -m video_downloader`` directly still works and does not go
through this file.
"""

import os
import sys

if not getattr(sys, "frozen", False):
    # Running from a source checkout: make src/ importable.
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from video_downloader.__main__ import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
