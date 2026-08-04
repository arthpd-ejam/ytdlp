"""Interactive ffmpeg setup, shared by the wizard and the Settings dialog."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .config import Config
from .ffmpeg_tools import FfmpegError, download_ffmpeg, find_ffmpeg

FFMPEG_EXPLANATION = (
    "ffmpeg is what stitches the high-quality video and audio streams back "
    "into a single MP4. Without it, downloads are capped at whatever quality "
    "YouTube offers as one combined file (usually 720p)."
)


class _ProgressDialog(tk.Toplevel):
    """Modal progress window for the ffmpeg download."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent)
        self.title("Setting up ffmpeg")
        self.resizable(False, False)
        self.transient(parent.winfo_toplevel())
        self.protocol("WM_DELETE_WINDOW", self.request_cancel)

        self.cancelled = threading.Event()

        body = ttk.Frame(self, padding=16)
        body.grid(row=0, column=0, sticky="nsew")

        ttk.Label(body, text="Downloading ffmpeg...").grid(row=0, column=0, sticky="w")
        self._status = ttk.Label(body, text="Connecting...", foreground="#666666")
        self._status.grid(row=1, column=0, sticky="w", pady=(4, 8))

        self._bar = ttk.Progressbar(body, length=360, mode="indeterminate")
        self._bar.grid(row=2, column=0, sticky="ew")
        self._bar.start(12)

        ttk.Button(body, text="Cancel", command=self.request_cancel).grid(
            row=3, column=0, sticky="e", pady=(12, 0)
        )

        self.update_idletasks()
        root = parent.winfo_toplevel()
        x = root.winfo_rootx() + (root.winfo_width() - self.winfo_width()) // 2
        y = root.winfo_rooty() + (root.winfo_height() - self.winfo_height()) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")
        self.grab_set()

    def request_cancel(self) -> None:
        self.cancelled.set()
        self._status.configure(text="Cancelling...")

    def set_progress(self, downloaded: int, total: int) -> None:
        megabytes = downloaded / (1024 * 1024)
        if total:
            if self._bar["mode"] != "determinate":
                self._bar.stop()
                self._bar.configure(mode="determinate", maximum=100)
            self._bar["value"] = downloaded * 100 / total
            self._status.configure(
                text=f"{megabytes:.1f} MB of {total / (1024 * 1024):.1f} MB"
            )
        else:
            self._status.configure(text=f"{megabytes:.1f} MB")


def install_ffmpeg(parent: tk.Misc, config: Config) -> str | None:
    """Download ffmpeg with a progress dialog. Returns its directory or None."""
    dialog = _ProgressDialog(parent)
    results: queue.Queue = queue.Queue()

    def worker() -> None:
        try:
            location = download_ffmpeg(
                progress=lambda done, total: results.put(("progress", done, total)),
                cancelled=dialog.cancelled.is_set,
            )
        except FfmpegError as error:
            results.put(("error", str(error), 0))
        except Exception as error:  # pragma: no cover -- last-resort guard
            results.put(("error", str(error), 0))
        else:
            results.put(("done", location, 0))

    threading.Thread(target=worker, daemon=True).start()

    outcome: dict = {}

    def drain() -> None:
        try:
            while True:
                kind, payload, extra = results.get_nowait()
                if kind == "progress":
                    dialog.set_progress(payload, extra)
                else:
                    outcome["kind"] = kind
                    outcome["payload"] = payload
                    dialog.destroy()
                    return
        except queue.Empty:
            pass
        dialog.after(100, drain)

    dialog.after(100, drain)
    parent.wait_window(dialog)

    kind = outcome.get("kind")
    if kind == "done":
        location = str(outcome["payload"])
        config.ffmpeg_path = location
        return location

    if kind == "error":
        message = str(outcome["payload"])
        if "cancelled" not in message.casefold():
            messagebox.showerror("ffmpeg setup failed", message, parent=parent)
    return None


def locate_ffmpeg_manually(parent: tk.Misc, config: Config) -> str | None:
    """Let the user point at an ffmpeg they already have."""
    chosen = filedialog.askdirectory(
        parent=parent,
        title="Select the folder containing ffmpeg.exe",
        mustexist=True,
    )
    if not chosen:
        return None

    located = find_ffmpeg(chosen)
    if not located:
        messagebox.showwarning(
            "Not found there",
            "That folder does not contain ffmpeg.exe and ffprobe.exe.\n\n"
            "Pick the 'bin' folder of an ffmpeg install.",
            parent=parent,
        )
        return None

    config.ffmpeg_path = located
    return located
