@echo off
cd /d "%~dp0"
rem Same app, but this window stays open and shows errors.
.venv\Scripts\python.exe app.py
pause
