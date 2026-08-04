@echo off
cd /d C:\yt-dlp

:again
set /p "url=Paste YouTube URL: "

"C:\yt-dlp\yt-dlp.exe" -f "bv*[ext=mp4][height<=1080]+ba[ext=m4a]/b[ext=mp4]" --merge-output-format mp4 "%url%"

@echo off
setlocal

:MENU
echo.
echo.
echo.
echo =====================================
echo        SELECT A DESTINATION
echo =====================================
echo.
echo  1. Essential Pest Control
echo  2. Weed Hero
echo  3. Flea And Tick
echo  4. Vamoose
echo  5. No Buzz Zone
echo  6. Pest Blaster Spray
echo  7. Squito Stickers
echo  8. BugMD (MAIN)
echo.

set /p "CHOICE=: "

if "%CHOICE%"=="1" set "BRAND=Essential Pest Control" & set "DESTINATION=D:\BugMD\EPC\Broll" & goto Selected
if "%CHOICE%"=="2" set "BRAND=Weed Hero" & set "DESTINATION=D:\BugMD\WeedHero\Broll" & goto Selected
if "%CHOICE%"=="3" set "BRAND=Flea And Tick" & set "DESTINATION=D:\BugMD\Flea & Tick\Broll" & goto Selected
if "%CHOICE%"=="4" set "BRAND=Vamoose" & set "DESTINATION=D:\BugMD\VMS\Brolls" & goto Selected
if "%CHOICE%"=="5" set "BRAND=No Buzz Zone" & set "DESTINATION=D:\BugMD\NBZ\Broll" & goto Selected
if "%CHOICE%"=="6" set "BRAND=Pest Blaster Spray" & set "DESTINATION=D:\BugMD\Pest Blaster Spray\Broll" & goto Selected
if "%CHOICE%"=="7" set "BRAND=Squito Stickers" & set "DESTINATION=D:\BugMD\Squito Stickers\Brolls" & goto Selected
if "%CHOICE%"=="8" set "BRAND=BugMD (MAIN)" & set "DESTINATION=D:\BugMD" & goto Selected

echo.
echo Invalid selection. Please choose a number from 1 to 8.
pause
goto MENU

:Selected

@echo off
setlocal EnableDelayedExpansion

set "DOWNLOAD_DIR=C:\yt-dlp"
for /f "delims=" %%F in ('dir "%DOWNLOAD_DIR%" /b /a-d /o-d') do (
    set "LATEST_FILE=%%F"
    goto MoveFile
)

echo No files found.
pause
exit /b

:MoveFile

move "%DOWNLOAD_DIR%\%LATEST_FILE%" "%DESTINATION%"

echo.
echo Video saved to %BRAND% folder
echo.
echo.
echo.
echo.
echo.
pause

cls
echo.
goto again