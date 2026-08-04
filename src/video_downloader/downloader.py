"""yt-dlp wrapper: format selection plus a background download worker.

The GUI never calls yt-dlp directly. It hands URLs to DownloadManager, which
runs them on a worker thread and reports back through a queue that the Tk main
loop drains -- Tk widgets must only be touched from the main thread.
"""

from __future__ import annotations

import os
import queue
import threading
from dataclasses import dataclass, field
from typing import Any

from .config import Destination

# Height caps map to a format string; "best" and "audio" are special-cased.
_HEIGHT_QUALITIES = {"2160", "1440", "1080", "720", "480"}


class Cancelled(Exception):
    """Raised out of the progress hook to abort an in-flight download."""


def build_format(quality: str, have_ffmpeg: bool) -> str:
    """Build a yt-dlp format selector.

    With ffmpeg we can take the best separate video and audio streams and merge
    them. Without it we are limited to formats that already carry both, which
    on YouTube caps out at 720p -- hence the nagging in the UI.
    """
    if quality == "audio":
        return "ba[ext=m4a]/ba/b"

    if quality == "best":
        if have_ffmpeg:
            return "bv*[ext=mp4]+ba[ext=m4a]/bv*+ba/b[ext=mp4]/b"
        return "b[ext=mp4]/b"

    height = quality if quality in _HEIGHT_QUALITIES else "1080"
    if have_ffmpeg:
        return (
            f"bv*[height<={height}][ext=mp4]+ba[ext=m4a]/"
            f"bv*[height<={height}]+ba/"
            f"b[height<={height}][ext=mp4]/"
            f"b[height<={height}]/b"
        )
    return f"b[height<={height}][ext=mp4]/b[height<={height}]/b[ext=mp4]/b"


def build_ydl_opts(
    destination: str,
    quality: str,
    ffmpeg_dir: str | None,
    download_playlists: bool,
    logger: Any,
    progress_hook: Any,
) -> dict:
    """Assemble the option dict handed to YoutubeDL."""
    options: dict[str, Any] = {
        "format": build_format(quality, bool(ffmpeg_dir)),
        # Downloading straight into the destination removes the original
        # script's "move whatever file is newest" guesswork.
        "paths": {"home": destination},
        "outtmpl": {"default": "%(title)s [%(id)s].%(ext)s"},
        "windowsfilenames": True,
        "trim_file_name": 180,
        "noplaylist": not download_playlists,
        "ignoreerrors": False,
        "retries": 5,
        "fragment_retries": 5,
        "continuedl": True,
        # The .exe is built windowed, so there is no console to write to.
        "quiet": True,
        "no_warnings": False,
        "noprogress": True,
        "consoletitle": False,
        "logger": logger,
        "progress_hooks": [progress_hook],
    }

    if quality == "audio":
        if ffmpeg_dir:
            options["postprocessors"] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "m4a",
                    "preferredquality": "0",
                }
            ]
    else:
        options["merge_output_format"] = "mp4"

    if ffmpeg_dir:
        options["ffmpeg_location"] = ffmpeg_dir

    return options


def parse_urls(text: str) -> list[str]:
    """Pull URLs out of the input box, one per line, ignoring blanks."""
    urls: list[str] = []
    seen: set[str] = set()
    for line in text.splitlines():
        candidate = line.strip().strip('"')
        if not candidate or candidate.startswith("#"):
            continue
        if candidate in seen:
            continue
        seen.add(candidate)
        urls.append(candidate)
    return urls


# ---------------------------------------------------------------------------
# Events pushed to the GUI
# ---------------------------------------------------------------------------


@dataclass
class BatchStarted:
    total: int


@dataclass
class JobStarted:
    index: int
    total: int
    url: str


@dataclass
class Progress:
    index: int
    total: int
    fraction: float | None
    filename: str
    speed: str
    eta: str
    stage: str


@dataclass
class JobFinished:
    index: int
    total: int
    url: str
    ok: bool
    filename: str = ""
    error: str = ""


@dataclass
class BatchFinished:
    succeeded: int
    failed: int
    cancelled: bool
    destination: str


@dataclass
class LogLine:
    message: str
    level: str = "info"


# ---------------------------------------------------------------------------
# Worker
# ---------------------------------------------------------------------------


class _QueueLogger:
    """Adapter turning yt-dlp's logger calls into queued log events."""

    def __init__(self, events: "queue.Queue", verbose: bool = False) -> None:
        self._events = events
        self._verbose = verbose

    def debug(self, message: str) -> None:
        if self._verbose and message:
            self._events.put(LogLine(message.strip(), "debug"))

    def info(self, message: str) -> None:
        if message:
            self._events.put(LogLine(message.strip(), "info"))

    def warning(self, message: str) -> None:
        if message:
            self._events.put(LogLine(message.strip(), "warning"))

    def error(self, message: str) -> None:
        if message:
            self._events.put(LogLine(message.strip(), "error"))


@dataclass
class _Batch:
    urls: list[str]
    destination: Destination
    quality: str
    ffmpeg_dir: str | None
    download_playlists: bool
    finished_files: list[str] = field(default_factory=list)


class DownloadManager:
    """Runs download batches on a worker thread."""

    def __init__(self, events: "queue.Queue | None" = None) -> None:
        self.events: queue.Queue = events or queue.Queue()
        self._thread: threading.Thread | None = None
        self._cancel = threading.Event()

    @property
    def busy(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def cancel(self) -> None:
        self._cancel.set()

    def start(
        self,
        urls: list[str],
        destination: Destination,
        quality: str,
        ffmpeg_dir: str | None,
        download_playlists: bool = False,
    ) -> None:
        if self.busy:
            raise RuntimeError("A download is already running.")
        self._cancel.clear()
        batch = _Batch(
            urls=list(urls),
            destination=destination,
            quality=quality,
            ffmpeg_dir=ffmpeg_dir,
            download_playlists=download_playlists,
        )
        self._thread = threading.Thread(target=self._run, args=(batch,), daemon=True)
        self._thread.start()

    # -- worker thread ----------------------------------------------------

    def _run(self, batch: _Batch) -> None:
        from yt_dlp import YoutubeDL  # imported lazily so the UI opens instantly

        total = len(batch.urls)
        succeeded = 0
        failed = 0
        self.events.put(BatchStarted(total))

        try:
            batch.destination.ensure_exists()
        except OSError as error:
            self.events.put(
                LogLine(f"Cannot use {batch.destination.path}: {error}", "error")
            )
            self.events.put(
                BatchFinished(0, total, False, batch.destination.path)
            )
            return

        logger = _QueueLogger(self.events)

        for index, url in enumerate(batch.urls, start=1):
            if self._cancel.is_set():
                break

            self.events.put(JobStarted(index, total, url))
            current_file = {"name": ""}

            def hook(status: dict, _index: int = index, _file=current_file) -> None:
                if self._cancel.is_set():
                    raise Cancelled()
                self._emit_progress(status, _index, total, _file)

            options = build_ydl_opts(
                destination=batch.destination.path,
                quality=batch.quality,
                ffmpeg_dir=batch.ffmpeg_dir,
                download_playlists=batch.download_playlists,
                logger=logger,
                progress_hook=hook,
            )

            try:
                with YoutubeDL(options) as ydl:
                    ydl.download([url])
            except Cancelled:
                self.events.put(LogLine("Cancelled.", "warning"))
                break
            except Exception as error:  # yt-dlp raises a wide variety
                failed += 1
                self.events.put(
                    JobFinished(index, total, url, ok=False, error=_clean_error(error))
                )
                continue

            succeeded += 1
            filename = current_file["name"]
            if filename:
                batch.finished_files.append(filename)
            self.events.put(JobFinished(index, total, url, ok=True, filename=filename))

        self.events.put(
            BatchFinished(
                succeeded=succeeded,
                failed=failed,
                cancelled=self._cancel.is_set(),
                destination=batch.destination.path,
            )
        )

    def _emit_progress(self, status: dict, index: int, total: int, current_file: dict) -> None:
        stage = status.get("status", "")
        filename = os.path.basename(status.get("filename") or "")

        if stage == "finished":
            current_file["name"] = filename
            self.events.put(
                Progress(index, total, 1.0, filename, "", "", "processing")
            )
            return

        if stage != "downloading":
            return

        downloaded = status.get("downloaded_bytes") or 0
        expected = status.get("total_bytes") or status.get("total_bytes_estimate") or 0
        fraction = (downloaded / expected) if expected else None

        self.events.put(
            Progress(
                index=index,
                total=total,
                fraction=fraction,
                filename=filename,
                speed=_format_speed(status.get("speed")),
                eta=_format_eta(status.get("eta")),
                stage="downloading",
            )
        )


def _clean_error(error: Exception) -> str:
    """Strip yt-dlp's ANSI codes and prefix so the message reads plainly."""
    message = str(error).replace("\x1b[0;31m", "").replace("\x1b[0m", "")
    for prefix in ("ERROR: ", "\x1b[0;31mERROR:\x1b[0m "):
        if message.startswith(prefix):
            message = message[len(prefix):]
    return message.strip() or error.__class__.__name__


def _format_speed(speed: float | None) -> str:
    if not speed:
        return ""
    units = ("B/s", "KB/s", "MB/s", "GB/s")
    value = float(speed)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.1f} {unit}"
        value /= 1024
    return ""


def _format_eta(eta: float | None) -> str:
    if eta is None:
        return ""
    try:
        seconds = int(eta)
    except (TypeError, ValueError):
        return ""
    if seconds < 0:
        return ""
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"
