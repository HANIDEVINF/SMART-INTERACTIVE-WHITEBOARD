@echo off
REM SMART BOARD with a Dahua / Alhua IP camera. Double-click, type the camera IP; the app asks for the password.
cd /d "%~dp0"
set /p IP=Camera IP address (e.g. 192.168.1.108): 
python main.py --dahua %IP%
pause
