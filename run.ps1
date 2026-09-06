param(
    [ValidateSet("crawl","sync","crawl-sync")]
    [string]$Mode = "crawl-sync",
    [string]$Vendors = "Nightstick",
    [string]$Out = ".\out_catalogs",
    [switch]$SyncToGlassix,
    [switch]$NoDashboard,
    [int]$MaxPages = 0,
    [int]$MaxDepth = 0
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

$oldOutHost = $env:CATALOG_OUT_HOST
$oldStateHost = $env:STATE_ROOT_HOST
$env:CATALOG_OUT_HOST = $outAbs
$env:STATE_ROOT_HOST = $stateAbs

try {
    $pipelineArgs = @(
        "--mode", $Mode,
        "--vendors", $Vendors,
        "--out", "/app/out_catalogs"
    )

    if ($SyncToGlassix) {
        $pipelineArgs += "--sync-to-glassix"
    } else {
        $pipelineArgs += "--no-sync-to-glassix"
    }

    if ($NoDashboard) {
        $pipelineArgs += "--no-dashboard"
    }

    if ($MaxPages -gt 0) {
        $pipelineArgs += @("--max-pages", "$MaxPages")
    }

    if ($MaxDepth -gt 0) {
        $pipelineArgs += @("--max-depth", "$MaxDepth")
    }

    $composeArgs = @("compose", "run", "--rm", "pipeline") + $pipelineArgs
    Write-Host "Running: docker $($composeArgs -join ' ')"
    & docker @composeArgs
    exit $LASTEXITCODE
} finally {
    if ($null -eq $oldOutHost) { Remove-Item Env:CATALOG_OUT_HOST -ErrorAction SilentlyContinue } else { $env:CATALOG_OUT_HOST = $oldOutHost }
    if ($null -eq $oldStateHost) { Remove-Item Env:STATE_ROOT_HOST -ErrorAction SilentlyContinue } else { $env:STATE_ROOT_HOST = $oldStateHost }
}
