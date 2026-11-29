@echo off
setlocal enabledelayedexpansion

cd /d "%~dp0"

echo ============================================
echo   Lamha - Push to GitHub (newup01, newup02, ...)
echo ============================================
echo.

rem ── Verify this folder is a Git repository ──────────────────────────────────
if not exist ".git" (
    echo ERROR: This folder is not a Git repository.
    pause
    exit /b 1
)

git rev-parse --is-inside-work-tree >nul 2>&1
if errorlevel 1 (
    echo ERROR: Git could not open the repository in this folder.
    pause
    exit /b 1
)

rem ── Read the newest commit message matching newupNN ────────────────────────
set "tmpLog=%TEMP%\lamha-newup-log-%RANDOM%.txt"
git log --format=%%s > "%tmpLog%"

set "lastMsg="
for /f "usebackq delims=" %%M in ("%tmpLog%") do (
    echo(%%M| findstr /r /c:"^newup[0-9][0-9]*$" >nul
    if not errorlevel 1 (
        set "lastMsg=%%M"
        goto :foundLast
    )
)
:foundLast
if exist "%tmpLog%" del "%tmpLog%" >nul 2>&1

if defined lastMsg (
    set "num=%lastMsg:newup=%"
    for /f "delims=0" %%N in ("!num!") do set "dec=%%N"
    if not defined dec set "dec=0"
    set /a next=!dec!+1
) else (
    set /a next=1
)

set "tag=!next!"
if !next! LSS 10 set "tag=0!next!"

echo Next commit message: newup!tag!
echo.

rem ── Stage, commit and push ──────────────────────────────────────────────────
git add -A
if errorlevel 1 goto :fail

rem --allow-empty keeps the newupNN sequence increasing on every run --
git commit --allow-empty -m "newup!tag!"
if errorlevel 1 goto :fail

git push -u origin HEAD
if errorlevel 1 goto :fail

echo.
echo Done. Pushed successfully with message: newup!tag!
pause
exit /b 0

:fail
echo.
echo ERROR: Push failed. Check the Git output above and your credentials.
pause
exit /b 1
