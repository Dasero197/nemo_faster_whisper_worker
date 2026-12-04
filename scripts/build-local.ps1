$ErrorActionPreference = 'Stop'
$WorkerRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $WorkerRoot
if ($args -contains '--layout-only') {
    python scripts/build_local.py @args
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    exit 0
}
if (-not (Test-Path 'uv.lock')) { throw 'uv.lock is missing; run .\scripts\setup-dev.ps1 first.' }
uv sync --locked --group dev
if ($LASTEXITCODE -ne 0) { throw "uv sync failed with exit code $LASTEXITCODE" }
uv run --locked python scripts/build_local.py @args
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
