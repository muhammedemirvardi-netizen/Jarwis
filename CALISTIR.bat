@echo off
set "APPDIR=%~dp0dist_ready\JarwisOmega"
if not exist "%APPDIR%\JarwisOmega.exe" set "APPDIR=%~dp0dist_fixed\JarwisOmega"
if not exist "%APPDIR%\JarwisOmega.exe" set "APPDIR=%~dp0dist\JarwisOmega"
cd /d "%APPDIR%"
if not exist "JarwisOmega.exe" (
  echo [HATA] Once build_exe.bat calistirin.
  pause
  exit /b 1
)
start "" "JarwisOmega.exe"
