param(
    [string]$Out = ".\out_catalogs",
    [Alias("Host")]
    [string]$BindHost = "127.0.0.1",
    [int]$Port = 8765,
    [switch]$NoBrowser
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$outAbs = [System.IO.Path]::GetFullPath($Out)
if (-not (Test-Path -LiteralPath $outAbs)) {
    New-Item -ItemType Directory -Path $outAbs -Force | Out-Null
}

$stateAbs = [System.IO.Path]::GetFullPath(".\state")
if (-not (Test-Path -LiteralPath $stateAbs)) {
    New-Item -ItemType Directory -Path $stateAbs -Force | Out-Null
}

$dashboardUrl = "http://$BindHost`:$Port/dashboard.html"
$healthUrl = "http://$BindHost`:$Port/api/ping"

$oldOutHost = $env:CATALOG_OUT_HOST
$oldStateHost = $env:STATE_ROOT_HOST
$env:CATALOG_OUT_HOST = $outAbs
$env:STATE_ROOT_HOST = $stateAbs

try {
    & docker compose up -d dashboard
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to start dashboard container"
    }

    $ready = $false
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Milliseconds 500
        try {
            $resp = Invoke-WebRequest -UseBasicParsing -Uri $healthUrl -TimeoutSec 2
            if ($resp.StatusCode -eq 200) {
                $ready = $true
                break
            }
        } catch {
            # keep waiting
        }
    }

    if (-not $ready) {
        throw "Dashboard container did not become healthy at $healthUrl"
    }

    Write-Host "Dashboard ready (Docker): $dashboardUrl"
    if (-not $NoBrowser) {
        Start-Process $dashboardUrl | Out-Null
    }
} finally {
    if ($null -eq $oldOutHost) { Remove-Item Env:CATALOG_OUT_HOST -ErrorAction SilentlyContinue } else { $env:CATALOG_OUT_HOST = $oldOutHost }
    if ($null -eq $oldStateHost) { Remove-Item Env:STATE_ROOT_HOST -ErrorAction SilentlyContinue } else { $env:STATE_ROOT_HOST = $oldStateHost }
}
