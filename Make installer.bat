@echo off
cd /d "%~dp0"
title Build Clipwich installer
set "ISCC="
for %%D in ("%LocalAppData%\Programs\Inno Setup 6" "%ProgramFiles(x86)%\Inno Setup 6" "%ProgramFiles%\Inno Setup 6") do if exist "%%~D\ISCC.exe" set "ISCC=%%~D\ISCC.exe"
if not defined ISCC (
  echo Installing Inno Setup, the free tool that builds installers...
  winget install -e --id JRSoftware.InnoSetup --silent --accept-source-agreements --accept-package-agreements
  for %%D in ("%LocalAppData%\Programs\Inno Setup 6" "%ProgramFiles(x86)%\Inno Setup 6" "%ProgramFiles%\Inno Setup 6") do if exist "%%~D\ISCC.exe" set "ISCC=%%~D\ISCC.exe"
)
if not defined ISCC (echo Could not find Inno Setup. Install it from jrsoftware.org, then run this again. & pause & exit /b 1)
"%ISCC%" installer\clipwich.iss || (echo The build failed. Send me the text above. & pause & exit /b 1)
echo.
echo Done. Your installer is Clipwich-Setup.exe, in this folder.
explorer /select,"%~dp0Clipwich-Setup.exe"
pause
