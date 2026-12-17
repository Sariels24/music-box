@echo off
echo [MusicBox] Launching QQ Music QR login browser...
echo [MusicBox] Please scan the QR code in the Chrome/Edge window that opens.
echo.
"%USERPROFILE%\.local\bin\qqmusic-mcp.exe" login --login-timeout 600
set EXIT_CODE=%ERRORLEVEL%
echo.
if %EXIT_CODE% EQU 0 (
    echo [MusicBox] Login succeeded! Session saved with Windows DPAPI.
) else (
    echo [MusicBox] Login exited with error code %EXIT_CODE%.
)
echo.
pause
