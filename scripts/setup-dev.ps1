$ErrorActionPreference = 'Stop'
$WorkerRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $WorkerRoot

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw 'uv is required; install it from https://docs.astral.sh/uv/getting-started/installation/'
}

if (-not (Test-Path 'uv.lock') -or (Get-Item 'uv.lock').Length -eq 0) {
    Write-Host 'No uv.lock found; resolving dependencies and creating the lockfile...'
    uv lock
    if ($LASTEXITCODE -ne 0) { throw "uv lock failed with exit code $LASTEXITCODE" }
}

uv sync --locked --group dev
if ($LASTEXITCODE -ne 0) { throw "uv sync failed with exit code $LASTEXITCODE" }
Write-Host 'Development environment ready. Run .\scripts\test.ps1 or .\scripts\check.ps1.'
