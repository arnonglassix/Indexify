param(
    [string]$TaskName = "HolyCrawlerDashboardControlApi"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$runValueName = "HolyCrawlerDashboardControlApi"
$runKeyPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"

$nativePrefSupported = Get-Variable -Name PSNativeCommandUseErrorActionPreference -ErrorAction SilentlyContinue
if ($nativePrefSupported) {
    $oldNativePref = $PSNativeCommandUseErrorActionPreference
    $PSNativeCommandUseErrorActionPreference = $false
}
& schtasks /Delete /F /TN $TaskName *> $null
if ($nativePrefSupported) {
    $PSNativeCommandUseErrorActionPreference = $oldNativePref
}
if (Test-Path $runKeyPath) {
    Remove-ItemProperty -Path $runKeyPath -Name $runValueName -ErrorAction SilentlyContinue
}
Write-Host "Autostart removed (Task Scheduler + HKCU Run cleanup done)."
