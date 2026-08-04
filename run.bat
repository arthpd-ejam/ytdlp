@echo off
REM Runs the downloader straight from source, without building an .exe.
REM Handy for testing changes. End users should just run VideoDownloader.exe.

setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo ERROR: Python was not found on PATH.
    pause
    exit /b 1
)

if not exist ".venv" (
    echo First run - creating environment...
    python -m venv .venv
    call ".venv\Scripts\python.exe" -m pip install -r requirements.txt --quiet
)

set "PYTHONPATH=%~dp0src"
call ".venv\Scripts\pythonw.exe" -m video_downloader
endlocal
