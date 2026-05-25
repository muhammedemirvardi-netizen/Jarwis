$ErrorActionPreference = "Stop"

$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$sourceDir = Resolve-Path (Join-Path $repoRoot "dist_portable\JarwisOmega")
$releaseRoot = Join-Path $repoRoot "release"
$issPath = Join-Path $repoRoot "installer\JarwisOmega.iss"
$setupPath = Join-Path $releaseRoot "JarwisOmega_Setup.exe"

$requiredFiles = @(
    (Join-Path $sourceDir "JarwisOmega.exe"),
    (Join-Path $sourceDir "_internal\python312.dll"),
    (Join-Path $sourceDir "_internal\index.html"),
    (Join-Path $sourceDir "_internal\app.js")
)
foreach ($file in $requiredFiles) {
    if (-not (Test-Path -LiteralPath $file)) {
        throw "Portable build is incomplete. Missing: $file"
    }
}

foreach ($pattern in @("debug-*.log", "uvicorn_error.log", "python_log.txt")) {
    Get-ChildItem -LiteralPath $sourceDir -File -Filter $pattern -ErrorAction SilentlyContinue |
        Remove-Item -Force
}

function Find-Iscc {
    $cmd = Get-Command iscc.exe -ErrorAction SilentlyContinue
    if ($cmd) {
        return $cmd.Source
    }

    foreach ($candidate in @(
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
    )) {
        if ($candidate -and (Test-Path -LiteralPath $candidate)) {
            return $candidate
        }
    }

    throw "Inno Setup compiler not found. Install it with: winget install --id JRSoftware.InnoSetup -e"
}

New-Item -ItemType Directory -Force -Path $releaseRoot | Out-Null
if (Test-Path -LiteralPath $setupPath) {
    Remove-Item -LiteralPath $setupPath -Force
}

$iscc = Find-Iscc
& $iscc `
    "/Qp" `
    "/DSourceDir=$($sourceDir.Path)" `
    "/DOutputDir=$releaseRoot" `
    $issPath

if ($LASTEXITCODE -ne 0) {
    throw "Inno Setup failed with exit code $LASTEXITCODE"
}
if (-not (Test-Path -LiteralPath $setupPath)) {
    throw "Installer was not created: $setupPath"
}

$setup = Get-Item -LiteralPath $setupPath
Write-Host "[OK] Installer: $($setup.FullName) ($([Math]::Round($setup.Length / 1MB, 1)) MB)"
