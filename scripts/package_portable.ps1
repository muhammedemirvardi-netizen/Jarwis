$ErrorActionPreference = "Stop"

$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$buildRoot = Resolve-Path (Join-Path $repoRoot "dist_portable\JarwisOmega")
$releaseRoot = Join-Path $repoRoot "release"
$zipPath = Join-Path $releaseRoot "JarwisOmega_Portable.zip"

if (-not $buildRoot.Path.StartsWith($repoRoot.Path, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw "Build path is outside repository root: $($buildRoot.Path)"
}

$exePath = Join-Path $buildRoot "JarwisOmega.exe"
$internalPath = Join-Path $buildRoot "_internal"
if (-not (Test-Path -LiteralPath $exePath)) {
    throw "JarwisOmega.exe is missing: $exePath"
}
if (-not (Test-Path -LiteralPath $internalPath)) {
    throw "_internal runtime folder is missing: $internalPath"
}

foreach ($pattern in @("debug-*.log", "uvicorn_error.log", "python_log.txt")) {
    Get-ChildItem -LiteralPath $buildRoot -File -Filter $pattern |
        Remove-Item -Force
}

New-Item -ItemType Directory -Force -Path $releaseRoot | Out-Null
if (Test-Path -LiteralPath $zipPath) {
    Remove-Item -LiteralPath $zipPath -Force
}

Compress-Archive -Path $buildRoot.Path -DestinationPath $zipPath -CompressionLevel Optimal
$zip = Get-Item -LiteralPath $zipPath
Write-Host "[OK] Portable ZIP: $($zip.FullName) ($([Math]::Round($zip.Length / 1MB, 1)) MB)"
