param()
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$toolsDirectory = Join-Path $projectRoot 'runtime_backups/tools'
New-Item -ItemType Directory -Path $toolsDirectory -Force | Out-Null
$release = (Invoke-RestMethod -Uri 'https://downloads.rclone.org/version.txt').Trim() -replace '^rclone ', ''
if ($release -notmatch '^v\d+\.\d+\.\d+$') { throw 'Unexpected rclone release version' }
$archiveName = "rclone-$release-windows-amd64.zip"
$archivePath = Join-Path $toolsDirectory $archiveName
Invoke-WebRequest -Uri "https://downloads.rclone.org/$release/$archiveName" -OutFile $archivePath
$checksums = Invoke-RestMethod -Uri "https://downloads.rclone.org/$release/SHA256SUMS"
$expected = $null
foreach ($line in ($checksums -split "`n")) {
    if ($line -match '^([a-fA-F0-9]{64})\s+\*?(.+?)\s*$' -and $Matches[2] -eq $archiveName) { $expected = $Matches[1] }
}
if (-not $expected -or (Get-FileHash -LiteralPath $archivePath -Algorithm SHA256).Hash -ne $expected) { throw 'rclone download checksum mismatch' }
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive = [IO.Compression.ZipFile]::OpenRead($archivePath)
try {
    $entry = $archive.GetEntry("rclone-$release-windows-amd64/rclone.exe")
    if (-not $entry) { throw 'rclone executable missing from release' }
    [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, (Join-Path $toolsDirectory 'rclone.exe'), $true)
} finally { $archive.Dispose() }
Write-Output "Verified rclone $release installed for cloud backups."
Write-Output 'Next: run runtime_backups/tools/rclone.exe config to connect your chosen account.'
