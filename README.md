# Video Downloader

A Windows desktop app for downloading videos with yt-dlp. It replaces
`original/video_downloader.bat` with a GUI: paste URLs, pick a destination
from your own list of folders, click Download.

Destinations are **not** hardcoded. The first time you run it, a setup screen
asks you to name each folder you download into and point it at a directory.
You can add, edit, reorder and remove destinations at any time afterwards.

## Building the .exe

On a Windows machine with [Python 3.9+](https://www.python.org/downloads/windows/)
installed (tick **Add python.exe to PATH** during setup):

```
build.bat
```

That creates a build environment, installs the dependencies, and produces a
single self-contained file:

```
dist\VideoDownloader.exe
```

Copy that one file anywhere. Nothing else needs to be installed alongside it.

To run from source instead of building, use `run.bat`.

## First run

1. The setup screen opens with an empty destination list.
2. For each folder you download into, click **Add...**, type a **Name**
   (whatever you want to call it) and paste or browse to the **Folder**.
   The folder is created if it doesn't exist yet.
3. Optionally click **Download ffmpeg** — see below.
4. Click **Finish setup**.

Settings live in `%APPDATA%\VideoDownloader\config.json`, not next to the
.exe, so you can replace the .exe without losing your destinations.

## Daily use

1. Paste one or more URLs into the box (one per line).
2. Choose a destination and a quality.
3. Click **Download**.

Files land directly in the destination folder. Progress, speed and ETA show
while the download runs, and the Activity pane logs what happened.

Use **Manage...** to add, edit, reorder or remove destinations later.

## About the prerequisites

**yt-dlp is bundled inside the .exe.** You no longer need `yt-dlp.exe` sitting
in `C:\yt-dlp` — the app carries its own copy as a library.

**ffmpeg is the one external piece.** It merges the separate high-quality
video and audio streams YouTube serves into a single MP4. Without it,
downloads fall back to whatever YouTube offers as one combined file, which
caps out around 720p. The setup screen has a **Download ffmpeg** button that
fetches a build and stores it in `%APPDATA%\VideoDownloader\ffmpeg`. If you
already have ffmpeg, use **I already have it...** to point at its `bin`
folder.

## Quality options

| Option | What it does |
| --- | --- |
| 1080p (recommended) | Matches the original script's setting |
| 2160p / 1440p / 720p / 480p | Height caps |
| Best available | No cap — can be very large |
| Audio only (m4a) | Extracts the audio track |

Each option falls back gracefully if a video isn't available at that quality.

## What changed from the batch file

The original worked like this: download into `C:\yt-dlp`, show a menu of eight
hardcoded brands, then move the newest file in `C:\yt-dlp` to the matching
folder. A few things came out of that in the rewrite:

- **Destinations are yours now.** The eight brands were baked into the script;
  changing one meant editing batch code. They're now data you manage in the UI.
- **`Flea & Tick` was broken.** In batch, the unescaped `&` in
  `D:\BugMD\Flea & Tick\Broll` split the command line, so that option set the
  destination to `D:\BugMD\Flea ` and tried to run ` Tick\Broll` as a command.
  Paths are just strings here, and there's a regression test for that exact
  path.
- **No more "move the newest file".** Picking the most recently modified file
  in `C:\yt-dlp` is a guess — a failed download or a leftover `.part` fragment
  could get moved into a brand folder instead of the video. Downloads now go
  straight into the destination.
- **Failures are visible.** The batch script moved *something* whether or not
  the download succeeded. Each URL now reports success or failure with the
  reason.
- **Several URLs at a time**, instead of one loop pass each.
- **`setlocal` without `endlocal`** ran on every loop iteration in the
  original, which eventually hits cmd's nesting limit in a long session.

## Development

```
python -m unittest discover -s tests     # 67 unit tests
xvfb-run -a python tests/smoke_gui.py    # headless GUI construction test
```

Layout:

| Path | Purpose |
| --- | --- |
| `launcher.py` | PyInstaller entry point (see note below) |
| `src/video_downloader/config.py` | Destinations, validation, JSON persistence |
| `src/video_downloader/downloader.py` | Format selection, threaded yt-dlp worker |
| `src/video_downloader/ffmpeg_tools.py` | Finding and fetching ffmpeg |
| `src/video_downloader/ui_app.py` | Main window |
| `src/video_downloader/ui_wizard.py` | First-run setup / Settings |
| `src/video_downloader/ui_destinations.py` | Destination table and add/edit dialog |
| `original/video_downloader.bat` | The original script, kept for reference |

Downloads run on a worker thread and report back through a queue that the Tk
main loop drains, since Tk widgets can only be touched from the main thread.

`launcher.py` exists because PyInstaller executes the entry script as the
top-level `__main__` module rather than as a member of its package, so relative
imports in it fail with *"attempted relative import with no known parent
package"* — at .exe startup, not at build time. The launcher imports the
package absolutely and hands off. Build via `VideoDownloader.spec` (as
`build.bat` does); pointing PyInstaller straight at
`src/video_downloader/__main__.py` reintroduces the crash.
`tests/test_packaging.py` guards this.

## Troubleshooting

**"ffmpeg not found" in the status bar** — click **Manage...**, then
**Download ffmpeg**.

**A destination shows "missing"** — the folder doesn't exist. Common when it
lives on an external drive that isn't plugged in. The app creates it on
download if it can; if the drive is absent, the download fails with an error
rather than saving somewhere unexpected.

**Nothing happens on double-click** — check
`%APPDATA%\VideoDownloader\video-downloader.log`. The .exe is a windowed
build with no console, so startup errors go to that file.

**Downloads suddenly fail for every video** — YouTube changes break yt-dlp
periodically. Rebuild with `build.bat`, which pulls the current release.
