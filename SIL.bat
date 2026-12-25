@echo off
setlocal EnableExtensions DisableDelayedExpansion
title JARWIS v1.2 - Tamamen Silme
color 0C

set "APPROOT=%~dp0"
set "TARGET_DIR=%APPROOT%"
if "%TARGET_DIR:~-1%"=="\" set "TARGET_DIR=%TARGET_DIR:~0,-1%"

if not defined TARGET_DIR (
  echo [HATA] Hedef klasor belirlenemedi.
  pause
  exit /b 1
)
if "%TARGET_DIR:~2,1%"=="" (
  echo [HATA] Surucu koku guvenlik nedeniyle silinemez: %TARGET_DIR%
  pause
  exit /b 1
)

set "JARWIS_BAT_PATH=%~f0"
set "JARWIS_TARGET_DIR=%TARGET_DIR%"

powershell -NoProfile -ExecutionPolicy Bypass -Command "$lines = Get-Content -LiteralPath $env:JARWIS_BAT_PATH -Encoding UTF8; $idx = [Array]::IndexOf($lines, '::#PS_START#'); if ($idx -lt 0) { exit 2 }; $sb = [scriptblock]::Create(($lines[($idx + 1)..($lines.Length - 1)] -join [Environment]::NewLine)); & $sb -Phase Validate"
if errorlevel 1 (
  echo.
  echo [HATA] Guvenlik kontrolu gecilemedi. Bu klasor korunuyor: %TARGET_DIR%
  pause
  exit /b 1
)

cls
echo.
echo ================================================================
echo   JARWIS v1.2 - TAMAMEN SILME / KALDIRMA ARACI
echo ================================================================
echo.
echo Asagidaki her sey KALICI olarak silinecektir:
echo   1. Klasor ve icindeki TUM dosyalar (SIL.bat dahil):
echo      %TARGET_DIR%
echo   2. %LOCALAPPDATA%\JarwisOmega
echo   3. %LOCALAPPDATA%\Programs\JarwisOmega
echo   4. %APPDATA%\JarwisOmega
echo   5. Masaustu ve Baslat Menusu "JARWIS" / "Jarwis.exe" kisayollari
echo   6. Windows baslangic (Autostart) ve gorev zamanlayici kayitlari
echo.
echo DIKKAT: Bu islem geri alinamaz! Geri donusum kutusuna gitmez.
echo.

set "CONFIRM="
set /p "CONFIRM=Tumunu kalici olarak silmek icin EVET (veya E) yazip Enter'a basin [Iptal = Enter]: "

setlocal EnableDelayedExpansion
set "CONFIRM_OK="
if /i "!CONFIRM!"=="E" set "CONFIRM_OK=1"
if /i "!CONFIRM!"=="EVET" set "CONFIRM_OK=1"
if not defined CONFIRM_OK (
  endlocal
  echo.
  echo [IPTAL] Islem iptal edildi. Hicbir dosya silinmedi.
  timeout /t 2 >nul
  exit /b 0
)
endlocal

echo.
echo [..] Temizlik baslatiliyor...
cd /d "%TEMP%"

set "JARWIS_PURGE_PS=%TEMP%\jarwis_purge_%RANDOM%_%RANDOM%.ps1"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$lines = Get-Content -LiteralPath $env:JARWIS_BAT_PATH -Encoding UTF8; $idx = [Array]::IndexOf($lines, '::#PS_START#'); if ($idx -lt 0) { exit 2 }; $lines[($idx + 1)..($lines.Length - 1)] | Set-Content -LiteralPath $env:JARWIS_PURGE_PS -Encoding UTF8"
if errorlevel 1 (
  echo [HATA] Temizleme betigi hazirlanamadi.
  pause
  exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -Command "& $env:JARWIS_PURGE_PS -Phase Cleanup; exit $LASTEXITCODE"
if errorlevel 1 (
  echo.
  echo [HATA] Silme islemi sirasinda bir sorun olustu.
  if exist "%JARWIS_PURGE_PS%" del /f /q "%JARWIS_PURGE_PS%" >nul 2>nul
  pause
  exit /b 1
)

echo.
echo [..] Klasor ve SIL.bat kaldiriliyor, pencere kapanacak...
exit /b 0

::#PS_START#
param(
    [ValidateSet('Validate', 'Cleanup', 'SelfDelete')]
    [string]$Phase = 'Validate'
)

$ErrorActionPreference = 'Stop'

function Normalize-DirPath {
    param([string]$Path)
    if ([string]::IsNullOrWhiteSpace($Path)) {
        return ''
    }
    $trimmed = $Path.Trim()
    if ($trimmed -match '^[A-Za-z]:$') { return $trimmed }
    try {
        $full = [System.IO.Path]::GetFullPath($trimmed)
        return $full.TrimEnd('\', '/')
    } catch {
        return ''
    }
}

function Get-ProtectedRoots {
    $candidates = @(
        $env:SystemDrive,
        $env:SystemRoot,
        $env:WINDIR,
        $env:ProgramFiles,
        ${env:ProgramFiles(x86)},
        $env:ProgramData,
        $env:USERPROFILE,
        [Environment]::GetFolderPath('Desktop'),
        (Join-Path $env:USERPROFILE 'Desktop'),
        [Environment]::GetFolderPath('MyDocuments'),
        [Environment]::GetFolderPath('Programs'),
        [Environment]::GetFolderPath('StartMenu'),
        $env:LOCALAPPDATA,
        (Join-Path $env:LOCALAPPDATA 'Programs'),
        $env:APPDATA,
        $env:TEMP,
        $env:TMP
    )
    $set = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
    foreach ($item in $candidates) {
        $norm = Normalize-DirPath $item
        if ($norm) {
            [void]$set.Add($norm)
        }
    }
    return $set
}

function Test-SafeTargetDir {
    param([string]$Path)
    $norm = Normalize-DirPath $Path
    if (-not $norm) {
        return $false
    }
    if ($norm -match '^[A-Za-z]:$') {
        return $false
    }
    $protected = Get-ProtectedRoots
    if ($protected.Contains($norm)) {
        return $false
    }
    $parent = Normalize-DirPath (Split-Path -Parent $norm)
    if (-not $parent) {
        return $false
    }
    $criticalChildren = @(
        $env:SystemRoot,
        $env:USERPROFILE,
        $env:LOCALAPPDATA,
        $env:APPDATA,
        $env:TEMP
    )
    foreach ($child in $criticalChildren) {
        $childNorm = Normalize-DirPath $child
        if ($childNorm -and $childNorm.StartsWith($norm + '\', [StringComparison]::OrdinalIgnoreCase)) {
            return $false
        }
    }
    return $true
}

function Get-AncestorPids {
    param([int]$StartPid)
    $result = New-Object 'System.Collections.Generic.HashSet[int]'
    [void]$result.Add($StartPid)
    try {
        $parentMap = @{}
        Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | ForEach-Object {
            $parentMap[[int]$_.ProcessId] = [int]$_.ParentProcessId
        }
        $cur = $StartPid
        for ($i = 0; $i -lt 32; $i++) {
            if (-not $parentMap.ContainsKey($cur)) {
                break
            }
            $parentId = $parentMap[$cur]
            if ($parentId -le 0 -or -not $result.Add($parentId)) {
                break
            }
            $cur = $parentId
        }
    } catch {
    }
    return $result
}

function Stop-JarwisProcesses {
    param([string[]]$Roots)
    $protectedPids = Get-AncestorPids -StartPid $PID
    $patterns = @()
    foreach ($root in $Roots) {
        $norm = Normalize-DirPath $root
        if ($norm) {
            $patterns += ('(?i)(?:^|["\s=])' + [regex]::Escape($norm) + '(?:[\\/]|["]|$)')
        }
    }
    $targetNames = @('jarwisomega.exe', 'jarwisomega_setup.exe')
    $hostNames = @('python.exe', 'pythonw.exe', 'qtwebengineprocess.exe', 'uvicorn.exe')

    for ($pass = 0; $pass -lt 4; $pass++) {
        $killedAny = $false
        try {
            $procs = Get-CimInstance Win32_Process -ErrorAction Stop
            foreach ($proc in $procs) {
                $procId = [int]$proc.ProcessId
                if ($protectedPids.Contains($procId)) {
                    continue
                }
                $name = ([string]$proc.Name).ToLowerInvariant()
                $isMatch = $false
                if ($targetNames -contains $name) {
                    $isMatch = $true
                } elseif ($hostNames -contains $name) {
                    $haystack = "$([string]$proc.ExecutablePath)`n$([string]$proc.CommandLine)"
                    foreach ($pat in $patterns) {
                        if ($haystack -match $pat) {
                            $isMatch = $true
                            break
                        }
                    }
                }
                if ($isMatch) {
                    try {
                        Stop-Process -Id $procId -Force -ErrorAction Stop
                        $killedAny = $true
                    } catch {
                        try {
                            & taskkill.exe /PID $procId /T /F >$null 2>$null
                            $killedAny = $true
                        } catch {
                        }
                    }
                }
            }
        } catch {
            foreach ($procName in @('JarwisOmega', 'JarwisOmega_Setup')) {
                Get-Process -Name $procName -ErrorAction SilentlyContinue | ForEach-Object {
                    if (-not $protectedPids.Contains($_.Id)) {
                        try {
                            Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue
                            $killedAny = $true
                        } catch {
                        }
                    }
                }
            }
        }
        if (-not $killedAny) {
            break
        }
        Start-Sleep -Milliseconds 350
    }
}

function Clear-ReadOnlyAttributes {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) {
        return
    }
    try {
        $rootItem = Get-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue
        if ($rootItem -and -not ($rootItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            if ($rootItem.Attributes -band [IO.FileAttributes]::ReadOnly) {
                $rootItem.Attributes = ($rootItem.Attributes -band (-bnot [IO.FileAttributes]::ReadOnly))
            }
        }
        Get-ChildItem -LiteralPath $Path -Force -Recurse -ErrorAction SilentlyContinue | ForEach-Object {
            if (-not ($_.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                $cleanAttrs = $_.Attributes -band (-bnot ([IO.FileAttributes]::ReadOnly -bor [IO.FileAttributes]::Hidden -bor [IO.FileAttributes]::System))
                if ($cleanAttrs -ne $_.Attributes) {
                    try {
                        $_.Attributes = $cleanAttrs
                    } catch {
                    }
                }
            }
        }
    } catch {
    }
}

function Remove-TreeForce {
    param(
        [string]$Path,
        [int]$Retries = 5,
        [int]$DelayMs = 300
    )
    if (-not (Test-Path -LiteralPath $Path)) {
        return $true
    }
    for ($i = 0; $i -lt $Retries; $i++) {
        Clear-ReadOnlyAttributes -Path $Path
        try {
            Remove-Item -LiteralPath $Path -Recurse -Force -ErrorAction Stop
        } catch {
        }
        if (-not (Test-Path -LiteralPath $Path)) {
            return $true
        }
        Start-Sleep -Milliseconds $DelayMs
    }
    return (-not (Test-Path -LiteralPath $Path))
}

$targetDir = Normalize-DirPath $env:JARWIS_TARGET_DIR
$batPath = Normalize-DirPath $env:JARWIS_BAT_PATH

if (-not (Test-SafeTargetDir $targetDir)) {
    Write-Host "[HATA] Guvenli olmayan hedef klasor engellendi: $targetDir"
    exit 1
}

if ($Phase -eq 'Validate') {
    exit 0
}

if ($Phase -eq 'SelfDelete') {
    Start-Sleep -Milliseconds 350
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        if (-not (Test-Path -LiteralPath $targetDir)) {
            break
        }
        [void](Remove-TreeForce -Path $targetDir -Retries 1 -DelayMs 100)
        if (-not (Test-Path -LiteralPath $targetDir)) {
            break
        }
        Start-Sleep -Milliseconds 250
    }
    if ($PSCommandPath -and (Test-Path -LiteralPath $PSCommandPath)) {
        Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue
    }
    exit 0
}

$localAppRoot = Join-Path $env:LOCALAPPDATA 'JarwisOmega'
$localProgramsDir = Join-Path $env:LOCALAPPDATA 'Programs'
$localProgramsApp = Join-Path $localProgramsDir 'JarwisOmega'
$roamingAppRoot = Join-Path $env:APPDATA 'JarwisOmega'

Write-Host '[1/6] Calisan JARWIS islemleri durduruluyor...'
Stop-JarwisProcesses -Roots @($targetDir, $localAppRoot, $localProgramsApp)

Write-Host '[2/6] Zamanlanmis gorev ve guvenlik duvari kurallari kontrol ediliyor...'
foreach ($tn in @('JarwisStartup', 'JarwisTelegramWatchdog', 'JarwisOmegaStartup', 'JarwisOmegaOwnerHelper')) {
    try {
        & schtasks.exe /Query /TN $tn >$null 2>$null
        if ($LASTEXITCODE -eq 0) {
            & schtasks.exe /Delete /TN $tn /F >$null 2>$null
        }
    } catch {
    }
}
if (Test-Path -LiteralPath $roamingAppRoot) {
    $blockedFiles = Get-ChildItem -LiteralPath $roamingAppRoot -Filter 'blocked_ips.json' -Recurse -File -ErrorAction SilentlyContinue
    foreach ($bf in $blockedFiles) {
        try {
            $ips = Get-Content -LiteralPath $bf.FullName -Raw -Encoding UTF8 | ConvertFrom-Json
            foreach ($ip in $ips) {
                & netsh.exe advfirewall firewall delete rule name="JarwisOmega Block $ip" >$null 2>$null
                & netsh.exe advfirewall firewall delete rule name="JarwisOmega Block $ip In" >$null 2>$null
            }
        } catch {
        }
    }
}

Write-Host '[3/6] Windows baslangic ve kaldirma kayitlari temizleniyor...'
try {
    $runKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
    if (Test-Path -LiteralPath $runKey) {
        Remove-ItemProperty -LiteralPath $runKey -Name 'JarwisOmega' -ErrorAction SilentlyContinue
    }
    $innoKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{C8F3F2BE-A6B9-47D8-95D3-0C9F6B08308D}_is1'
    if (Test-Path -LiteralPath $innoKey) {
        Remove-Item -LiteralPath $innoKey -Recurse -Force -ErrorAction SilentlyContinue
    }
} catch {
}

Write-Host '[4/6] Masaustu ve Baslat Menusu kisayollari siliniyor...'
$desktopDirs = @(
    [Environment]::GetFolderPath('Desktop'),
    (Join-Path $env:USERPROFILE 'Desktop')
) | Where-Object { $_ } | Select-Object -Unique
foreach ($d in $desktopDirs) {
    foreach ($fn in @('Jarwis.exe', 'JARWIS.lnk', 'JARWIS OMEGA.lnk')) {
        $lnk = Join-Path $d $fn
        if (Test-Path -LiteralPath $lnk) {
            Remove-Item -LiteralPath $lnk -Force -ErrorAction SilentlyContinue
        }
    }
}

$programDirs = @(
    [Environment]::GetFolderPath('Programs'),
    (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs')
) | Where-Object { $_ } | Select-Object -Unique
foreach ($p in $programDirs) {
    foreach ($fn in @('JARWIS.lnk', 'JARWIS OMEGA.lnk')) {
        $lnk = Join-Path $p $fn
        if (Test-Path -LiteralPath $lnk) {
            Remove-Item -LiteralPath $lnk -Force -ErrorAction SilentlyContinue
        }
    }
    foreach ($mf in @('JARWIS', 'JARWIS OMEGA')) {
        $menuFolder = Join-Path $p $mf
        if (Test-Path -LiteralPath $menuFolder) {
            [void](Remove-TreeForce -Path $menuFolder -Retries 2 -DelayMs 150)
        }
    }
}

Write-Host '[5/6] AppData ve Runtime klasorleri siliniyor...'
$externalTargets = New-Object 'System.Collections.Generic.List[string]'
[void]$externalTargets.Add($localAppRoot)
[void]$externalTargets.Add($localProgramsApp)
[void]$externalTargets.Add($roamingAppRoot)
if (Test-Path -LiteralPath $localProgramsDir) {
    foreach ($prefix in @('JarwisOmega.old.*', 'JarwisOmega.install.*')) {
        Get-ChildItem -LiteralPath $localProgramsDir -Directory -Filter $prefix -ErrorAction SilentlyContinue | ForEach-Object {
            [void]$externalTargets.Add($_.FullName)
        }
    }
}
foreach ($extDir in ($externalTargets | Select-Object -Unique)) {
    if (Test-Path -LiteralPath $extDir) {
        $removed = Remove-TreeForce -Path $extDir -Retries 5 -DelayMs 300
        if ($removed) {
            Write-Host "      [OK] $extDir"
        } else {
            Write-Host "      [UYARI] Tam silinemedi: $extDir"
        }
    }
}

Write-Host '[6/6] Klasor icerigi temizleniyor...'
if (Test-Path -LiteralPath $targetDir) {
    Get-ChildItem -LiteralPath $targetDir -Force -ErrorAction SilentlyContinue | ForEach-Object {
        $itemNorm = Normalize-DirPath $_.FullName
        if ($batPath -and $itemNorm.Equals($batPath, [StringComparison]::OrdinalIgnoreCase)) {
            return
        }
        [void](Remove-TreeForce -Path $_.FullName -Retries 4 -DelayMs 250)
    }
}

$argLine = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command "& $env:JARWIS_PURGE_PS -Phase SelfDelete"'
Start-Process -FilePath 'powershell.exe' -ArgumentList $argLine -WorkingDirectory $env:TEMP -WindowStyle Hidden
exit 0
