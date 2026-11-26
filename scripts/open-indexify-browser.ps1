param([string]$Url = 'http://127.0.0.1:8777/portal/')

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$candidates = @()
foreach ($root in @($env:ProgramFiles, ${env:ProgramFiles(x86)}, [Environment]::GetFolderPath('LocalApplicationData'))) {
    if ($root) { $candidates += Join-Path $root 'Google/Chrome/Application/chrome.exe' }
}
$chrome = $candidates | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
if (-not $chrome) { throw 'Google Chrome was not found. Install Chrome and run Indexify again.' }
# This is the visible browser requested by the user, not a background helper.
Start-Process -FilePath $chrome -ArgumentList @('--new-window', $Url) | Out-Null
