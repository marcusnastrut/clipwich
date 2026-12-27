@echo off
rem Opens Clipwich with a second window that shows errors. Use this if Clipwich doesn't open.
cd /d "%~dp0..\app"
if not exist ..\runtime\Scripts\python.exe (echo Run Repair.bat first. & pause & exit /b 1)
..\runtime\Scripts\python.exe app.py
pause
