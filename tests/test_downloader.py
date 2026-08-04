"""Tests for format selection, URL parsing and option assembly."""

from __future__ import annotations

import os
import queue
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from video_downloader.config import Destination  # noqa: E402
from video_downloader.downloader import (  # noqa: E402
    BatchFinished,
    DownloadManager,
    JobFinished,
    _format_eta,
    _format_speed,
    build_format,
    build_ydl_opts,
    parse_urls,
)


class BuildFormatTests(unittest.TestCase):
    def test_height_cap_with_ffmpeg_merges_streams(self):
        selector = build_format("1080", have_ffmpeg=True)
        self.assertIn("bv*[height<=1080][ext=mp4]+ba[ext=m4a]", selector)

    def test_height_cap_without_ffmpeg_avoids_merging(self):
        selector = build_format("1080", have_ffmpeg=False)
        self.assertNotIn("+ba", selector)
        self.assertIn("b[height<=1080][ext=mp4]", selector)

    def test_every_height_is_honoured(self):
        for height in ("2160", "1440", "1080", "720", "480"):
            self.assertIn(f"height<={height}", build_format(height, have_ffmpeg=True))

    def test_unknown_quality_falls_back_to_1080(self):
        self.assertIn("height<=1080", build_format("nonsense", have_ffmpeg=True))

    def test_best_has_no_height_cap(self):
        self.assertNotIn("height<=", build_format("best", have_ffmpeg=True))

    def test_audio_selector_prefers_m4a(self):
        self.assertTrue(build_format("audio", have_ffmpeg=True).startswith("ba[ext=m4a]"))

    def test_every_selector_ends_with_a_catch_all(self):
        # Without a bare 'b' fallback, unusual sites fail outright.
        for quality in ("1080", "best", "audio", "480"):
            for have_ffmpeg in (True, False):
                self.assertTrue(
                    build_format(quality, have_ffmpeg).endswith("b"),
                    msg=f"{quality}/{have_ffmpeg}",
                )


class ParseUrlsTests(unittest.TestCase):
    def test_splits_lines_and_drops_blanks(self):
        self.assertEqual(parse_urls("a\n\n  b  \n"), ["a", "b"])

    def test_removes_duplicates_preserving_order(self):
        self.assertEqual(parse_urls("a\nb\na"), ["a", "b"])

    def test_strips_wrapping_quotes(self):
        self.assertEqual(parse_urls('"http://x"'), ["http://x"])

    def test_ignores_comments(self):
        self.assertEqual(parse_urls("# note\nhttp://x"), ["http://x"])

    def test_empty_input(self):
        self.assertEqual(parse_urls("   \n\n "), [])


class BuildYdlOptsTests(unittest.TestCase):
    def _options(self, **overrides):
        settings = {
            "destination": os.sep + "out",
            "quality": "1080",
            "ffmpeg_dir": os.sep + "ffmpeg",
            "download_playlists": False,
            "logger": object(),
            "progress_hook": lambda status: None,
        }
        settings.update(overrides)
        return build_ydl_opts(**settings)

    def test_downloads_directly_into_destination(self):
        # The original .bat downloaded to C:\yt-dlp then moved the newest file.
        self.assertEqual(self._options()["paths"]["home"], os.sep + "out")

    def test_playlists_are_off_by_default(self):
        self.assertTrue(self._options()["noplaylist"])

    def test_playlists_can_be_enabled(self):
        self.assertFalse(self._options(download_playlists=True)["noplaylist"])

    def test_quiet_because_the_exe_has_no_console(self):
        options = self._options()
        self.assertTrue(options["quiet"])
        self.assertTrue(options["noprogress"])

    def test_ffmpeg_location_passed_through(self):
        self.assertEqual(self._options()["ffmpeg_location"], os.sep + "ffmpeg")

    def test_ffmpeg_location_omitted_when_absent(self):
        self.assertNotIn("ffmpeg_location", self._options(ffmpeg_dir=None))

    def test_video_merges_to_mp4(self):
        self.assertEqual(self._options()["merge_output_format"], "mp4")

    def test_audio_extracts_instead_of_merging(self):
        options = self._options(quality="audio")
        self.assertNotIn("merge_output_format", options)
        self.assertEqual(options["postprocessors"][0]["key"], "FFmpegExtractAudio")

    def test_audio_without_ffmpeg_skips_postprocessing(self):
        options = self._options(quality="audio", ffmpeg_dir=None)
        self.assertNotIn("postprocessors", options)

    def test_windows_safe_filenames(self):
        self.assertTrue(self._options()["windowsfilenames"])

    def test_options_are_accepted_by_yt_dlp(self):
        """Guards against option names drifting in a future yt-dlp release."""
        from yt_dlp import YoutubeDL

        with YoutubeDL(self._options()) as ydl:
            self.assertEqual(ydl.params["merge_output_format"], "mp4")


class DownloadManagerTests(unittest.TestCase):
    def test_starts_idle(self):
        self.assertFalse(DownloadManager().busy)

    def test_unwritable_destination_fails_the_batch_cleanly(self):
        """A destination on a drive that is not plugged in must not crash."""
        manager = DownloadManager()
        # A path under a regular file can never be created as a directory.
        with tempfile.NamedTemporaryFile() as blocker:
            destination = Destination("Gone", os.path.join(blocker.name, "Broll"))
            manager.start(["https://example.invalid/x"], destination, "1080", None, False)
            finished = _wait_for(manager, BatchFinished)

        self.assertIsNotNone(finished)
        self.assertEqual(finished.succeeded, 0)
        self.assertFalse(finished.cancelled)
        self.assertFalse(manager.busy)

    def test_start_clears_a_stale_cancel_flag(self):
        """Cancelling one batch must not poison the next one."""
        manager = DownloadManager()
        manager.cancel()
        with tempfile.TemporaryDirectory() as workspace:
            manager.start(
                ["https://example.invalid/x"], Destination("Out", workspace),
                "1080", None, False,
            )
            finished = _wait_for(manager, BatchFinished)

        self.assertIsNotNone(finished)
        self.assertFalse(finished.cancelled)

    def test_cancel_mid_batch_stops_remaining_urls(self):
        manager = DownloadManager()
        urls = ["https://example.invalid/one", "https://example.invalid/two"]
        with tempfile.TemporaryDirectory() as workspace:
            manager.start(urls, Destination("Out", workspace), "1080", None, False)
            # Cancel once the first URL is done; the loop checks the flag before
            # picking up the next one.
            self.assertIsNotNone(_wait_for(manager, JobFinished))
            manager.cancel()
            finished = _wait_for(manager, BatchFinished)

        self.assertIsNotNone(finished)
        self.assertTrue(finished.cancelled)
        self.assertEqual(finished.succeeded, 0)


def _wait_for(manager: DownloadManager, kind, timeout: float = 30.0):
    """Drain the manager's queue until an event of the given type arrives."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            event = manager.events.get(timeout=0.5)
        except queue.Empty:
            if not manager.busy:
                return None
            continue
        if isinstance(event, kind):
            return event
    return None


class FormattingTests(unittest.TestCase):
    def test_speed_scales_units(self):
        self.assertEqual(_format_speed(512), "512.0 B/s")
        self.assertEqual(_format_speed(1024 * 1024), "1.0 MB/s")

    def test_speed_handles_none(self):
        self.assertEqual(_format_speed(None), "")

    def test_eta_formats_minutes_and_hours(self):
        self.assertEqual(_format_eta(75), "1:15")
        self.assertEqual(_format_eta(3725), "1:02:05")

    def test_eta_handles_none_and_negative(self):
        self.assertEqual(_format_eta(None), "")
        self.assertEqual(_format_eta(-1), "")


if __name__ == "__main__":
    unittest.main()
