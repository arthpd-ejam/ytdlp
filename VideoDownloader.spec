# PyInstaller spec for Video Downloader.
#
# Build with:  pyinstaller VideoDownloader.spec --noconfirm
# or just run build.bat, which sets up the venv first.

from PyInstaller.utils.hooks import collect_all, collect_submodules

# yt-dlp resolves its extractors lazily, so PyInstaller's static analysis
# misses most of them. Collect the whole package explicitly.
ytdlp_datas, ytdlp_binaries, ytdlp_hiddenimports = collect_all("yt_dlp")

block_cipher = None

a = Analysis(
    # launcher.py, not the package's __main__.py: PyInstaller runs the entry
    # script as top-level __main__, where relative imports have no parent
    # package to resolve against.
    ["launcher.py"],
    pathex=["src"],
    binaries=ytdlp_binaries,
    datas=ytdlp_datas,
    hiddenimports=ytdlp_hiddenimports + collect_submodules("video_downloader"),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Trims tens of MB; none of these are used.
        "matplotlib",
        "numpy",
        "pandas",
        "PIL",
        "pytest",
        "setuptools",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="VideoDownloader",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    # No console window -- this is a GUI app.
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/icon.ico" if __import__("os").path.exists("assets/icon.ico") else None,
)
