$ErrorActionPreference = "Stop"

$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$repoPrefix = $repoRoot.Path.TrimEnd("\", "/") + [System.IO.Path]::DirectorySeparatorChar

foreach ($name in @("build_portable", "dist_portable")) {
    $targetPath = Join-Path $repoRoot $name
    if (-not (Test-Path -LiteralPath $targetPath)) {
        continue
    }

    $target = Resolve-Path -LiteralPath $targetPath
    if (-not $target.Path.StartsWith($repoPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to delete path outside repository: $($target.Path)"
    }

    Remove-Item -LiteralPath $target.Path -Recurse -Force
    Write-Host "[OK] Removed $($target.Path)"
}
