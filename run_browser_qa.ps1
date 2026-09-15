# PowerShell helper: run pipeline + browser QA screenshot fully in Docker
param(
    # Empty: use the Docker volume the backend uses. A folder: mount it instead.
    [string]$Out = "",
    [string]$Vendors = "Nightstick"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

& .\run.ps1 -Mode crawl-sync -Vendors $Vendors -Out $Out -MaxPages 1 -MaxDepth 1
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$oldOutHost = $env:CATALOG_OUT_HOST
if ($Out) { $env:CATALOG_OUT_HOST = [System.IO.Path]::GetFullPath($Out) }

try {
    & docker compose --profile crawl run --rm pipeline python scripts/browser_qa.py /app/out_catalogs
    exit $LASTEXITCODE
} finally {
    if ($null -eq $oldOutHost) { Remove-Item Env:CATALOG_OUT_HOST -ErrorAction SilentlyContinue } else { $env:CATALOG_OUT_HOST = $oldOutHost }
}
