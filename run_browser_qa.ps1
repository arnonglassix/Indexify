# PowerShell helper: run pipeline + browser QA screenshot fully in Docker
param(
    [string]$Out = ".\out_catalogs",
    [string]$Vendors = "Nightstick"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

& .\run.ps1 -Mode crawl-sync -Vendors $Vendors -Out $Out -MaxPages 1 -MaxDepth 1
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$outAbs = [System.IO.Path]::GetFullPath($Out)
$stateAbs = [System.IO.Path]::GetFullPath(".\state")

$oldOutHost = $env:CATALOG_OUT_HOST
$oldStateHost = $env:STATE_ROOT_HOST
$env:CATALOG_OUT_HOST = $outAbs
$env:STATE_ROOT_HOST = $stateAbs

try {
    & docker compose run --rm pipeline python scripts/browser_qa.py /app/out_catalogs
    exit $LASTEXITCODE
} finally {
    if ($null -eq $oldOutHost) { Remove-Item Env:CATALOG_OUT_HOST -ErrorAction SilentlyContinue } else { $env:CATALOG_OUT_HOST = $oldOutHost }
    if ($null -eq $oldStateHost) { Remove-Item Env:STATE_ROOT_HOST -ErrorAction SilentlyContinue } else { $env:STATE_ROOT_HOST = $oldStateHost }
}
