@echo off
setlocal EnableExtensions
title VARDI v1.2
set "APPROOT=%~dp0"
set "RUNTIME=%LOCALAPPDATA%\Vardi\Runtime\Scripts\pythonw.exe"
if not exist "%RUNTIME%" set "RUNTIME=%LOCALAPPDATA%\JarwisOmega\Runtime\Scripts\pythonw.exe"
set "DESKTOP_EXE=%USERPROFILE%\Desktop\Vardi.exe"
set "SETUP_PS=%APPROOT%scripts\first_run_setup.ps1"

if exist "%SETUP_PS%" (
  if not exist "%APPROOT%.vardi_autostart_configured" (
    powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%SETUP_PS%" -AppRoot "%APPROOT%." -RuntimePythonW "%RUNTIME%" -DesktopExe "%DESKTOP_EXE%"
  ) else if not exist "%APPROOT%.vardi_desktop_exe_created" (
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

set "APPDIR=%~dp0dist_portable_local\Vardi"
if not exist "%APPDIR%\Vardi.exe" set "APPDIR=%~dp0dist_portable\Vardi"
if not exist "%APPDIR%\Vardi.exe" (
  echo [HATA] Python calisma ortami veya tasinabilir paket bulunamadi.
  echo Kurulum icin: pip install -r requirements.txt
  pause
  exit /b 1
)
cd /d "%APPDIR%"
start "" "Vardi.exe"
