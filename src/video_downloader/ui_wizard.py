"""First-run setup: the user names their download destinations.

Nothing is hardcoded -- the app ships with an empty list and this wizard is
where it gets filled in. It is also reused as the Settings dialog, so the same
add/edit/remove controls are available forever after.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from .config import Config
from .ffmpeg_tools import find_ffmpeg
from .ui_destinations import DestinationListFrame
from .ui_ffmpeg import FFMPEG_EXPLANATION, install_ffmpeg, locate_ffmpeg_manually


class SetupWindow(tk.Toplevel):
    """Destination setup, in either first-run or settings mode.

    Edits happen on a copy of the config, so Cancel really does discard.
    """

    def __init__(self, parent: tk.Misc, config: Config, first_run: bool) -> None:
        super().__init__(parent)
        self._first_run = first_run
        self.config_copy = config.copy()
        self.saved = False

        self.title("Setup" if first_run else "Settings")
        self.minsize(760, 470)
        self.transient(parent.winfo_toplevel())
        self.protocol("WM_DELETE_WINDOW", self._cancel)

        outer = ttk.Frame(self, padding=16)
        outer.grid(row=0, column=0, sticky="nsew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(2, weight=1)

        self._build_header(outer)

        self._destinations = DestinationListFrame(
            outer, self.config_copy, on_change=self._sync_state
        )
        self._destinations.grid(row=2, column=0, sticky="nsew", pady=(0, 12))

        self._build_ffmpeg_row(outer)
        self._build_footer(outer)

        self._sync_state()
        self._center_on(parent)
        self.grab_set()

        if first_run and not self.config_copy.destinations:
            # Straight into the add form -- an empty table is a dead end.
            self.after(150, self._destinations.add)

    # -- layout -----------------------------------------------------------

    def _build_header(self, parent: ttk.Frame) -> None:
        if self._first_run:
            title = "Set up your download destinations"
            blurb = (
                "Add a destination for each folder you download into. Give it a "
                "name, then paste or browse to the folder.\n"
                "You can add, edit, reorder and remove destinations at any time "
                "from Settings."
            )
        else:
            title = "Download destinations"
            blurb = (
                "Add, edit, reorder and remove the folders you download into. "
                "Renaming a destination or\npointing it at a different folder "
                "only affects future downloads."
            )

        ttk.Label(parent, text=title, font=("Segoe UI", 14, "bold")).grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(parent, text=blurb, foreground="#555555", justify="left").grid(
            row=1, column=0, sticky="w", pady=(4, 12)
        )

    def _build_ffmpeg_row(self, parent: ttk.Frame) -> None:
        frame = ttk.LabelFrame(parent, text="ffmpeg", padding=12)
        frame.grid(row=3, column=0, sticky="ew", pady=(0, 12))
        frame.columnconfigure(0, weight=1)

        ttk.Label(frame, text=FFMPEG_EXPLANATION, foreground="#555555", wraplength=560,
                  justify="left").grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))

        self._ffmpeg_status = ttk.Label(frame, text="")
        self._ffmpeg_status.grid(row=1, column=0, sticky="w")

        self._ffmpeg_install = ttk.Button(
            frame, text="Download ffmpeg", command=self._install_ffmpeg
        )
        self._ffmpeg_install.grid(row=1, column=1, padx=(8, 0))

        ttk.Button(frame, text="I already have it...", command=self._locate_ffmpeg).grid(
            row=1, column=2, padx=(8, 0)
        )

    def _build_footer(self, parent: ttk.Frame) -> None:
        footer = ttk.Frame(parent)
        footer.grid(row=4, column=0, sticky="ew")
        footer.columnconfigure(0, weight=1)

        self._hint = ttk.Label(footer, text="", foreground="#b45309")
        self._hint.grid(row=0, column=0, sticky="w")

        ttk.Button(footer, text="Quit" if self._first_run else "Cancel",
                   command=self._cancel).grid(row=0, column=1, padx=(0, 8))
        self._save_button = ttk.Button(
            footer,
            text="Finish setup" if self._first_run else "Save",
            command=self._save,
            style="Accent.TButton",
        )
        self._save_button.grid(row=0, column=2)

    def _center_on(self, parent: tk.Misc) -> None:
        self.update_idletasks()
        root = parent.winfo_toplevel()
        x = root.winfo_rootx() + (root.winfo_width() - self.winfo_width()) // 2
        y = root.winfo_rooty() + (root.winfo_height() - self.winfo_height()) // 4
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    # -- state ------------------------------------------------------------

    def _sync_state(self) -> None:
        has_destinations = bool(self.config_copy.destinations)
        self._save_button.configure(state="normal" if has_destinations else "disabled")
        self._hint.configure(
            text="" if has_destinations else "Add at least one destination to continue."
        )

        located = find_ffmpeg(self.config_copy.ffmpeg_path)
        if located:
            self._ffmpeg_status.configure(text=f"Found: {located}", foreground="#15803d")
            self._ffmpeg_install.configure(text="Re-download")
        else:
            self._ffmpeg_status.configure(
                text="Not installed - downloads limited to 720p.", foreground="#b45309"
            )
            self._ffmpeg_install.configure(text="Download ffmpeg")

    # -- actions ----------------------------------------------------------

    def _install_ffmpeg(self) -> None:
        if install_ffmpeg(self, self.config_copy):
            self._sync_state()

    def _locate_ffmpeg(self) -> None:
        if locate_ffmpeg_manually(self, self.config_copy):
            self._sync_state()

    def _save(self) -> None:
        if not self.config_copy.destinations:
            return
        self.config_copy.setup_complete = True
        self.saved = True
        self.destroy()

    def _cancel(self) -> None:
        if self._first_run:
            self.saved = False
            self.destroy()
            return
        self.saved = False
        self.destroy()


def run_setup(parent: tk.Misc, config: Config, first_run: bool) -> Config | None:
    """Show the setup window; return the edited config, or None if cancelled."""
    window = SetupWindow(parent, config, first_run)
    parent.wait_window(window)
    return window.config_copy if window.saved else None


def confirm_quit_without_setup(parent: tk.Misc) -> bool:
    return messagebox.askyesno(
        "Quit setup?",
        "The downloader needs at least one destination folder before it can "
        "download anything.\n\nQuit anyway?",
        parent=parent,
    )
