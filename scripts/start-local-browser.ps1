param(
    [string]$ProjectDirectory = (Split-Path -Parent $PSScriptRoot),
    [string]$DockerExecutable = 'docker.exe'
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if (-not $DockerExecutable) { $DockerExecutable = 'docker.exe' }
$stateHost = Join-Path $ProjectDirectory 'state'
$browserHost = ''
$envFile = Join-Path $ProjectDirectory '.env'
if (Test-Path -LiteralPath $envFile) {
    foreach ($line in Get-Content -LiteralPath $envFile) {
        if ($line -match '^STATE_ROOT_HOST=(.+)$') { $stateHost = $Matches[1].Trim().Trim('"').Trim("'") }
        if ($line -match '^BROWSER_STATE_HOST=(.+)$') { $browserHost = $Matches[1].Trim().Trim('"').Trim("'") }
    }
}
if (-not [IO.Path]::IsPathRooted($stateHost)) { $stateHost = Join-Path $ProjectDirectory $stateHost }
if (-not $browserHost) { $browserHost = Join-Path $stateHost 'local_browser' }
if (-not [IO.Path]::IsPathRooted($browserHost)) { $browserHost = Join-Path $ProjectDirectory $browserHost }
$browserHost = [IO.Path]::GetFullPath($browserHost)
$heartbeat = Join-Path $browserHost 'heartbeat.json'
$worker = Join-Path $ProjectDirectory 'scripts/local_source_browser.py'
$workerMatch = $worker.Replace('/', '\')
$stateMatch = $browserHost.Replace('/', '\')
$alive = $false
$ownedProcess = $false
$heartbeatAge = 0
if (Test-Path -LiteralPath $heartbeat) {
    try {
        $record = Get-Content -Raw -LiteralPath $heartbeat | ConvertFrom-Json
        $heartbeatAge = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - $record.at
        $process = Get-CimInstance Win32_Process -Filter "ProcessId = $($record.pid)" -ErrorAction SilentlyContinue
        $ownedProcess = $process -and $process.CommandLine -and $process.CommandLine.Replace('/', '\').Contains($workerMatch) -and $process.CommandLine.Replace('/', '\').Contains($stateMatch)
        $alive = $heartbeatAge -ge 0 -and $heartbeatAge -lt 15 -and $ownedProcess
    } catch { $alive = $false }
}
if (-not $alive) {
    if ($ownedProcess -and $heartbeatAge -gt 30) {
        # A stale worker can retain the profile-service lock while never answering.
        # End only Python processes for this exact worker and state directory.
        $staleWorkers = @(Get-CimInstance Win32_Process -Filter "name='python.exe'" | Where-Object {
            $_.CommandLine -and $_.CommandLine.Replace('/', '\').Contains($workerMatch) -and $_.CommandLine.Replace('/', '\').Contains($stateMatch)
        })
        foreach ($entry in $staleWorkers) { Stop-Process -Id $entry.ProcessId -ErrorAction SilentlyContinue }
    }
    $python = Join-Path $ProjectDirectory 'IndexifyRuntime/python/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $python)) { throw 'Install the local Indexify Python runtime before starting the source browser.' }
    New-Item -ItemType Directory -Force -Path $browserHost | Out-Null
    $profiles = Join-Path $env:LOCALAPPDATA 'Indexify/source-browser/profiles'
    Start-Process -FilePath $python -ArgumentList @('-u', ('"' + $worker + '"'), '--state', ('"' + $browserHost + '"'), '--profiles', ('"' + $profiles + '"')) `
        -WorkingDirectory $ProjectDirectory -WindowStyle Hidden | Out-Null
    $deadline = (Get-Date).AddSeconds(10)
    do {
        Start-Sleep -Milliseconds 250
        try {
            $updated = Get-Content -Raw -LiteralPath $heartbeat | ConvertFrom-Json
            $age = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - $updated.at
            $alive = $age -ge 0 -and $age -lt 5
        } catch { $alive = $false }
    } while (-not $alive -and (Get-Date) -lt $deadline)
    if (-not $alive) { Write-Warning 'The local source browser did not become ready; use the Indexify launcher to retry.' }
}
if (-not (Test-Path -LiteralPath $DockerExecutable)) {
    $docker = Get-Command $DockerExecutable -ErrorAction SilentlyContinue
    if ($docker) { $DockerExecutable = $docker.Source }
    else { $DockerExecutable = Join-Path $env:ProgramFiles 'Docker/Docker/resources/bin/docker.exe' }
}
# Never build/pull on logon. Installation builds the pinned local image once.
$previousPreference = $ErrorActionPreference
try {
    # Compose writes ordinary success progress to stderr. Windows PowerShell 5.1
    # otherwise terminates the entire desktop launcher under preference Stop.
    $ErrorActionPreference = 'Continue'
    & $DockerExecutable compose --project-directory $ProjectDirectory --profile browser up -d --no-deps --no-build source-browser 2>&1 | Out-Null
    $composeExitCode = $LASTEXITCODE
} finally { $ErrorActionPreference = $previousPreference }
if ($composeExitCode -ne 0) { Write-Warning 'The automatic browser is unavailable; the local manual browser can still be used.' }
