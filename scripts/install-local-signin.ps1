<#
Starts the local portal sign-in helper at every Windows logon, so the portal opens
signed in even when Docker and the containers came up by themselves.

  install-local-signin.ps1            adds a shortcut to your Startup folder and starts the helper now
  install-local-signin.ps1 -Remove    removes the shortcut (the running helper is left alone)

Only your own Startup folder is touched: no administrator rights, no services, no
scheduled tasks, no registry. The helper stays bound to 127.0.0.1 and answers only the
local portal origin (see docs/portal-access-recovery.md). It does not start Docker.
#>
param(
    [switch]$Remove,
    [switch]$NoStart,
    [string]$StartupFolder = [Environment]::GetFolderPath('Startup')
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$projectDirectory = Split-Path -Parent $PSScriptRoot
$starter = Join-Path $PSScriptRoot 'start-local-signin.ps1'
$link = Join-Path $StartupFolder 'Indexify local sign-in.lnk'

if ($Remove) {
    if (Test-Path -LiteralPath $link) {
        Remove-Item -LiteralPath $link -Force
        Write-Host "Removed $link"
    } else {
        Write-Host 'The Startup shortcut was not installed.'
    }
    return
}

if (-not (Test-Path -LiteralPath $starter)) { throw "Missing $starter" }
New-Item -ItemType Directory -Path $StartupFolder -Force | Out-Null
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($link)
$shortcut.TargetPath = Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/powershell.exe'
$shortcut.Arguments = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + $starter + '"'
$shortcut.WorkingDirectory = $projectDirectory
$shortcut.WindowStyle = 7
$shortcut.Description = 'Indexify: local portal sign-in service (127.0.0.1 only)'
$shortcut.Save()
Write-Host "Installed $link"

if (-not $NoStart) {
    & $starter -ProjectDirectory $projectDirectory
    Write-Host 'The local sign-in service is running.'
}
