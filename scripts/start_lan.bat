@echo off
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
cd /d "%~dp0..\backend"
echo [MusicBox] Starting FastAPI + PWA server in LAN mode (0.0.0.0:8000)...
echo [MusicBox] Open on PC: http://127.0.0.1:8000
echo [MusicBox] Open on Phone (same Wi-Fi): check LAN IP inside Settings page.
echo.
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
pause
