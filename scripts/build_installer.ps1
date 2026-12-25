$ErrorActionPreference = "Stop"

$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$sourceDir = Resolve-Path (Join-Path $repoRoot "dist_portable\JarwisOmega")
$releaseRoot = Join-Path $repoRoot "release"
$issPath = Join-Path $repoRoot "installer\JarwisOmega.iss"
$setupPath = Join-Path $releaseRoot "JarwisOmega_Setup.exe"
$payloadRoot = Join-Path $repoRoot "build_installer_payload"
$payloadZip = Join-Path $payloadRoot "JarwisOmega_payload.zip"
$bootstrapWorkRoot = Join-Path $repoRoot "build_installer_bootstrap"
$bootstrapSpec = Join-Path $repoRoot "JarwisOmega_Setup.spec"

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

function Write-BootstrapPayload {
    New-Item -ItemType Directory -Force -Path $payloadRoot | Out-Null
    if (Test-Path -LiteralPath $payloadZip) {
        Remove-Item -LiteralPath $payloadZip -Force
    }
    Compress-Archive -Path (Join-Path $sourceDir "*") -DestinationPath $payloadZip -CompressionLevel Optimal -Force
}

function Build-BootstrapInstaller {
    Write-BootstrapPayload
    if (-not (Test-Path -LiteralPath $bootstrapSpec)) {
        throw "Installer bootstrap spec is missing: $bootstrapSpec"
    }

    python -m PyInstaller $bootstrapSpec --clean --noconfirm --distpath $releaseRoot --workpath $bootstrapWorkRoot
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller bootstrap failed with exit code $LASTEXITCODE"
    }
}

function Stop-ExistingSetup {
    Get-Process -Name "JarwisOmega_Setup" -ErrorAction SilentlyContinue | ForEach-Object {
        try {
            Stop-Process -Id $_.Id -Force -ErrorAction Stop
        } catch {}
    }
}

function Remove-FileWithRetry {
    param([Parameter(Mandatory=$true)][string]$Path)

    if (-not (Test-Path -LiteralPath $Path)) {
        return
    }

    for ($attempt = 0; $attempt -lt 10; $attempt++) {
        try {
            Stop-ExistingSetup
            Remove-Item -LiteralPath $Path -Force -ErrorAction Stop
            return
        } catch {
            Start-Sleep -Milliseconds 500
        }
    }

    Remove-Item -LiteralPath $Path -Force -ErrorAction Stop
}

New-Item -ItemType Directory -Force -Path $releaseRoot | Out-Null
Remove-FileWithRetry -Path $setupPath

if ($env:JARWIS_USE_INNO_SETUP -eq "1") {
    try {
        $iscc = Find-Iscc
        & $iscc `
            "/Qp" `
            "/DSourceDir=$($sourceDir.Path)" `
            "/DOutputDir=$releaseRoot" `
            $issPath

        if ($LASTEXITCODE -ne 0) {
            throw "Inno Setup failed with exit code $LASTEXITCODE"
        }
    } catch {
        Write-Host "[WARN] Inno Setup failed; falling back to windowless PyInstaller bootstrap installer."
        Build-BootstrapInstaller
    }
} else {
    Write-Host "[INFO] Building windowless self-installing bootstrap EXE."
    Build-BootstrapInstaller
}

if (-not (Test-Path -LiteralPath $setupPath)) {
    throw "Installer was not created: $setupPath"
}

$setup = Get-Item -LiteralPath $setupPath
Write-Host "[OK] Installer: $($setup.FullName) ($([Math]::Round($setup.Length / 1MB, 1)) MB)"
