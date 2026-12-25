@echo off
setlocal EnableExtensions
title JARWIS v1.2
set "APPROOT=%~dp0"
set "RUNTIME=%LOCALAPPDATA%\JarwisOmega\Runtime\Scripts\pythonw.exe"
set "DESKTOP_EXE=%USERPROFILE%\Desktop\Jarwis.exe"
set "SETUP_PS=%APPROOT%scripts\first_run_setup.ps1"

if exist "%SETUP_PS%" (
  if not exist "%APPROOT%.jarwis_autostart_configured" (
    powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%SETUP_PS%" -AppRoot "%APPROOT%." -RuntimePythonW "%RUNTIME%" -DesktopExe "%DESKTOP_EXE%"
  ) else if not exist "%APPROOT%.jarwis_desktop_exe_created" (
    powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%SETUP_PS%" -AppRoot "%APPROOT%." -RuntimePythonW "%RUNTIME%" -DesktopExe "%DESKTOP_EXE%"
  )
)

if exist "%RUNTIME%" (
  cd /d "%APPROOT%"
  start "" "%RUNTIME%" "%APPROOT%main.py"
  exit /b 0
)

where pythonw >nul 2>nul
if %errorlevel%==0 (
  cd /d "%APPROOT%"
  start "" pythonw "%APPROOT%main.py"
  exit /b 0
)

set "APPDIR=%~dp0dist_portable_local\Jarwis"
if not exist "%APPDIR%\Jarwis.exe" set "APPDIR=%~dp0dist_portable\Jarwis"
if not exist "%APPDIR%\Jarwis.exe" (
  echo [HATA] Python calisma ortami veya tasinabilir paket bulunamadi.
  echo Kurulum icin: pip install -r requirements.txt
  pause
  exit /b 1
)
cd /d "%APPDIR%"
start "" "Jarwis.exe"
