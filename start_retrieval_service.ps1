param(
    [string]$Out = ".\out_catalogs",
    [Alias("Host")]
    [string]$BindHost = "127.0.0.1",
    [int]$Port = 8777,
    [switch]$IngestOnStart,
    [string]$IngestVendors = ""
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

$healthUrl = "http://$BindHost`:$Port/health"
$qaUrl = "http://$BindHost`:$Port/qa/search"

$oldOutHost = $env:CATALOG_OUT_HOST
$oldStateHost = $env:STATE_ROOT_HOST
$env:CATALOG_OUT_HOST = $outAbs
$env:STATE_ROOT_HOST = $stateAbs

try {
    & docker compose up -d mongo retrieval-service
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to start retrieval stack"
    }

    $ready = $false
    for ($i = 0; $i -lt 60; $i++) {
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
        throw "Retrieval API failed to become ready at $healthUrl"
    }

    if ($IngestOnStart) {
        $body = @{ out_root = "/app/out_catalogs" }
        if ($IngestVendors.Trim()) {
            $body.vendors = $IngestVendors
        }
        try {
            Invoke-RestMethod -Method Post -Uri "http://$BindHost`:$Port/v1/admin/ingest" -ContentType "application/json" -Body ($body | ConvertTo-Json) | Out-Null
        } catch {
            Write-Warning "Ingest request failed: $($_.Exception.Message)"
        }
    }

    Write-Host "Retrieval API ready (Docker): $qaUrl"
    Start-Process $qaUrl | Out-Null
} finally {
    if ($null -eq $oldOutHost) { Remove-Item Env:CATALOG_OUT_HOST -ErrorAction SilentlyContinue } else { $env:CATALOG_OUT_HOST = $oldOutHost }
    if ($null -eq $oldStateHost) { Remove-Item Env:STATE_ROOT_HOST -ErrorAction SilentlyContinue } else { $env:STATE_ROOT_HOST = $oldStateHost }
}
