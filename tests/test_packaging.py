"""Guards for the PyInstaller entry point.

PyInstaller runs the entry script as the top-level ``__main__`` module, so an
entry script containing relative imports dies at startup with "attempted
relative import with no known parent package". That is invisible until someone
builds and double-clicks the .exe, so it is pinned down here instead.
"""

from __future__ import annotations

import ast
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAUNCHER = ROOT / "launcher.py"
SPEC = ROOT / "VideoDownloader.spec"


class EntryPointTests(unittest.TestCase):
    def test_launcher_exists(self):
        self.assertTrue(LAUNCHER.is_file(), "launcher.py is the PyInstaller entry point")

    def test_launcher_has_no_relative_imports(self):
        tree = ast.parse(LAUNCHER.read_text(encoding="utf-8"))
        relative = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.level > 0
        ]
        self.assertEqual(
            relative, [], "the entry script cannot use relative imports"
        )

    def test_launcher_imports_when_run_as_a_top_level_script(self):
        """Execute it the way PyInstaller does: standalone, with no parent package.

        run_path with a run_name other than "__main__" evaluates every
        module-level import under exactly those conditions while leaving the
        ``if __name__ == "__main__"`` guard closed, so the GUI never opens.
        """
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "import runpy; runpy.run_path({!r}, run_name='import_check')".format(
                    str(LAUNCHER)
                ),
            ],
            capture_output=True,
            text=True,
            timeout=120,
            cwd=str(ROOT),
        )
        self.assertNotIn("attempted relative import", result.stderr)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_package_main_is_still_runnable_as_a_module(self):
        """run.bat uses `python -m video_downloader`, which must keep working."""
        tree = ast.parse((ROOT / "src" / "video_downloader" / "__main__.py").read_text("utf-8"))
        relative = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.level > 0
        ]
        # The package's own __main__ *should* use relative imports -- it is only
        # ever run as a module. This is the inverse of the launcher's rule.
        self.assertTrue(relative)

    def test_spec_does_not_point_at_the_package_main(self):
        spec = SPEC.read_text(encoding="utf-8")
        self.assertIn('"launcher.py"', spec)
        self.assertNotIn('"src/video_downloader/__main__.py"', spec)

    def test_spec_collects_our_package(self):
        spec = SPEC.read_text(encoding="utf-8")
        self.assertIn('collect_submodules("video_downloader")', spec)


if __name__ == "__main__":
    unittest.main()
