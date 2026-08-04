"""Persistent settings: download destinations, quality, ffmpeg location.

Destinations are entirely user-defined. The first run walks the user through
naming each one and pointing it at a folder; everything is stored as JSON in
the per-user config directory so the .exe stays read-only.
"""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, field, replace
from pathlib import Path

APP_NAME = "VideoDownloader"
CONFIG_FILENAME = "config.json"

# Characters Windows forbids in a path segment. ':' is excluded because it is
# legal in a drive prefix, which we strip off before checking.
_ILLEGAL_PATH_CHARS = '<>"|?*'

MAX_NAME_LENGTH = 64

# (label shown in the UI, value stored in config)
QUALITY_CHOICES: list[tuple[str, str]] = [
    ("1080p (recommended)", "1080"),
    ("2160p (4K)", "2160"),
    ("1440p (2K)", "1440"),
    ("720p", "720"),
    ("480p", "480"),
    ("Best available", "best"),
    ("Audio only (m4a)", "audio"),
]

QUALITY_VALUES = {value for _label, value in QUALITY_CHOICES}
DEFAULT_QUALITY = "1080"


class ConfigError(Exception):
    """Raised when user-supplied settings fail validation."""


def config_dir() -> Path:
    """Per-user directory for config and logs.

    Kept out of the install directory so the app works from Program Files or
    from a read-only folder, and survives replacing the .exe.
    """
    if os.name == "nt":
        base = os.environ.get("APPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Roaming"
        return root / APP_NAME
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) if base else Path.home() / ".config"
    return root / "video-downloader"


def config_path() -> Path:
    return config_dir() / CONFIG_FILENAME


def normalize_path(raw: str) -> str:
    """Clean up a hand-pasted folder path.

    Users paste from the Explorer address bar or copy as path, so strip
    surrounding quotes and whitespace, then expand %VARS% and ~.
    """
    text = raw.strip().strip('"').strip()
    if not text:
        return ""
    text = os.path.expandvars(os.path.expanduser(text))
    return os.path.normpath(text)


def validate_name(name: str, existing: list["Destination"], original_name: str | None = None) -> str:
    """Check a destination label, returning the cleaned version."""
    cleaned = name.strip()
    if not cleaned:
        raise ConfigError("Give this destination a name.")
    if len(cleaned) > MAX_NAME_LENGTH:
        raise ConfigError(f"Names are limited to {MAX_NAME_LENGTH} characters.")
    for other in existing:
        if original_name is not None and other.name == original_name:
            continue
        if other.name.casefold() == cleaned.casefold():
            raise ConfigError(f'There is already a destination named "{other.name}".')
    return cleaned


def validate_path(raw: str) -> str:
    """Check a destination folder, returning the normalized version.

    The folder does not have to exist yet -- it may live on a drive that is not
    currently plugged in -- so this validates the shape of the path only.
    """
    cleaned = normalize_path(raw)
    if not cleaned:
        raise ConfigError("Choose a folder for this destination.")
    if not os.path.isabs(cleaned):
        raise ConfigError(
            "Enter the full path to the folder, including the drive letter "
            r"(for example D:\Videos\Broll)."
        )
    _drive, remainder = os.path.splitdrive(cleaned)
    bad = sorted({char for char in remainder if char in _ILLEGAL_PATH_CHARS})
    if bad:
        raise ConfigError("A folder path cannot contain: " + " ".join(bad))
    return cleaned


@dataclass(frozen=True)
class Destination:
    """One named download folder, e.g. "Weed Hero" -> D:\\WeedHero\\Broll."""

    name: str
    path: str

    def to_dict(self) -> dict:
        return {"name": self.name, "path": self.path}

    @classmethod
    def from_dict(cls, data: dict) -> "Destination":
        return cls(name=str(data.get("name", "")).strip(), path=str(data.get("path", "")))

    @property
    def exists(self) -> bool:
        return bool(self.path) and os.path.isdir(self.path)

    def ensure_exists(self) -> None:
        """Create the folder, including parents.

        Raises OSError if the drive is missing or the path is not writable --
        callers surface that to the user rather than silently downloading
        somewhere unexpected.
        """
        Path(self.path).mkdir(parents=True, exist_ok=True)


@dataclass
class Config:
    destinations: list[Destination] = field(default_factory=list)
    quality: str = DEFAULT_QUALITY
    ffmpeg_path: str | None = None
    last_destination: str | None = None
    download_playlists: bool = False
    setup_complete: bool = False

    # ---- lookup helpers -------------------------------------------------

    def get(self, name: str) -> Destination | None:
        for destination in self.destinations:
            if destination.name.casefold() == name.casefold():
                return destination
        return None

    @property
    def names(self) -> list[str]:
        return [destination.name for destination in self.destinations]

    # ---- mutation -------------------------------------------------------

    def add(self, name: str, path: str) -> Destination:
        clean_name = validate_name(name, self.destinations)
        clean_path = validate_path(path)
        destination = Destination(name=clean_name, path=clean_path)
        self.destinations.append(destination)
        return destination

    def update(self, original_name: str, name: str, path: str) -> Destination:
        index = self._index_of(original_name)
        clean_name = validate_name(name, self.destinations, original_name=original_name)
        clean_path = validate_path(path)
        destination = Destination(name=clean_name, path=clean_path)
        self.destinations[index] = destination
        if self.last_destination == original_name:
            self.last_destination = clean_name
        return destination

    def remove(self, name: str) -> None:
        index = self._index_of(name)
        removed = self.destinations.pop(index)
        if self.last_destination == removed.name:
            self.last_destination = None

    def move(self, name: str, offset: int) -> None:
        """Reorder a destination so the most-used ones can sit at the top."""
        index = self._index_of(name)
        new_index = max(0, min(len(self.destinations) - 1, index + offset))
        if new_index == index:
            return
        destination = self.destinations.pop(index)
        self.destinations.insert(new_index, destination)

    def _index_of(self, name: str) -> int:
        for index, destination in enumerate(self.destinations):
            if destination.name.casefold() == name.casefold():
                return index
        raise ConfigError(f'No destination named "{name}".')

    # ---- persistence ----------------------------------------------------

    def to_dict(self) -> dict:
        return {
            "version": 1,
            "destinations": [destination.to_dict() for destination in self.destinations],
            "quality": self.quality,
            "ffmpeg_path": self.ffmpeg_path,
            "last_destination": self.last_destination,
            "download_playlists": self.download_playlists,
            "setup_complete": self.setup_complete,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Config":
        raw_destinations = data.get("destinations") or []
        destinations: list[Destination] = []
        seen: set[str] = set()
        for entry in raw_destinations:
            if not isinstance(entry, dict):
                continue
            destination = Destination.from_dict(entry)
            key = destination.name.casefold()
            # Drop anything unusable rather than failing the whole load; a
            # hand-edited config should not lock the user out of the app.
            if not destination.name or not destination.path or key in seen:
                continue
            seen.add(key)
            destinations.append(destination)

        quality = str(data.get("quality") or DEFAULT_QUALITY)
        if quality not in QUALITY_VALUES:
            quality = DEFAULT_QUALITY

        ffmpeg_path = data.get("ffmpeg_path") or None

        return cls(
            destinations=destinations,
            quality=quality,
            ffmpeg_path=str(ffmpeg_path) if ffmpeg_path else None,
            last_destination=(str(data["last_destination"]) if data.get("last_destination") else None),
            download_playlists=bool(data.get("download_playlists", False)),
            setup_complete=bool(data.get("setup_complete", False)) and bool(destinations),
        )

    @classmethod
    def load(cls, path: Path | None = None) -> "Config":
        """Read the config, falling back to defaults if it is missing or broken."""
        target = path or config_path()
        try:
            raw = target.read_text(encoding="utf-8")
        except FileNotFoundError:
            return cls()
        except OSError:
            return cls()

        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            # Keep the damaged file so the user can recover paths by hand.
            try:
                shutil.copyfile(target, target.with_suffix(".json.bak"))
            except OSError:
                pass
            return cls()

        if not isinstance(data, dict):
            return cls()
        return cls.from_dict(data)

    def save(self, path: Path | None = None) -> None:
        """Write the config atomically so a crash cannot truncate it."""
        target = path or config_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(self.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(temporary, target)

    def copy(self) -> "Config":
        """Detached copy, so a settings dialog can be cancelled cleanly."""
        return replace(self, destinations=list(self.destinations))
