@echo off
setlocal EnableExtensions
set "APPDIR=%~dp0dist_portable\JarwisOmega"
if not exist "%APPDIR%\JarwisOmega.exe" (
  echo [HATA] Guncel portable paket bulunamadi. Once build_exe.bat calistirin.
  pause
  exit /b 1
)
cd /d "%APPDIR%"
start "" "JarwisOmega.exe"
