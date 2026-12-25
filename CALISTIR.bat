@echo off
setlocal EnableExtensions
title JARWIS v1.0
set "APPROOT=%~dp0"
set "RUNTIME=%LOCALAPPDATA%\JarwisOmega\Runtime\Scripts\pythonw.exe"
set "DESKTOP_EXE=%USERPROFILE%\Desktop\Jarwis.exe"
set "EXE_MARKER=%APPROOT%.jarwis_desktop_exe_created"
set "AUTOSTART_MARKER=%APPROOT%.jarwis_autostart_configured"

:: 1) Ilk calistirmada Windows acilisinda otomatik baslatmayi kur (bir kez)
if not exist "%AUTOSTART_MARKER%" (
  powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "$root = $env:APPROOT.TrimEnd('\'); " ^
    "$pyw = $env:RUNTIME; " ^
    "if (Test-Path -LiteralPath $pyw) { " ^
    "  $action = New-ScheduledTaskAction -Execute $pyw -Argument ('\"' + (Join-Path $root 'main.py') + '\"') -WorkingDirectory $root; " ^
    "} else { " ^
    "  $action = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument ('/c \"' + (Join-Path $root 'CALISTIR.bat') + '\"') -WorkingDirectory $root; " ^
    "} " ^
    "$trigger = New-ScheduledTaskTrigger -AtLogOn -User ($env:USERDOMAIN + '\' + $env:USERNAME); " ^
    "$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -StartWhenAvailable; " ^
    "try { Unregister-ScheduledTask -TaskName 'JarwisOmegaStartup' -Confirm:$false -ErrorAction SilentlyContinue } catch {}; " ^
    "try { Register-ScheduledTask -TaskName 'JarwisStartup' -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null } catch {}; " ^
    "if ((Test-Path -LiteralPath (Join-Path $root 'telegram_watchdog.py')) -and (Test-Path -LiteralPath $pyw)) { " ^
    "  $wAction = New-ScheduledTaskAction -Execute $pyw -Argument ('\"' + (Join-Path $root 'telegram_watchdog.py') + '\"') -WorkingDirectory $root; " ^
    "  try { Register-ScheduledTask -TaskName 'JarwisTelegramWatchdog' -Action $wAction -Trigger $trigger -Settings $settings -Force | Out-Null } catch {} " ^
    "}" >nul 2>nul
  >"%AUTOSTART_MARKER%" echo ok
)

:: 2) Ilk calistirmada masaustune tek seferlik Jarwis.exe olustur
if not exist "%EXE_MARKER%" (
  if not exist "%DESKTOP_EXE%" (
    powershell -NoProfile -ExecutionPolicy Bypass -Command ^
      "$root = $env:APPROOT.TrimEnd('\'); " ^
      "$outExe = $env:DESKTOP_EXE; " ^
      "$ico = Join-Path $root 'jarwis_logo.ico'; " ^
      "$csc = Get-ChildItem \"$env:WINDIR\Microsoft.NET\Framework64\" -Filter 'csc.exe' -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName; " ^
      "if (-not $csc) { $csc = Get-ChildItem \"$env:WINDIR\Microsoft.NET\Framework\" -Filter 'csc.exe' -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName }; " ^
      "if ($csc) { " ^
      "  $batEsc = (Join-Path $root 'CALISTIR.bat').Replace('\','\\'); " ^
      "  $dirEsc = $root.Replace('\','\\'); " ^
      "  $cs = Join-Path $env:TEMP 'jarwis_launcher.cs'; " ^
      "  $code = 'using System.Diagnostics; class Program { static void Main() { var psi = new ProcessStartInfo(\"cmd.exe\", \"/c \\\"' + $batEsc + '\\\"\"); psi.WorkingDirectory = \"' + $dirEsc + '\"; psi.CreateNoWindow = true; psi.UseShellExecute = false; Process.Start(psi); } }'; " ^
      "  Set-Content -LiteralPath $cs -Value $code -Encoding UTF8; " ^
      "  $args = @('/nologo','/target:winexe',('/out:' + $outExe)); " ^
      "  if (Test-Path -LiteralPath $ico) { $args += ('/win32icon:' + $ico) }; " ^
      "  $args += $cs; " ^
      "  & $csc @args | Out-Null; " ^
      "  Remove-Item -LiteralPath $cs -Force -ErrorAction SilentlyContinue; " ^
      "}" >nul 2>nul
  )
  >"%EXE_MARKER%" echo ok
)

:: 3) JARWIS'i baslat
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
