param(
    [switch]$WhatIf
)

$ErrorActionPreference = "Stop"
$RootPath = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$RootWithSep = if ($RootPath.EndsWith([IO.Path]::DirectorySeparatorChar)) { $RootPath } else { "$RootPath$([IO.Path]::DirectorySeparatorChar)" }

$Targets = @(
    "build",
    "dist",
    "build_ready",
    "dist_ready",
    "build_portable",
    "dist_portable",
    "build_installer.sed",
    "build_installer_payload",
    "build_installer_bootstrap",
    "build_fixed",
    "dist_fixed",
    "__pycache__",
    "scripts\__pycache__",
    ".pytest_cache",
    "debug-2a695b.log",
    "python_log.txt",
    "data\voice_cache"
)

$Removed = 0

foreach ($Target in $Targets) {
    $Candidate = Join-Path $RootPath $Target
    if (-not (Test-Path -LiteralPath $Candidate)) {
        continue
    }

    $Resolved = (Resolve-Path -LiteralPath $Candidate).Path
    $InsideRoot = ($Resolved -eq $RootPath) -or $Resolved.StartsWith($RootWithSep, [StringComparison]::OrdinalIgnoreCase)
    if (-not $InsideRoot) {
        throw "Refusing to remove outside workspace: $Resolved"
    }

    if ($WhatIf) {
        Write-Host "[DRY] $Resolved"
        continue
    }

    try {
        Remove-Item -LiteralPath $Resolved -Recurse -Force -ErrorAction Stop
        if (Test-Path -LiteralPath $Resolved) {
            Write-Warning "[SKIP] still exists after removal attempt: $Resolved"
            continue
        }
        Write-Host "[OK] removed $Resolved"
        $Removed++
    } catch {
        Write-Warning "[SKIP] could not remove $Resolved - $($_.Exception.Message)"
    }
}

Write-Host "Cleanup complete. Removed targets: $Removed"
