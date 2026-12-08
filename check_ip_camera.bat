@echo off
REM Opens the IP camera and shows the live picture + real fps.  s = snapshot, q = quit.
cd /d "%~dp0"
set /p IP=Camera IP address (e.g. 192.168.1.108): 
python tools\camera_check.py --dahua %IP%
pause
