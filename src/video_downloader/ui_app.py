"""Main application window."""

from __future__ import annotations

import queue
import tkinter as tk
from tkinter import messagebox, ttk

from .config import QUALITY_CHOICES, Config, Destination
from .downloader import (
    BatchFinished,
    BatchStarted,
    DownloadManager,
    JobFinished,
    JobStarted,
    LogLine,
    Progress,
    parse_urls,
)
from .ffmpeg_tools import find_ffmpeg
from .ui_destinations import open_in_file_manager
from .ui_wizard import confirm_quit_without_setup, run_setup

APP_TITLE = "Video Downloader"
_QUALITY_LABELS = {value: label for label, value in QUALITY_CHOICES}
_QUALITY_VALUES = {label: value for label, value in QUALITY_CHOICES}


class App(tk.Tk):
    def __init__(self, config: Config) -> None:
        super().__init__()
        self.config_data = config
        self.events: queue.Queue = queue.Queue()
        self.downloads = DownloadManager(self.events)
        self._ffmpeg_dir: str | None = None
        self._last_destination_path = ""

        self.title(APP_TITLE)
        self.minsize(720, 620)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self._apply_theme()
        self._build_ui()
        self._refresh_ffmpeg()
        self._refresh_destinations()

        self.after(100, self._drain_events)

        if not self.config_data.setup_complete or not self.config_data.destinations:
            self.after(200, self._run_first_time_setup)

    # -- construction -----------------------------------------------------

    def _apply_theme(self) -> None:
        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        elif "clam" in style.theme_names():
            style.theme_use("clam")
        try:
            style.configure("Accent.TButton", font=("Segoe UI", 9, "bold"))
        except tk.TclError:  # pragma: no cover -- theme without font support
            pass

    def _build_ui(self) -> None:
        outer = ttk.Frame(self, padding=16)
        outer.grid(row=0, column=0, sticky="nsew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(6, weight=1)

        # --- URLs
        header = ttk.Frame(outer)
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text="Video URLs", font=("Segoe UI", 10, "bold")).grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(header, text="one per line", foreground="#666666").grid(
            row=0, column=1, sticky="e"
        )

        url_frame = ttk.Frame(outer)
        url_frame.grid(row=1, column=0, sticky="ew", pady=(4, 12))
        url_frame.columnconfigure(0, weight=1)
        self._url_text = tk.Text(url_frame, height=4, wrap="none", font=("Consolas", 9))
        self._url_text.grid(row=0, column=0, sticky="ew")
        url_scroll = ttk.Scrollbar(url_frame, orient="vertical", command=self._url_text.yview)
        url_scroll.grid(row=0, column=1, sticky="ns")
        self._url_text.configure(yscrollcommand=url_scroll.set)

        url_buttons = ttk.Frame(url_frame)
        url_buttons.grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Button(url_buttons, text="Paste", command=self._paste).grid(row=0, column=0)
        ttk.Button(url_buttons, text="Clear", command=self._clear_urls).grid(
            row=0, column=1, padx=(6, 0)
        )

        # --- Destination + quality
        options = ttk.Frame(outer)
        options.grid(row=2, column=0, sticky="ew", pady=(0, 12))
        options.columnconfigure(1, weight=1)

        ttk.Label(options, text="Save to").grid(row=0, column=0, sticky="w", padx=(0, 8))
        self._destination_var = tk.StringVar()
        self._destination_box = ttk.Combobox(
            options, textvariable=self._destination_var, state="readonly"
        )
        self._destination_box.grid(row=0, column=1, sticky="ew")
        self._destination_box.bind("<<ComboboxSelected>>", lambda _e: self._on_destination_changed())
        ttk.Button(options, text="Manage...", width=11, command=self._open_settings).grid(
            row=0, column=2, padx=(8, 0)
        )
        ttk.Button(options, text="Open", width=8, command=self._open_destination).grid(
            row=0, column=3, padx=(6, 0)
        )

        self._destination_hint = ttk.Label(options, text="", foreground="#666666")
        self._destination_hint.grid(row=1, column=1, columnspan=3, sticky="w", pady=(4, 0))

        ttk.Label(options, text="Quality").grid(row=2, column=0, sticky="w", padx=(0, 8), pady=(10, 0))
        self._quality_var = tk.StringVar(
            value=_QUALITY_LABELS.get(self.config_data.quality, QUALITY_CHOICES[0][0])
        )
        quality_box = ttk.Combobox(
            options,
            textvariable=self._quality_var,
            state="readonly",
            values=[label for label, _value in QUALITY_CHOICES],
            width=24,
        )
        quality_box.grid(row=2, column=1, sticky="w", pady=(10, 0))
        quality_box.bind("<<ComboboxSelected>>", lambda _e: self._on_quality_changed())

        self._playlist_var = tk.BooleanVar(value=self.config_data.download_playlists)
        ttk.Checkbutton(
            options,
            text="Download the whole playlist when a URL points at one",
            variable=self._playlist_var,
            command=self._on_playlist_changed,
        ).grid(row=3, column=1, columnspan=3, sticky="w", pady=(8, 0))

        # --- Action buttons
        actions = ttk.Frame(outer)
        actions.grid(row=3, column=0, sticky="ew", pady=(0, 12))
        self._download_button = ttk.Button(
            actions, text="Download", command=self._start_download, style="Accent.TButton"
        )
        self._download_button.grid(row=0, column=0, ipadx=18, ipady=3)
        self._cancel_button = ttk.Button(
            actions, text="Cancel", command=self._cancel_download, state="disabled"
        )
        self._cancel_button.grid(row=0, column=1, padx=(8, 0), ipady=3)

        # --- Progress
        self._progress = ttk.Progressbar(outer, mode="determinate", maximum=100)
        self._progress.grid(row=4, column=0, sticky="ew")
        self._status = ttk.Label(outer, text="Ready.", foreground="#555555")
        self._status.grid(row=5, column=0, sticky="w", pady=(6, 10))

        # --- Log
        log_frame = ttk.LabelFrame(outer, text="Activity", padding=8)
        log_frame.grid(row=6, column=0, sticky="nsew")
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)

        self._log = tk.Text(
            log_frame, height=8, wrap="word", state="disabled",
            font=("Consolas", 9), background="#fbfbfb",
        )
        self._log.grid(row=0, column=0, sticky="nsew")
        log_scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self._log.yview)
        log_scroll.grid(row=0, column=1, sticky="ns")
        self._log.configure(yscrollcommand=log_scroll.set)
        self._log.tag_configure("error", foreground="#b91c1c")
        self._log.tag_configure("warning", foreground="#b45309")
        self._log.tag_configure("success", foreground="#15803d")
        self._log.tag_configure("muted", foreground="#666666")

        # --- Status bar
        self._ffmpeg_label = ttk.Label(outer, text="", foreground="#666666")
        self._ffmpeg_label.grid(row=7, column=0, sticky="w", pady=(8, 0))

    # -- config-driven refresh -------------------------------------------

    def _refresh_ffmpeg(self) -> None:
        self._ffmpeg_dir = find_ffmpeg(self.config_data.ffmpeg_path)
        if self._ffmpeg_dir:
            self._ffmpeg_label.configure(
                text="ffmpeg ready - full quality merging enabled.", foreground="#15803d"
            )
        else:
            self._ffmpeg_label.configure(
                text="ffmpeg not found - quality is capped around 720p. "
                     "Set it up under Manage...",
                foreground="#b45309",
            )

    def _refresh_destinations(self) -> None:
        names = self.config_data.names
        self._destination_box.configure(values=names)

        current = self._destination_var.get()
        preferred = current if current in names else (self.config_data.last_destination or "")
        if preferred not in names:
            preferred = names[0] if names else ""
        self._destination_var.set(preferred)
        self._destination_box.configure(state="readonly" if names else "disabled")
        self._on_destination_changed(save=False)

    def _current_destination(self) -> Destination | None:
        name = self._destination_var.get()
        return self.config_data.get(name) if name else None

    def _on_destination_changed(self, save: bool = True) -> None:
        destination = self._current_destination()
        if destination is None:
            self._destination_hint.configure(text="No destinations yet - use Manage...")
            self._last_destination_path = ""
            return

        self._last_destination_path = destination.path
        if destination.exists:
            self._destination_hint.configure(text=destination.path, foreground="#666666")
        else:
            self._destination_hint.configure(
                text=f"{destination.path}  (will be created)", foreground="#b45309"
            )

        if save and self.config_data.last_destination != destination.name:
            self.config_data.last_destination = destination.name
            self._save_config()

    def _on_quality_changed(self) -> None:
        self.config_data.quality = _QUALITY_VALUES.get(self._quality_var.get(), "1080")
        self._save_config()

    def _on_playlist_changed(self) -> None:
        self.config_data.download_playlists = bool(self._playlist_var.get())
        self._save_config()

    def _save_config(self) -> None:
        try:
            self.config_data.save()
        except OSError as error:
            self._append_log(f"Could not save settings: {error}", "warning")

    # -- setup / settings -------------------------------------------------

    def _run_first_time_setup(self) -> None:
        updated = run_setup(self, self.config_data, first_run=True)
        if updated is None:
            if confirm_quit_without_setup(self):
                self.destroy()
            else:
                self.after(100, self._run_first_time_setup)
            return

        self.config_data = updated
        self._save_config()
        self._refresh_ffmpeg()
        self._refresh_destinations()
        self._append_log(
            f"Setup complete - {len(self.config_data.destinations)} destination(s) ready.",
            "success",
        )

    def _open_settings(self) -> None:
        updated = run_setup(self, self.config_data, first_run=False)
        if updated is None:
            return
        self.config_data = updated
        self._save_config()
        self._refresh_ffmpeg()
        self._refresh_destinations()

    def _open_destination(self) -> None:
        destination = self._current_destination()
        if destination is None:
            return
        try:
            destination.ensure_exists()
        except OSError as error:
            messagebox.showerror("Could not open folder", str(error), parent=self)
            return
        open_in_file_manager(destination.path)

    # -- URL box ----------------------------------------------------------

    def _paste(self) -> None:
        try:
            clipboard = self.clipboard_get()
        except tk.TclError:
            return
        current = self._url_text.get("1.0", "end").strip()
        prefix = (current + "\n") if current else ""
        self._url_text.delete("1.0", "end")
        self._url_text.insert("1.0", prefix + clipboard.strip())

    def _clear_urls(self) -> None:
        self._url_text.delete("1.0", "end")

    # -- downloading ------------------------------------------------------

    def _start_download(self) -> None:
        if self.downloads.busy:
            return

        urls = parse_urls(self._url_text.get("1.0", "end"))
        if not urls:
            messagebox.showinfo("Nothing to download", "Paste at least one video URL.", parent=self)
            return

        destination = self._current_destination()
        if destination is None:
            messagebox.showwarning(
                "No destination",
                "Add a destination folder first, under Manage...",
                parent=self,
            )
            return

        quality = _QUALITY_VALUES.get(self._quality_var.get(), "1080")
        self._set_running(True)
        self._progress.configure(value=0)
        self.downloads.start(
            urls=urls,
            destination=destination,
            quality=quality,
            ffmpeg_dir=self._ffmpeg_dir,
            download_playlists=bool(self._playlist_var.get()),
        )

    def _cancel_download(self) -> None:
        self.downloads.cancel()
        self._status.configure(text="Cancelling...")
        self._cancel_button.configure(state="disabled")

    def _set_running(self, running: bool) -> None:
        self._download_button.configure(state="disabled" if running else "normal")
        self._cancel_button.configure(state="normal" if running else "disabled")

    # -- event pump -------------------------------------------------------

    def _drain_events(self) -> None:
        try:
            while True:
                self._handle_event(self.events.get_nowait())
        except queue.Empty:
            pass
        self.after(100, self._drain_events)

    def _handle_event(self, event: object) -> None:
        if isinstance(event, BatchStarted):
            word = "video" if event.total == 1 else "videos"
            self._append_log(f"Starting {event.total} {word}...", "muted")

        elif isinstance(event, JobStarted):
            self._append_log(f"[{event.index}/{event.total}] {event.url}")
            self._status.configure(text=f"[{event.index}/{event.total}] Fetching...")
            self._progress.configure(value=0)

        elif isinstance(event, Progress):
            self._show_progress(event)

        elif isinstance(event, JobFinished):
            if event.ok:
                name = event.filename or "download"
                self._append_log(f"    Saved: {name}", "success")
            else:
                self._append_log(f"    Failed: {event.error}", "error")

        elif isinstance(event, BatchFinished):
            self._finish_batch(event)

        elif isinstance(event, LogLine):
            if event.level in ("error", "warning"):
                self._append_log(f"    {event.message}", event.level)

    def _show_progress(self, event: Progress) -> None:
        if event.stage == "processing":
            self._progress.configure(value=100)
            self._status.configure(text=f"[{event.index}/{event.total}] Merging...")
            return

        if event.fraction is None:
            self._status.configure(
                text=f"[{event.index}/{event.total}] Downloading... {event.speed}".rstrip()
            )
            return

        percent = event.fraction * 100
        self._progress.configure(value=percent)
        pieces = [f"[{event.index}/{event.total}]", f"{percent:.0f}%"]
        if event.speed:
            pieces.append(f"at {event.speed}")
        if event.eta:
            pieces.append(f"ETA {event.eta}")
        self._status.configure(text="  ".join(pieces))

    def _finish_batch(self, event: BatchFinished) -> None:
        self._set_running(False)
        self._progress.configure(value=0)

        if event.cancelled:
            self._status.configure(text="Cancelled.")
            self._append_log("Cancelled.", "warning")
            return

        if event.failed and not event.succeeded:
            self._status.configure(text="All downloads failed.")
        elif event.failed:
            self._status.configure(
                text=f"Done - {event.succeeded} saved, {event.failed} failed."
            )
        else:
            word = "video" if event.succeeded == 1 else "videos"
            destination_name = self._destination_var.get()
            self._status.configure(
                text=f"Done - {event.succeeded} {word} saved to {destination_name}."
            )
            self._append_log(f"Finished. Files are in {event.destination}", "success")
            self._clear_urls()

    def _append_log(self, message: str, tag: str = "") -> None:
        self._log.configure(state="normal")
        self._log.insert("end", message + "\n", tag or ())
        self._log.see("end")
        self._log.configure(state="disabled")

    # -- shutdown ---------------------------------------------------------

    def _on_close(self) -> None:
        if self.downloads.busy:
            leave = messagebox.askyesno(
                "Download in progress",
                "A download is still running. Stop it and quit?",
                parent=self,
            )
            if not leave:
                return
            self.downloads.cancel()
        self._save_config()
        self.destroy()
