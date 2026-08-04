"""Editing download destinations: add, rename, repoint, reorder, remove.

The same widgets serve the first-run wizard and the Settings dialog, so there
is exactly one place where destination editing behaviour lives.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Callable

from .config import Config, ConfigError, Destination, normalize_path, validate_name, validate_path


def open_in_file_manager(path: str) -> None:
    """Reveal a folder in Explorer (or the platform equivalent)."""
    try:
        if os.name == "nt":
            os.startfile(path)  # noqa: S606 -- opening a user-chosen folder
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except OSError as error:
        messagebox.showerror("Could not open folder", str(error))


class DestinationDialog(tk.Toplevel):
    """Modal add/edit form for a single destination."""

    def __init__(
        self,
        parent: tk.Misc,
        config: Config,
        existing: Destination | None = None,
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._existing = existing
        self.result: Destination | None = None

        self.title("Edit destination" if existing else "Add destination")
        self.resizable(False, False)
        self.transient(parent.winfo_toplevel())

        body = ttk.Frame(self, padding=16)
        body.grid(row=0, column=0, sticky="nsew")
        body.columnconfigure(1, weight=1)

        ttk.Label(body, text="Name").grid(row=0, column=0, sticky="w", pady=(0, 4))
        self._name_var = tk.StringVar(value=existing.name if existing else "")
        name_entry = ttk.Entry(body, textvariable=self._name_var, width=42)
        name_entry.grid(row=0, column=1, columnspan=2, sticky="ew", pady=(0, 4))

        ttk.Label(
            body,
            text="Shown in the destination list, e.g. a brand or project name.",
            foreground="#666666",
        ).grid(row=1, column=1, columnspan=2, sticky="w", pady=(0, 12))

        ttk.Label(body, text="Folder").grid(row=2, column=0, sticky="w", pady=(0, 4))
        self._path_var = tk.StringVar(value=existing.path if existing else "")
        path_entry = ttk.Entry(body, textvariable=self._path_var, width=42)
        path_entry.grid(row=2, column=1, sticky="ew", pady=(0, 4))
        ttk.Button(body, text="Browse...", command=self._browse).grid(
            row=2, column=2, sticky="ew", padx=(8, 0), pady=(0, 4)
        )

        ttk.Label(
            body,
            text="Paste the full path, or browse to it. The folder is created if\n"
            "it does not exist yet.",
            foreground="#666666",
            justify="left",
        ).grid(row=3, column=1, columnspan=2, sticky="w", pady=(0, 12))

        buttons = ttk.Frame(body)
        buttons.grid(row=4, column=0, columnspan=3, sticky="e")
        ttk.Button(buttons, text="Cancel", command=self.destroy).grid(row=0, column=0, padx=(0, 8))
        save = ttk.Button(buttons, text="Save", command=self._save, style="Accent.TButton")
        save.grid(row=0, column=1)

        self.bind("<Return>", lambda _event: self._save())
        self.bind("<Escape>", lambda _event: self.destroy())

        name_entry.focus_set()
        self._center_on(parent)
        self.grab_set()
        self.wait_window(self)

    def _center_on(self, parent: tk.Misc) -> None:
        self.update_idletasks()
        root = parent.winfo_toplevel()
        x = root.winfo_rootx() + (root.winfo_width() - self.winfo_width()) // 2
        y = root.winfo_rooty() + (root.winfo_height() - self.winfo_height()) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    def _browse(self) -> None:
        current = normalize_path(self._path_var.get())
        initial = current if current and os.path.isdir(current) else None
        chosen = filedialog.askdirectory(
            parent=self, title="Choose a download folder", initialdir=initial, mustexist=False
        )
        if chosen:
            self._path_var.set(os.path.normpath(chosen))

    def _save(self) -> None:
        original = self._existing.name if self._existing else None
        try:
            name = validate_name(self._name_var.get(), self._config.destinations, original)
            path = validate_path(self._path_var.get())
        except ConfigError as error:
            messagebox.showwarning("Check this destination", str(error), parent=self)
            return

        self.result = Destination(name=name, path=path)
        self.destroy()


class DestinationListFrame(ttk.Frame):
    """Destination table plus its add/edit/remove/reorder controls."""

    def __init__(
        self,
        parent: tk.Misc,
        config: Config,
        on_change: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._on_change = on_change

        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        columns = ("name", "path", "status")
        self._tree = ttk.Treeview(self, columns=columns, show="headings", height=8)
        self._tree.heading("name", text="Name")
        self._tree.heading("path", text="Folder")
        self._tree.heading("status", text="")
        self._tree.column("name", width=170, minwidth=120, stretch=False)
        self._tree.column("path", width=330, minwidth=180)
        self._tree.column("status", width=70, minwidth=60, stretch=False, anchor="center")
        self._tree.grid(row=0, column=0, sticky="nsew")
        self._tree.tag_configure("missing", foreground="#b45309")

        scroll = ttk.Scrollbar(self, orient="vertical", command=self._tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self._tree.configure(yscrollcommand=scroll.set)

        self._tree.bind("<Double-1>", lambda _event: self.edit_selected())
        self._tree.bind("<<TreeviewSelect>>", lambda _event: self._sync_buttons())

        buttons = ttk.Frame(self)
        buttons.grid(row=0, column=2, sticky="ns", padx=(8, 0))
        self._buttons: dict[str, ttk.Button] = {}
        for index, (key, label, command) in enumerate(
            [
                ("add", "Add...", self.add),
                ("edit", "Edit...", self.edit_selected),
                ("remove", "Remove", self.remove_selected),
                ("up", "Move up", lambda: self._move(-1)),
                ("down", "Move down", lambda: self._move(1)),
                ("open", "Open folder", self.open_selected),
            ]
        ):
            button = ttk.Button(buttons, text=label, width=13, command=command)
            button.grid(row=index, column=0, pady=(0, 6), sticky="ew")
            self._buttons[key] = button

        self.refresh()

    # -- state ------------------------------------------------------------

    @property
    def selected_name(self) -> str | None:
        selection = self._tree.selection()
        return selection[0] if selection else None

    def refresh(self, select: str | None = None) -> None:
        previous = select or self.selected_name
        self._tree.delete(*self._tree.get_children())
        for destination in self._config.destinations:
            missing = not destination.exists
            self._tree.insert(
                "",
                "end",
                iid=destination.name,
                values=(
                    destination.name,
                    destination.path,
                    "" if not missing else "missing",
                ),
                tags=("missing",) if missing else (),
            )
        if previous and self._tree.exists(previous):
            self._tree.selection_set(previous)
            self._tree.see(previous)
        self._sync_buttons()

    def _sync_buttons(self) -> None:
        has_selection = self.selected_name is not None
        state = "normal" if has_selection else "disabled"
        for key in ("edit", "remove", "up", "down", "open"):
            self._buttons[key].configure(state=state)

    def _changed(self, select: str | None = None) -> None:
        self.refresh(select)
        if self._on_change is not None:
            self._on_change()

    # -- actions ----------------------------------------------------------

    def add(self) -> None:
        dialog = DestinationDialog(self, self._config)
        if dialog.result is None:
            return
        self._config.destinations.append(dialog.result)
        self._changed(select=dialog.result.name)

    def edit_selected(self) -> None:
        name = self.selected_name
        if name is None:
            return
        existing = self._config.get(name)
        if existing is None:
            return
        dialog = DestinationDialog(self, self._config, existing=existing)
        if dialog.result is None:
            return
        try:
            updated = self._config.update(name, dialog.result.name, dialog.result.path)
        except ConfigError as error:
            messagebox.showerror("Could not save", str(error), parent=self)
            return
        self._changed(select=updated.name)

    def remove_selected(self) -> None:
        name = self.selected_name
        if name is None:
            return
        confirmed = messagebox.askyesno(
            "Remove destination",
            f'Remove "{name}" from the list?\n\n'
            "This only removes the shortcut. Files already downloaded to that "
            "folder are left alone.",
            parent=self,
        )
        if not confirmed:
            return
        try:
            self._config.remove(name)
        except ConfigError as error:
            messagebox.showerror("Could not remove", str(error), parent=self)
            return
        self._changed()

    def open_selected(self) -> None:
        name = self.selected_name
        if name is None:
            return
        destination = self._config.get(name)
        if destination is None:
            return
        if not destination.exists:
            create = messagebox.askyesno(
                "Folder does not exist",
                f"{destination.path}\n\ndoes not exist yet. Create it now?",
                parent=self,
            )
            if not create:
                return
            try:
                destination.ensure_exists()
            except OSError as error:
                messagebox.showerror("Could not create folder", str(error), parent=self)
                return
            self.refresh(select=name)
        open_in_file_manager(destination.path)

    def _move(self, offset: int) -> None:
        name = self.selected_name
        if name is None:
            return
        self._config.move(name, offset)
        self._changed(select=name)
