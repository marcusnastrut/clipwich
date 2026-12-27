@echo off
rem For your own scripts and programs. See API.md.
cd /d "%~dp0..\app"
if not exist ..\runtime\Scripts\python.exe (echo Run Repair.bat first. & pause & exit /b 1)
..\runtime\Scripts\python.exe api.py %*
pause
