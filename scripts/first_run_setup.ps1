param(
    [Parameter(Mandatory = $true)][string]$AppRoot,
    [string]$RuntimePythonW = "",
    [string]$DesktopExe = ""
)

$ErrorActionPreference = "SilentlyContinue"
$root = $AppRoot.TrimEnd('\', '/')
if (-not $DesktopExe) {
    $DesktopExe = Join-Path ([Environment]::GetFolderPath("Desktop")) "Vardi.exe"
}

$autoMarker = Join-Path $root ".vardi_autostart_configured"
$exeMarker = Join-Path $root ".vardi_desktop_exe_created"

# 1) Register Windows logon autostart (once)
if (-not (Test-Path -LiteralPath $autoMarker)) {
    try {
        if ($RuntimePythonW -and (Test-Path -LiteralPath $RuntimePythonW)) {
            $mainPy = Join-Path $root "main.py"
            $action = New-ScheduledTaskAction -Execute $RuntimePythonW -Argument "`"$mainPy`"" -WorkingDirectory $root
        } else {
            $batPath = Join-Path $root "CALISTIR.bat"
            $action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$batPath`"" -WorkingDirectory $root
        }
        $trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
        $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -StartWhenAvailable
        Unregister-ScheduledTask -TaskName "JarwisStartup" -Confirm:$false -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName "JarwisOmegaStartup" -Confirm:$false -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName "JarwisTelegramWatchdog" -Confirm:$false -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName "VardiStartup" -Confirm:$false -ErrorAction SilentlyContinue
        Register-ScheduledTask -TaskName "VardiStartup" -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null

        $watchdogPy = Join-Path $root "telegram_watchdog.py"
        if ((Test-Path -LiteralPath $watchdogPy) -and $RuntimePythonW -and (Test-Path -LiteralPath $RuntimePythonW)) {
            $wAction = New-ScheduledTaskAction -Execute $RuntimePythonW -Argument "`"$watchdogPy`"" -WorkingDirectory $root
            Register-ScheduledTask -TaskName "VardiTelegramWatchdog" -Action $wAction -Trigger $trigger -Settings $settings -Force | Out-Null
        }
        Set-Content -LiteralPath $autoMarker -Value "ok" -Encoding ASCII
    } catch {
    }
}

# 2) Build one-time desktop Vardi.exe launcher
if (-not (Test-Path -LiteralPath $exeMarker)) {
    if (-not (Test-Path -LiteralPath $DesktopExe)) {
        try {
            $csc = Get-ChildItem "$env:WINDIR\Microsoft.NET\Framework64" -Filter "csc.exe" -Recurse -ErrorAction SilentlyContinue |
                Select-Object -First 1 -ExpandProperty FullName
            if (-not $csc) {
                $csc = Get-ChildItem "$env:WINDIR\Microsoft.NET\Framework" -Filter "csc.exe" -Recurse -ErrorAction SilentlyContinue |
                    Select-Object -First 1 -ExpandProperty FullName
            }
            if ($csc) {
                $batEsc = (Join-Path $root "CALISTIR.bat").Replace('\', '\\')
                $dirEsc = $root.Replace('\', '\\')
                $ico = Join-Path $root "vardi_logo.ico"
                $cs = Join-Path $env:TEMP "vardi_launcher.cs"
                $code = @"
using System.Diagnostics;
class Program {
    static void Main() {
        ProcessStartInfo psi = new ProcessStartInfo("cmd.exe", "/c \"$batEsc\"");
        psi.WorkingDirectory = "$dirEsc";
        psi.CreateNoWindow = true;
        psi.UseShellExecute = false;
        Process.Start(psi);
    }
}
"@
                Set-Content -LiteralPath $cs -Value $code -Encoding UTF8
                $cscArgs = @("/nologo", "/target:winexe", "/out:$DesktopExe")
                if (Test-Path -LiteralPath $ico) {
                    $cscArgs += "/win32icon:$ico"
                }
                $cscArgs += $cs
                & $csc @cscArgs | Out-Null
                Remove-Item -LiteralPath $cs -Force -ErrorAction SilentlyContinue
            }
        } catch {
        }
    }
    if (Test-Path -LiteralPath $DesktopExe) {
        Set-Content -LiteralPath $exeMarker -Value "ok" -Encoding ASCII
    }
}
