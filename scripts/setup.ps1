# EGX Quant Lab - one-time setup on Windows (PowerShell). Installs nothing system-wide except uv if missing.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "uv not found. Install it from https://docs.astral.sh/uv/getting-started/installation/ (inspect the installer first), then re-run."
    exit 1
}
uv sync --frozen --extra research          # exact locked versions; Python 3.11 is fetched by uv if needed
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if (-not (Test-Path config\egxlab.toml)) { Copy-Item config\egxlab.example.toml config\egxlab.toml }
uv run egxlab env
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
uv run pytest -q
exit $LASTEXITCODE
