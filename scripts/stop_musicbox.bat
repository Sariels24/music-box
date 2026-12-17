@echo off
echo [MusicBox] Stopping MusicBox backend on port 8000...
set FOUND=0
for /f "tokens=5" %%a in ('netstat -aon ^| findstr ":8000 " ^| findstr "LISTENING"') do (
    set FOUND=1
    echo [MusicBox] Terminating PID %%a ...
    taskkill /PID %%a /T /F >nul 2>nul
)
if "%FOUND%"=="0" (
    echo [MusicBox] No running MusicBox process found on port 8000.
) else (
    echo [MusicBox] Stopped cleanly.
)
echo.
pause
