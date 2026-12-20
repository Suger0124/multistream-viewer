@echo off
setlocal
cd /d "%~dp0"

echo [1/4] Preparing Python virtual environment...
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
    if errorlevel 1 (
        echo ERROR: Python 3 is required to build.
        exit /b 1
    )
)

echo [2/4] Installing build tools (PyInstaller)...
".venv\Scripts\python.exe" -m pip install --upgrade --quiet -r requirements-build.txt
if errorlevel 1 (
    echo ERROR: Failed to install PyInstaller.
    exit /b 1
)

echo [3/4] Building dist\MultiStreamViewer\ (onedir)...
".venv\Scripts\pyinstaller.exe" --noconfirm --clean MultiStreamViewer.spec
if errorlevel 1 (
    echo ERROR: PyInstaller build failed.
    exit /b 1
)

echo [4/4] Building Windows installer with Inno Setup 6 (if installed)...
set "ISCC="
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"

if defined ISCC (
    "%ISCC%" installer.iss
    if errorlevel 1 (
        echo ERROR: Inno Setup build failed.
        exit /b 1
    )
    echo.
    echo Build succeeded: "%~dp0dist\MultiStreamViewer-Setup-*.exe"
) else (
    echo Inno Setup 6 not found. App built at: "%~dp0dist\MultiStreamViewer\MultiStreamViewer.exe"
)
endlocal
