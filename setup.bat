@echo off
cd /d "%~dp0"
title Clipwich setup
where winget >nul 2>nul || (echo winget not found. Install "App Installer" from the Microsoft Store. & pause & exit /b 1)

echo [1/4] Installing or updating the tools. Messages about no newer version are fine.
for %%P in (Python.Python.3.12 Gyan.FFmpeg DenoLand.Deno Ollama.Ollama Microsoft.VCRedist.2015+.x64) do (
  echo   %%P
  winget install -e --id %%P --silent --accept-source-agreements --accept-package-agreements
)

echo [2/4] Preparing Python...
set "PY=py -3.12"
%PY% --version >nul 2>nul || set PY="%LocalAppData%\Programs\Python\Python312\python.exe"
%PY% -m venv .venv || (echo Python is not ready. Close this window and run setup.bat again. & pause & exit /b 1)
.venv\Scripts\python -m pip install -q -U pip
.venv\Scripts\python -m pip install -U -r requirements.txt || (echo Package install failed. Check your internet and run setup.bat again. & pause & exit /b 1)

echo [3/4] Getting the AI model (skipped if you already have it)...
set "OLLAMA=%LocalAppData%\Programs\Ollama\ollama.exe"
if not exist "%OLLAMA%" set "OLLAMA=ollama"
"%OLLAMA%" pull qwen3:14b || echo   Not downloaded now. The app will fetch it the first time.

echo [4/4] Adding a desktop shortcut...
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Clipwich.lnk');$s.TargetPath='%~dp0.venv\Scripts\pythonw.exe';$s.Arguments='app.py';$s.WorkingDirectory='%~dp0.';$s.IconLocation='%~dp0icon.ico';$s.Save();Remove-Item ([Environment]::GetFolderPath('Desktop')+'\My Clipper.lnk') -ErrorAction SilentlyContinue"

echo.
echo Setup done. Open Clipwich from your desktop, or with app.bat.
pause
