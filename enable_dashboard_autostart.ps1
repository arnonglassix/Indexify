param(
    [string]$Out = ".\out_catalogs",
    [string]$TaskName = "HolyCrawlerDashboardControlApi",
    [switch]$ApiOnly
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$startScript = Join-Path $projectRoot "start_dashboard.ps1"
$runValueName = "HolyCrawlerDashboardControlApi"
$runKeyPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"

if ($ApiOnly) {
    $command = 'powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "{0}" -Out "{1}" -NoBrowser' -f $startScript, $Out
} else {
    $command = 'powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "{0}" -Out "{1}"' -f $startScript, $Out
}

$taskOutput = @()
$taskExitCode = 1
$oldErrorPreference = $ErrorActionPreference
$ErrorActionPreference = "Continue"
$nativePrefSupported = Get-Variable -Name PSNativeCommandUseErrorActionPreference -ErrorAction SilentlyContinue
if ($nativePrefSupported) {
    $oldNativePref = $PSNativeCommandUseErrorActionPreference
    $PSNativeCommandUseErrorActionPreference = $false
}
try {
    $taskOutput = & schtasks /Create /F /TN $TaskName /SC ONLOGON /RL LIMITED /TR $command 2>&1
    $taskExitCode = $LASTEXITCODE
} finally {
    if ($nativePrefSupported) {
        $PSNativeCommandUseErrorActionPreference = $oldNativePref
    }
    $ErrorActionPreference = $oldErrorPreference
}
if ($taskExitCode -eq 0) {
    Write-Host "Autostart task created: $TaskName"
    if ($ApiOnly) {
        Write-Host "It will start the dashboard control API on each Windows logon."
    } else {
        Write-Host "It will start the API and open the dashboard in your browser on each Windows logon."
    }
    return
}

Write-Warning "Task Scheduler setup failed. Falling back to HKCU Run key."
Write-Warning ($taskOutput | Out-String)
New-Item -Path $runKeyPath -Force | Out-Null
Set-ItemProperty -Path $runKeyPath -Name $runValueName -Value $command -Type String
Write-Host "Autostart enabled in HKCU Run: $runValueName"
if ($ApiOnly) {
    Write-Host "It will start the dashboard control API on each Windows logon."
} else {
    Write-Host "It will start the API and open the dashboard in your browser on each Windows logon."
}
