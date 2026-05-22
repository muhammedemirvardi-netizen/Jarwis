@echo off
cd /d "%~dp0dist\JarwisOmega"
if not exist "JarwisOmega.exe" (
  echo [HATA] Once build_exe.bat calistirin.
  pause
  exit /b 1
)
start "" "JarwisOmega.exe"
