@echo off
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
cd /d "%~dp0..\backend"
echo [MusicBox] Starting FastAPI backend on http://127.0.0.1:8000 ...
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
pause
