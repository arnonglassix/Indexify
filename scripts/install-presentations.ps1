param()
$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$driveRoot = [System.IO.Path]::GetPathRoot($projectRoot)
$freeBytes = ([System.IO.DriveInfo]::new($driveRoot)).AvailableFreeSpace
if ($freeBytes -lt 3000000000) {
    throw 'Presentation converter installation requires at least 3GB free. No images or user data were removed.'
}
Push-Location $projectRoot
try {
    docker compose --profile presentations build presentation-converter
    if ($LASTEXITCODE -ne 0) { throw 'Presentation converter build failed.' }
    docker compose --profile presentations up -d --no-build holycow-backend presentation-converter
    if ($LASTEXITCODE -ne 0) { throw 'Presentation converter startup failed.' }
} finally { Pop-Location }
