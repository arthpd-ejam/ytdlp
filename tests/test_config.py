"""Tests for destination management and config persistence."""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from video_downloader.config import (  # noqa: E402
    Config,
    ConfigError,
    Destination,
    normalize_path,
    validate_name,
    validate_path,
)


class NormalizePathTests(unittest.TestCase):
    def test_strips_quotes_and_whitespace(self):
        # Windows' "Copy as path" wraps the path in double quotes.
        self.assertEqual(normalize_path('  "D:\\Videos"  '), os.path.normpath("D:\\Videos"))

    def test_expands_environment_variables(self):
        # Users paste things like %USERPROFILE%\Videos. expandvars only honours
        # the %VAR% form on Windows, so test whichever form this platform uses.
        expected = os.path.normpath(os.sep + "tmp" + os.sep + "vd-test")
        reference = "%VD_TEST_ROOT%" if os.name == "nt" else "$VD_TEST_ROOT"
        os.environ["VD_TEST_ROOT"] = expected
        try:
            self.assertEqual(normalize_path(reference), expected)
        finally:
            del os.environ["VD_TEST_ROOT"]

    def test_empty_input(self):
        self.assertEqual(normalize_path("   "), "")


class ValidateNameTests(unittest.TestCase):
    def test_rejects_blank(self):
        with self.assertRaises(ConfigError):
            validate_name("   ", [])

    def test_trims_surrounding_space(self):
        self.assertEqual(validate_name("  Weed Hero  ", []), "Weed Hero")

    def test_rejects_duplicate_ignoring_case(self):
        existing = [Destination("Weed Hero", "/a")]
        with self.assertRaises(ConfigError):
            validate_name("weed hero", existing)

    def test_allows_keeping_own_name_when_editing(self):
        existing = [Destination("Weed Hero", "/a")]
        self.assertEqual(
            validate_name("Weed Hero", existing, original_name="Weed Hero"), "Weed Hero"
        )

    def test_rejects_overlong(self):
        with self.assertRaises(ConfigError):
            validate_name("x" * 200, [])


class ValidatePathTests(unittest.TestCase):
    def test_rejects_blank(self):
        with self.assertRaises(ConfigError):
            validate_path("")

    def test_rejects_relative_path(self):
        with self.assertRaises(ConfigError):
            validate_path("Broll")

    def test_accepts_absolute_path(self):
        expected = os.path.normpath(os.path.abspath(os.sep + "Videos"))
        self.assertEqual(validate_path(os.sep + "Videos"), expected)

    def test_rejects_illegal_characters(self):
        with self.assertRaises(ConfigError):
            validate_path(os.sep + "Videos" + os.sep + "bad?name")

    def test_ampersand_is_allowed(self):
        """The original .bat broke on 'Flea & Tick'; the GUI must not."""
        result = validate_path(os.sep + "BugMD" + os.sep + "Flea & Tick" + os.sep + "Broll")
        self.assertIn("Flea & Tick", result)


class ConfigMutationTests(unittest.TestCase):
    def setUp(self):
        self.config = Config()
        self.root = os.sep + "data"

    def _path(self, *parts: str) -> str:
        return os.path.join(self.root, *parts)

    def test_add_and_lookup(self):
        self.config.add("BugMD", self._path("bugmd"))
        self.assertEqual(self.config.names, ["BugMD"])
        self.assertIsNotNone(self.config.get("bugmd"))  # lookup is case-insensitive

    def test_add_rejects_duplicate(self):
        self.config.add("BugMD", self._path("bugmd"))
        with self.assertRaises(ConfigError):
            self.config.add("bugmd", self._path("other"))

    def test_update_renames_and_repoints(self):
        self.config.add("Old", self._path("old"))
        self.config.last_destination = "Old"
        self.config.update("Old", "New", self._path("new"))
        self.assertEqual(self.config.names, ["New"])
        self.assertEqual(self.config.get("New").path, os.path.normpath(self._path("new")))
        # A rename must follow through to the remembered selection.
        self.assertEqual(self.config.last_destination, "New")

    def test_update_unknown_destination(self):
        with self.assertRaises(ConfigError):
            self.config.update("Nope", "New", self._path("new"))

    def test_remove_clears_last_destination(self):
        self.config.add("BugMD", self._path("bugmd"))
        self.config.last_destination = "BugMD"
        self.config.remove("BugMD")
        self.assertEqual(self.config.destinations, [])
        self.assertIsNone(self.config.last_destination)

    def test_move_reorders(self):
        for name in ("A", "B", "C"):
            self.config.add(name, self._path(name))
        self.config.move("C", -1)
        self.assertEqual(self.config.names, ["A", "C", "B"])

    def test_move_clamps_at_edges(self):
        for name in ("A", "B"):
            self.config.add(name, self._path(name))
        self.config.move("A", -5)
        self.config.move("B", 5)
        self.assertEqual(self.config.names, ["A", "B"])

    def test_copy_is_detached(self):
        self.config.add("A", self._path("a"))
        clone = self.config.copy()
        clone.add("B", self._path("b"))
        self.assertEqual(self.config.names, ["A"])
        self.assertEqual(clone.names, ["A", "B"])


class ConfigPersistenceTests(unittest.TestCase):
    def setUp(self):
        self._temporary = TemporaryDirectory()
        self.path = Path(self._temporary.name) / "config.json"

    def tearDown(self):
        self._temporary.cleanup()

    def test_round_trip(self):
        config = Config()
        config.add("BugMD", os.sep + "bugmd")
        config.quality = "2160"
        config.setup_complete = True
        config.save(self.path)

        loaded = Config.load(self.path)
        self.assertEqual(loaded.names, ["BugMD"])
        self.assertEqual(loaded.quality, "2160")
        self.assertTrue(loaded.setup_complete)

    def test_missing_file_gives_defaults(self):
        loaded = Config.load(self.path)
        self.assertEqual(loaded.destinations, [])
        self.assertFalse(loaded.setup_complete)

    def test_corrupt_file_is_backed_up_not_fatal(self):
        self.path.write_text("{not json", encoding="utf-8")
        loaded = Config.load(self.path)
        self.assertEqual(loaded.destinations, [])
        self.assertTrue(self.path.with_suffix(".json.bak").exists())

    def test_unknown_quality_falls_back(self):
        self.path.write_text(json.dumps({"quality": "8000p"}), encoding="utf-8")
        self.assertEqual(Config.load(self.path).quality, "1080")

    def test_incomplete_entries_are_dropped(self):
        self.path.write_text(
            json.dumps(
                {
                    "destinations": [
                        {"name": "Good", "path": "/x"},
                        {"name": "", "path": "/y"},
                        {"name": "NoPath"},
                        "junk",
                        {"name": "GOOD", "path": "/dupe"},
                    ],
                    "setup_complete": True,
                }
            ),
            encoding="utf-8",
        )
        self.assertEqual(Config.load(self.path).names, ["Good"])

    def test_setup_incomplete_without_destinations(self):
        self.path.write_text(
            json.dumps({"destinations": [], "setup_complete": True}), encoding="utf-8"
        )
        self.assertFalse(Config.load(self.path).setup_complete)

    def test_save_is_atomic_leaving_no_temp_file(self):
        config = Config()
        config.add("A", os.sep + "a")
        config.save(self.path)
        self.assertFalse(self.path.with_suffix(".json.tmp").exists())


class DestinationTests(unittest.TestCase):
    def test_ensure_exists_creates_nested_folders(self):
        with TemporaryDirectory() as temporary:
            target = os.path.join(temporary, "one", "two", "Broll")
            destination = Destination("Nested", target)
            self.assertFalse(destination.exists)
            destination.ensure_exists()
            self.assertTrue(destination.exists)

    def test_ensure_exists_is_idempotent(self):
        with TemporaryDirectory() as temporary:
            destination = Destination("Here", temporary)
            destination.ensure_exists()
            destination.ensure_exists()
            self.assertTrue(destination.exists)


if __name__ == "__main__":
    unittest.main()
