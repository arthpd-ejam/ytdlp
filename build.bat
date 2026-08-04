@echo off
REM Builds dist\VideoDownloader.exe -- a single self-contained file.
REM Run this on Windows with Python 3.9+ installed and on PATH.

setlocal
cd /d "%~dp0"

echo.
echo ============================================
echo   Building VideoDownloader.exe
echo ============================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo ERROR: Python was not found on PATH.
    echo Install it from https://www.python.org/downloads/windows/
    echo and tick "Add python.exe to PATH" during setup.
    echo.
    pause
    exit /b 1
)

if not exist ".venv" (
    echo Creating build environment...
    python -m venv .venv
    if errorlevel 1 (
        echo ERROR: Could not create the virtual environment.
        pause
        exit /b 1
    )
)

echo Installing dependencies...
call ".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
call ".venv\Scripts\python.exe" -m pip install -r requirements-build.txt --quiet
if errorlevel 1 (
    echo ERROR: Dependency installation failed.
    pause
    exit /b 1
)

echo Cleaning previous build...
if exist "build" rmdir /s /q "build"
if exist "dist" rmdir /s /q "dist"

echo Packaging...
call ".venv\Scripts\pyinstaller.exe" VideoDownloader.spec --noconfirm
if errorlevel 1 (
    echo.
    echo ERROR: The build failed. See the output above.
    pause
    exit /b 1
)

echo.
echo ============================================
echo   Done: dist\VideoDownloader.exe
echo ============================================
echo.
echo Copy that single file anywhere you like and run it.
echo.
pause
endlocal
