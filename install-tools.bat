@echo off
cd /d "%~dp0"
title Clipwich - installing tools
where winget >nul 2>nul || (echo winget not found. Install "App Installer" from the Microsoft Store, then run this again. & pause & exit /b 1)

echo [1/3] Installing or updating the tools. Messages about no newer version are fine.
for %%P in (Python.Python.3.12 Gyan.FFmpeg DenoLand.Deno Ollama.Ollama Microsoft.VCRedist.2015+.x64) do (
  echo   %%P
  winget install -e --id %%P --silent --accept-source-agreements --accept-package-agreements
)

echo [2/3] Preparing Python...
rem The first 9.x installers kept Python in "runtime".
if exist runtime if not exist .venv move runtime .venv >nul 2>nul
set "PY=py -3.12"
%PY% --version >nul 2>nul || set PY="%LocalAppData%\Programs\Python\Python312\python.exe"
%PY% -m venv .venv || (echo Python is not ready. Close this window, then run install-tools.bat in the Clipwich folder. & pause & exit /b 1)
.venv\Scripts\python -m pip install -q -U pip
.venv\Scripts\python -m pip install -U -r requirements.txt || (echo Package install failed. Check your internet, then run install-tools.bat in the Clipwich folder. & pause & exit /b 1)

echo [3/3] Getting the AI model (about 9 GB, skipped if you already have it)...
set "OLLAMA=%LocalAppData%\Programs\Ollama\ollama.exe"
if not exist "%OLLAMA%" set "OLLAMA=ollama"
"%OLLAMA%" pull qwen3:14b || echo   Not downloaded now. The app will fetch it the first time.

echo.
echo Done. This window closes in a few seconds.
timeout /t 5 >nul
exit /b 0
