@echo off
echo [MusicBox] Packing clean shareable ZIP (excluding data, .git, .venv, node_modules)...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0pack_zip.ps1"
echo.
pause
