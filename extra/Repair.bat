@echo off
rem Installs or repairs everything Clipwich needs. The installer runs this by itself.
cd /d "%~dp0.."
title Clipwich - installing tools
where winget >nul 2>nul || (echo winget not found. Install "App Installer" from the Microsoft Store, then run this again. & pause & exit /b 1)

echo [1/3] Installing or updating the tools. Messages about no newer version are fine.
for %%P in (Python.Python.3.12 Gyan.FFmpeg DenoLand.Deno Ollama.Ollama Microsoft.VCRedist.2015+.x64) do (
  echo   %%P
  winget install -e --id %%P --silent --accept-source-agreements --accept-package-agreements
)

echo [2/3] Preparing Python...
rem Versions before 9.0 kept Python in .venv. Moving it saves downloading the packages again.
if exist .venv if not exist runtime move .venv runtime >nul 2>nul
set "PY=py -3.12"
%PY% --version >nul 2>nul || set PY="%LocalAppData%\Programs\Python\Python312\python.exe"
%PY% -m venv runtime || (echo Python is not ready. Close Clipwich and this window, then run Repair.bat again. & pause & exit /b 1)
runtime\Scripts\python -m pip install -q -U pip
runtime\Scripts\python -m pip install -U -r app\requirements.txt || (echo Package install failed. Check your internet, then run Repair.bat again. & pause & exit /b 1)
if exist .venv rmdir /s /q .venv

echo [3/3] Getting the AI model (about 9 GB, skipped if you already have it)...
set "OLLAMA=%LocalAppData%\Programs\Ollama\ollama.exe"
if not exist "%OLLAMA%" set "OLLAMA=ollama"
"%OLLAMA%" pull qwen3:14b || echo   Not downloaded now. The app will fetch it the first time.

echo.
echo Done.
if "%~1"=="setup" (timeout /t 4 >nul) else pause
exit /b 0
