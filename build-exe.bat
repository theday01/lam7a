@echo off
setlocal enabledelayedexpansion

echo ============================================
echo   Lamha Desktop - Automated EXE Builder
echo ============================================
echo.

cd /d "%~dp0"

echo [0/4] Ensuring yt-dlp is up to date...
python -m pip install -U yt-dlp --quiet
if errorlevel 1 (
    echo WARNING: Could not update yt-dlp. Continuing anyway...
)
echo.

echo [1/4] Building Python engine (lamha-engine.exe)...
pushd engine
set "PYTHONPATH=%CD%"
python -m PyInstaller lamha-engine.spec --noconfirm --clean
popd
if not exist "engine\dist\lamha-engine.exe" (
    echo ERROR: Failed to build engine\dist\lamha-engine.exe
    pause
    exit /b 1
)
echo OK: lamha-engine.exe built.
echo.

echo [2/4] Staging engine-dist binaries...
call node scripts/prepare-engine-dist.mjs
if errorlevel 1 (
    echo ERROR: Failed to stage engine-dist.
    pause
    exit /b 1
)
echo.

echo [3/4] Building frontend and Electron main process...
call npm run build
if errorlevel 1 (
    echo ERROR: npm run build failed.
    pause
    exit /b 1
)
echo.

echo [4/4] Packaging Windows installer (Lamha Setup EXE)...
set "OUT_DIR=F:\lamha-release"
if exist "%OUT_DIR%" (
    rmdir /s /q "%OUT_DIR%" >nul 2>&1
    if exist "%OUT_DIR%" (
        set "OUT_DIR=F:\lamha-release-%RANDOM%"
    )
)
call npx electron-builder --win --config.directories.output="%OUT_DIR%"
if errorlevel 1 (
    echo ERROR: electron-builder failed. Make sure Lamha.exe is closed and disk space is available.
    pause
    exit /b 1
)

echo.
echo ============================================
echo   BUILD COMPLETE!
echo.
echo   Installer (EXE setup):
echo     %OUT_DIR%\Lamha Setup 0.1.0.exe
echo.
echo   Portable (no install needed):
echo     %OUT_DIR%\win-unpacked\Lamha.exe
echo.
echo   Output folder:
echo     %OUT_DIR%\
echo ============================================
echo.
pause
