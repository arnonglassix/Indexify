<#
.SYNOPSIS
    HOLYCOW INDEX 2.0 - Automated Windows PowerShell Installer

.DESCRIPTION
    Installs dependencies, builds React Admin Portal, configures PGVector / Docker,
    and creates desktop and startup launchers.
#>

param (
    [switch]$Unattended,
    [string]$Port = "8777"
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
Set-Location $ScriptDir

Write-Host "=========================================================================" -ForegroundColor Cyan
Write-Host "   🐮 HOLYCOW INDEX 2.0 - PowerShell Server & Local Installer" -ForegroundColor Green
Write-Host "=========================================================================" -ForegroundColor Cyan
Write-Host ""

# 1. Check Python
$pythonCmd = "python"
if (Get-Command py -ErrorAction SilentlyContinue) {
    $pythonCmd = "py -3.12"
} elseif (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Error "Python 3.10+ is required but not found in PATH."
    exit 1
}

Write-Host "[1/5] Checking Python environment: $pythonCmd" -ForegroundColor Yellow
Invoke-Expression "$pythonCmd --version"

# 2. Run Setup Wizard
Write-Host "[2/5] Running Python dependency and environment wizard..." -ForegroundColor Yellow
Invoke-Expression "$pythonCmd setup_holycow.py install"

# 3. Create Windows Shortcut on Desktop (Optional)
try {
    $WScriptShell = New-Object -ComObject WScript.Shell
    $DesktopPath = [System.Environment]::GetFolderPath([System.Environment+SpecialFolder]::Desktop)
    $ShortcutPath = Join-Path $DesktopPath "HOLYCOW INDEX 2.0.lnk"
    $TargetBat = Join-Path $ScriptDir "start_holycow.bat"

    $Shortcut = $WScriptShell.CreateShortcut($ShortcutPath)
    $Shortcut.TargetPath = $TargetBat
    $Shortcut.WorkingDirectory = $ScriptDir
    $Shortcut.Description = "Launch HOLYCOW INDEX 2.0 Server & Glassix MCP"
    $Shortcut.Save()
    Write-Host "[3/5] Created Desktop Shortcut: HOLYCOW INDEX 2.0" -ForegroundColor Green
} catch {
    Write-Warning "Could not create desktop shortcut: $_"
}

Write-Host ""
Write-Host "=========================================================================" -ForegroundColor Cyan
Write-Host "🎉 Installation Complete! Ready to serve on port $Port" -ForegroundColor Green
Write-Host "=========================================================================" -ForegroundColor Cyan
Write-Host "  • Web Admin Portal:   http://127.0.0.1:$Port/portal/" -ForegroundColor White
Write-Host "  • Glassix MCP Server: http://127.0.0.1:$Port/mcp" -ForegroundColor White
Write-Host "  • API Documentation:  http://127.0.0.1:$Port/docs" -ForegroundColor White
Write-Host ""
