<#
.SYNOPSIS
    HOLYCOW INDEX 2.0 - Windows PowerShell Uninstaller
#>

param (
    [switch]$PurgeData,
    [switch]$Force
)

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
Set-Location $ScriptDir

Write-Host "=========================================================================" -ForegroundColor Red
Write-Host "   🐮 HOLYCOW INDEX 2.0 - PowerShell Uninstaller" -ForegroundColor Red
Write-Host "=========================================================================" -ForegroundColor Red
Write-Host ""

$pythonCmd = "python"
if (Get-Command py -ErrorAction SilentlyContinue) {
    $pythonCmd = "py -3.12"
}

if (-not $Force) {
    $confirm = Read-Host "Are you sure you want to uninstall HOLYCOW INDEX 2.0? (Y/N)"
    if ($confirm -notmatch "^[yY]$") {
        Write-Host "Uninstallation aborted." -ForegroundColor Yellow
        exit 0
    }
}

# Remove desktop shortcut if exists
$DesktopPath = [System.Environment]::GetFolderPath([System.Environment+SpecialFolder]::Desktop)
$ShortcutPath = Join-Path $DesktopPath "HOLYCOW INDEX 2.0.lnk"
if (Test-Path $ShortcutPath) {
    Remove-Item -Force $ShortcutPath
    Write-Host "• Removed desktop shortcut." -ForegroundColor Gray
}

$purgeFlag = if ($PurgeData) { "--purge-data" } else { "" }
Invoke-Expression "$pythonCmd setup_holycow.py uninstall $purgeFlag"

Write-Host ""
Write-Host "=========================================================================" -ForegroundColor Green
Write-Host "✅ HOLYCOW INDEX 2.0 Uninstallation Complete!" -ForegroundColor Green
Write-Host "=========================================================================" -ForegroundColor Green
