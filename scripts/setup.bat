@echo off
set "PATH=%USERPROFILE%\.local\bin;%ProgramFiles%\nodejs;%PATH%"
echo ================================================
echo   MusicBox - One-Click Setup (Windows 10/11)
echo ================================================
echo.
where uv >nul 2>nul
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] uv is not installed. Please run in PowerShell:
    echo         winget install astral-sh.uv OpenJS.NodeJS.LTS
    echo         Then close and reopen this script.
    pause
    exit /b 1
)
where npm.cmd >nul 2>nul
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Node.js / npm is not installed. Please run in PowerShell:
    echo         winget install OpenJS.NodeJS.LTS
    echo         Then close and reopen this script.
    pause
    exit /b 1
)
echo [1/3] Installing qqmusic-mcp (Python 3.12 via uv)...
uv tool install --python 3.12 --force "https://github.com/baoozak/qqmusic-mcp/archive/refs/heads/main.zip"
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Failed to install qqmusic-mcp.
    pause
    exit /b 1
)
echo.
echo [2/3] Setting up backend Python 3.12 virtual environment...
cd /d "%~dp0..\backend"
uv sync --python 3.12
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Backend dependency sync failed.
    pause
    exit /b 1
)
echo.
echo [3/3] Installing frontend packages and building web UI...
cd /d "%~dp0..\frontend"
call npm.cmd install
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] npm install failed.
    pause
    exit /b 1
)
call npm.cmd run build
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Frontend build failed.
    pause
    exit /b 1
)
echo.
echo ================================================
echo   Setup Complete!
echo   Next steps:
echo     1. Run scripts\login_qqmusic.bat to scan QR
echo     2. Run scripts\start_backend.bat (or start_lan.bat)
echo     3. Open http://127.0.0.1:8000 in your browser
echo ================================================
pause
