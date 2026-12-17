@echo off
REM Xpad launcher. Double-click after installing Python, vgamepad and ViGEmBus.
setlocal
cd /d "%~dp0"
where python >nul 2>nul || (echo Python not found on PATH. & pause & exit /b 1)
python xpad_daemon.py --spawn-iproxy --verbose %*
pause
