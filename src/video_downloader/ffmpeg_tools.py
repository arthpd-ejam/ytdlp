"""Locating (and, if needed, fetching) ffmpeg.

yt-dlp can only merge a separate video stream and audio stream into one .mp4
if ffmpeg is available. Without it we fall back to a lower-quality
single-file format, so the app checks for ffmpeg up front and offers to
install a copy into the user's config directory.
"""

from __future__ import annotations

import io
import os
import shutil
import sys
import zipfile
from collections.abc import Callable
from pathlib import Path
from urllib.request import Request, urlopen

from .config import config_dir

# Static Windows builds, updated continuously and published as a zip.
FFMPEG_DOWNLOAD_URL = (
    "https://github.com/BtbN/FFmpeg-Builds/releases/latest/download/"
    "ffmpeg-master-latest-win64-gpl.zip"
)

_EXECUTABLES = ("ffmpeg.exe", "ffprobe.exe") if os.name == "nt" else ("ffmpeg", "ffprobe")

ProgressCallback = Callable[[int, int], None]


class FfmpegError(Exception):
    """Raised when ffmpeg cannot be installed."""


def bundled_dir() -> Path:
    """Where an installed-by-us copy of ffmpeg lives."""
    return config_dir() / "ffmpeg"


def _app_dir() -> Path:
    """Directory holding the running .exe (or the source tree in dev)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent.parent


def _is_usable(directory: Path) -> bool:
    return all((directory / name).is_file() for name in _EXECUTABLES)


def find_ffmpeg(configured: str | None = None) -> str | None:
    """Return the directory containing ffmpeg, or None if it is not installed.

    yt-dlp wants the containing directory rather than the executable itself,
    because it also looks for ffprobe alongside it.
    """
    candidates: list[Path] = []

    if configured:
        candidate = Path(configured)
        # Tolerate the user pointing at ffmpeg.exe instead of its folder.
        candidates.append(candidate.parent if candidate.is_file() else candidate)

    candidates.append(bundled_dir())
    candidates.append(_app_dir() / "ffmpeg")
    candidates.append(_app_dir())

    for candidate in candidates:
        try:
            if _is_usable(candidate):
                return str(candidate)
        except OSError:
            continue

    # Fall back to anything already on PATH.
    located = shutil.which("ffmpeg")
    if located:
        return str(Path(located).parent)

    return None


def download_ffmpeg(
    progress: ProgressCallback | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> str:
    """Download a static ffmpeg build and unpack it into the config directory.

    Returns the directory the executables were written to.
    """
    if os.name != "nt":
        raise FfmpegError(
            "Automatic ffmpeg setup is Windows-only. Install ffmpeg with your "
            "package manager, or point at it in Settings."
        )

    request = Request(FFMPEG_DOWNLOAD_URL, headers={"User-Agent": "video-downloader"})
    buffer = io.BytesIO()

    try:
        with urlopen(request, timeout=60) as response:
            total = int(response.headers.get("Content-Length") or 0)
            downloaded = 0
            while True:
                if cancelled is not None and cancelled():
                    raise FfmpegError("ffmpeg download cancelled.")
                chunk = response.read(256 * 1024)
                if not chunk:
                    break
                buffer.write(chunk)
                downloaded += len(chunk)
                if progress is not None:
                    progress(downloaded, total)
    except FfmpegError:
        raise
    except Exception as error:  # network, TLS, HTTP, DNS -- all the same to the user
        raise FfmpegError(
            f"Could not download ffmpeg: {error}\n\n"
            "Check your internet connection, or install ffmpeg manually and "
            "point at it in Settings."
        ) from error

    target = bundled_dir()
    target.mkdir(parents=True, exist_ok=True)

    buffer.seek(0)
    try:
        with zipfile.ZipFile(buffer) as archive:
            wanted = {name.casefold() for name in _EXECUTABLES}
            extracted = 0
            for member in archive.infolist():
                if member.is_dir():
                    continue
                # The archive nests everything under ffmpeg-<version>/bin/.
                filename = Path(member.filename).name
                if filename.casefold() not in wanted:
                    continue
                with archive.open(member) as source, open(target / filename, "wb") as sink:
                    shutil.copyfileobj(source, sink)
                extracted += 1
    except (zipfile.BadZipFile, OSError) as error:
        raise FfmpegError(f"The ffmpeg download could not be unpacked: {error}") from error

    if not _is_usable(target):
        raise FfmpegError(
            "The ffmpeg download did not contain the expected files. "
            "Install ffmpeg manually and point at it in Settings."
        )

    return str(target)
