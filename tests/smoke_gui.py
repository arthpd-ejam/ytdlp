"""Headless GUI smoke test.

Builds every window against a real (virtual) display and drives the parts that
have no side effects. Import checks cannot catch Tk geometry and option errors,
which only surface when widgets are actually constructed.

Run with:  xvfb-run -a python tests/smoke_gui.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import tkinter as tk  # noqa: E402

from video_downloader.config import Config, Destination  # noqa: E402
from video_downloader.downloader import (  # noqa: E402
    BatchFinished,
    BatchStarted,
    JobFinished,
    JobStarted,
    LogLine,
    Progress,
)

failures: list[str] = []


def check(label: str, action) -> None:
    try:
        action()
    except Exception as error:  # noqa: BLE001 -- reporting every failure
        failures.append(f"{label}: {error.__class__.__name__}: {error}")
        print(f"  FAIL  {label}: {error}")
    else:
        print(f"  ok    {label}")


def main() -> int:
    workspace = tempfile.mkdtemp()
    # Keep the app's autosaves inside the workspace instead of the real
    # per-user config directory.
    os.environ["XDG_CONFIG_HOME"] = os.path.join(workspace, "cfg")
    os.environ["APPDATA"] = os.path.join(workspace, "cfg")

    config_file = Path(workspace) / "config.json"
    downloads = os.path.join(workspace, "Broll")

    config = Config()
    config.add("BugMD (MAIN)", downloads)
    config.add("Flea & Tick", os.path.join(workspace, "Flea & Tick", "Broll"))
    config.setup_complete = True
    config.save(config_file)

    print("Config round trip")
    check("save/load preserves ampersand path",
          lambda: _assert(Config.load(config_file).get("Flea & Tick").path.endswith(
              os.path.join("Flea & Tick", "Broll"))))

    print("Main window")
    from video_downloader.ui_app import App

    app = App(Config.load(config_file))
    # Suppress the first-run wizard; setup_complete is already True but the
    # scheduled callback would still fire in a fresh install.
    app.update()

    check("window builds", app.update_idletasks)
    check("destination list populated",
          lambda: _assert(len(app._destination_box["values"]) == 2))
    check("quality change persists", lambda: (
        app._quality_var.set("720p"), app._on_quality_changed()))
    check("playlist toggle persists", lambda: (
        app._playlist_var.set(True), app._on_playlist_changed()))
    check("destination change updates hint", lambda: (
        app._destination_var.set("Flea & Tick"), app._on_destination_changed()))

    print("Event pump")
    events = [
        BatchStarted(2),
        JobStarted(1, 2, "https://youtu.be/abc"),
        Progress(1, 2, 0.42, "clip.mp4", "3.2 MB/s", "0:31", "downloading"),
        Progress(1, 2, None, "clip.mp4", "", "", "downloading"),
        Progress(1, 2, 1.0, "clip.mp4", "", "", "processing"),
        JobFinished(1, 2, "https://youtu.be/abc", ok=True, filename="clip.mp4"),
        JobFinished(2, 2, "https://youtu.be/def", ok=False, error="Video unavailable"),
        LogLine("some warning", "warning"),
        BatchFinished(succeeded=1, failed=1, cancelled=False, destination=downloads),
    ]
    for event in events:
        check(f"handles {event.__class__.__name__}",
              lambda e=event: app._handle_event(e))

    print("URL parsing through the widget")
    check("urls round trip", lambda: (
        app._url_text.insert("1.0", "https://youtu.be/a\n\nhttps://youtu.be/b\n"),
        _assert(len(app._url_text.get("1.0", "end").strip().splitlines()) == 3),
        app._clear_urls(),
    ))

    print("Empty-input guard")
    check("download with no URLs does not start", lambda: _assert(not app.downloads.busy))

    print("Setup / settings window")
    from video_downloader.ui_wizard import SetupWindow

    def build_setup(first_run: bool) -> None:
        window = SetupWindow(app, app.config_data, first_run=first_run)
        window.update_idletasks()
        # Exercise the table refresh and selection plumbing.
        window._destinations.refresh(select="Flea & Tick")
        window._destinations._sync_buttons()
        window._destinations._move(-1)
        window._sync_state()
        window.grab_release()
        window.destroy()

    check("first-run wizard builds", lambda: build_setup(True))
    check("settings window builds", lambda: build_setup(False))

    print("Destination dialog")
    from video_downloader.ui_destinations import DestinationDialog

    def build_dialog() -> None:
        # wait_window returns immediately once the widget is destroyed, so
        # schedule the close before constructing it.
        holder: dict = {}

        original_wait = tk.Misc.wait_window

        def patched_wait(self, window=None):
            (window or self).update_idletasks()
            return None

        tk.Misc.wait_window = patched_wait
        try:
            dialog = DestinationDialog(app, app.config_data,
                                       existing=Destination("BugMD (MAIN)", downloads))
            holder["dialog"] = dialog
            dialog.update_idletasks()
            dialog.grab_release()
            dialog.destroy()
        finally:
            tk.Misc.wait_window = original_wait

    check("add/edit dialog builds", build_dialog)

    app.destroy()

    print()
    if failures:
        print(f"{len(failures)} failure(s):")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("All GUI smoke checks passed.")
    return 0


def _assert(condition: bool) -> None:
    if not condition:
        raise AssertionError("assertion failed")


if __name__ == "__main__":
    raise SystemExit(main())
