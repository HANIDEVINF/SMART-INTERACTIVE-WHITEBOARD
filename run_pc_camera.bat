@echo off
REM SMART BOARD with the PC camera (built-in webcam = 0).
cd /d "%~dp0"
python main.py --camera 0
pause
