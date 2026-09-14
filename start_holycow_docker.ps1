param(
    [switch]$NoBrowser,
    [switch]$NoBuild,
    [switch]$NoErrorDialog
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSDefaultParameterValues['Out-File:Encoding'] = 'utf8'
$projectDirectory = $PSScriptRoot
$portalUrl = 'http://127.0.0.1:8777/portal/'
$logDirectory = Join-Path $projectDirectory 'state/logs'
New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null
$logPath = Join-Path $logDirectory ('docker-start-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.log')
$lockName = 'Local\HolycowDocker-' + [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($projectDirectory)).Replace('/', '_')
$launchMutex = New-Object Threading.Mutex($false, $lockName)
$hasLock = $false

function Write-ProgressLog([string]$Message) {
    Write-Host $Message
    Add-Content -LiteralPath $logPath -Encoding UTF8 -Value ('[' + (Get-Date -Format 'HH:mm:ss') + '] ' + $Message)
}

function Clear-StaleDockerSocket {
    # Docker Desktop keeps AF_UNIX sockets under %LOCALAPPDATA%. When a previous run
    # did not shut down cleanly - or a security product locks the files while they are
    # being created - the leftovers become unreadable, and startup dies with
    # "rename ... sailor-ingest.sock.stale: The file cannot be accessed by the system".
    # The broken entries cannot be deleted individually, but renaming the parent
    # directory is a single operation on its own entry and does work.
    # Only ever called when Docker is not running, so nothing is in use.
    foreach ($name in @('Docker Desktop', 'com.docker.backend', 'com.docker.build', 'vpnkit')) {
        Get-Process -Name $name -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    }
    $targets = @((Join-Path $env:LOCALAPPDATA 'Docker/run'), (Join-Path $env:LOCALAPPDATA 'docker-secrets-engine'))
    $stamp = Get-Date -Format 'yyyyMMddHHmmss'
    foreach ($dir in $targets) {
        if (-not (Test-Path -LiteralPath $dir)) { continue }
        $aside = "$(Split-Path $dir -Leaf)_stale_$stamp"
        try {
            Rename-Item -LiteralPath $dir -NewName $aside -ErrorAction Stop
            New-Item -ItemType Directory -Path $dir -Force | Out-Null
            Remove-Item -LiteralPath (Join-Path (Split-Path $dir -Parent) $aside) -Recurse -Force -ErrorAction SilentlyContinue
            Write-ProgressLog "Cleared stale Docker sockets in $(Split-Path $dir -Leaf)."
        } catch {
            # Not fatal: a normal start still works when the sockets are healthy.
            Write-ProgressLog "Could not reset $(Split-Path $dir -Leaf); continuing."
        }
    }
}

function Test-DockerReady {
    # `docker info` can succeed while the engine is still coming up and cannot yet
    # serve the API the CLI asks for -- which is what happens right after a Docker
    # Desktop update, where the next command fails with
    # "500 Internal Server Error ... check if the server supports the requested API
    # version". Asking compose to answer as well means readiness is judged by the
    # thing that is about to be used.
    $previousPreference = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & $script:dockerExecutable info --format '{{.ServerVersion}}' 2>$null | Out-Null
        if ($LASTEXITCODE -ne 0) { return $false }
        & $script:dockerExecutable compose version 2>$null | Out-Null
        return $LASTEXITCODE -eq 0
    } finally { $ErrorActionPreference = $previousPreference }
}

try {
    try { $hasLock = $launchMutex.WaitOne(0) }
    catch [Threading.AbandonedMutexException] { $hasLock = $true }
    if (-not $hasLock) { throw 'Indexify startup is already running. Please wait for the portal to open.' }
    Set-Location -LiteralPath $projectDirectory
    $dockerCommand = Get-Command docker.exe -ErrorAction SilentlyContinue
    $script:dockerExecutable = if ($dockerCommand) { $dockerCommand.Source } else { Join-Path $env:ProgramFiles 'Docker/Docker/resources/bin/docker.exe' }
    if (-not (Test-Path -LiteralPath $script:dockerExecutable)) { throw 'Docker Desktop is not installed.' }

    if (-not (Test-DockerReady)) {
        Write-ProgressLog 'Starting Docker Desktop...'
        $desktopExecutable = Join-Path $env:ProgramFiles 'Docker/Docker/Docker Desktop.exe'
        if (-not (Test-Path -LiteralPath $desktopExecutable)) { throw 'Docker Desktop executable was not found.' }
        Clear-StaleDockerSocket
        Start-Process -FilePath $desktopExecutable -WindowStyle Hidden | Out-Null
        $dockerDeadline = (Get-Date).AddMinutes(4)
        while (-not (Test-DockerReady)) {
            if ((Get-Date) -gt $dockerDeadline) { throw 'Docker Desktop did not become ready. Open Docker Desktop and check its startup status.' }
            Start-Sleep -Seconds 2
        }
    }

    Write-ProgressLog 'Starting Indexify and its database. The first build can take several minutes...'
    $composeArguments = @('compose', '--project-directory', $projectDirectory, '-f', (Join-Path $projectDirectory 'docker-compose.yml'), 'up', '-d', '--wait', '--wait-timeout', '600')
    if (-not $NoBuild) { $composeArguments += '--build' }
    $composeArguments += @('pgvector', 'holycow-backend')
    $previousPreference = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        # Write directly to the log: per-line processing can stall verbose builds.
        # Retried because an engine that has just finished updating can accept the
        # connection and still fail the first call; the second attempt then works.
        # Anything genuinely wrong fails both times and still surfaces to the user.
        foreach ($attempt in 1..2) {
            & $script:dockerExecutable @composeArguments >> $logPath 2>&1
            $composeExitCode = $LASTEXITCODE
            if ($composeExitCode -eq 0) { break }
            if ($attempt -lt 2) {
                Write-ProgressLog 'Docker was not ready yet; retrying once...'
                Start-Sleep -Seconds 20
            }
        }
    } finally { $ErrorActionPreference = $previousPreference }
    if ($composeExitCode -ne 0) { throw 'Docker could not start Indexify. See the startup log for details.' }

    Write-ProgressLog 'Waiting for the portal and database to respond...'
    $portalDeadline = (Get-Date).AddMinutes(2)
    do {
        try {
            $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8777/health' -TimeoutSec 15
            $readiness = Invoke-RestMethod -Uri 'http://127.0.0.1:8777/ready' -TimeoutSec 15
            $portal = Invoke-WebRequest -UseBasicParsing -Uri $portalUrl -TimeoutSec 15
            if ($portal.StatusCode -ne 200 -or -not $health.pgvector_connected -or -not $readiness.ready) { throw 'Not ready' }
            break
        } catch {
            if ((Get-Date) -ge $portalDeadline) { throw 'The portal or database did not become ready. See the Docker status.' }
            Start-Sleep -Seconds 2
        }
    } while ($true)
    # Docker cannot identify a Windows browser as loopback. A host-only helper
    # supplies a session to the exact local portal Origin using Docker authority.
    $sessionHealthUrl = 'http://127.0.0.1:18777/health'
    $sessionHealth = $null
    try { $sessionHealth = Invoke-RestMethod -Uri $sessionHealthUrl -TimeoutSec 2 } catch { }
    if (-not $sessionHealth) {
        $nodeCommand = Get-Command node.exe -ErrorAction SilentlyContinue
        $nodeExecutable = if ($nodeCommand) { $nodeCommand.Source } else { Join-Path $env:ProgramFiles 'nodejs/node.exe' }
        if (-not (Test-Path -LiteralPath $nodeExecutable)) { throw 'Node.js is required for local portal sign-in.' }
        $sessionScript = Join-Path $projectDirectory 'scripts/docker-local-session.cjs'
        Start-Process -FilePath $nodeExecutable -ArgumentList @(('"' + $sessionScript + '"'), ('"' + $script:dockerExecutable + '"')) -WorkingDirectory $projectDirectory -WindowStyle Hidden | Out-Null
        $sessionDeadline = (Get-Date).AddSeconds(10)
        do {
            Start-Sleep -Milliseconds 250
            try { $sessionHealth = Invoke-RestMethod -Uri $sessionHealthUrl -TimeoutSec 2 } catch { }
        } while (-not $sessionHealth -and (Get-Date) -lt $sessionDeadline)
    }
    if (-not $sessionHealth -or $sessionHealth.service -ne 'holycow-local-session' -or $sessionHealth.version -ne 1 -or $sessionHealth.project -ne $projectDirectory) {
        throw 'Local portal sign-in could not start. Check whether port 18777 is used by another application.'
    }
    # Prewarm Docker access and verify actual authorization before opening a tab.
    # Keep credentials in memory only; never write this response to the log.
    Write-ProgressLog 'Verifying local administrator access to companies...'
    $accessDeadline = (Get-Date).AddMinutes(2)
    do {
        try {
            $localSession = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:18777/session' -Headers @{Origin='http://127.0.0.1:8777'; 'x-holycow-local-session'='1'} -TimeoutSec 50
            if (-not $localSession.global.super_admin_key) { throw 'No session' }
            $authorizedCompanies = Invoke-RestMethod -Uri 'http://127.0.0.1:8777/v1/admin/companies' -Headers @{'x-super-admin-key'=$localSession.global.super_admin_key} -TimeoutSec 15
            if (-not $authorizedCompanies.ok) { throw 'No company access' }
            break
        } catch {
            if ((Get-Date) -ge $accessDeadline) { throw 'Local administrator sign-in did not become ready. Restart Indexify Docker.' }
            Start-Sleep -Seconds 2
        } finally { $localSession = $null }
    } while ($true)
    Write-ProgressLog "Indexify is ready: $portalUrl"
    if (-not $NoBrowser) { Start-Process $portalUrl | Out-Null }
} catch {
    $failure = $_.Exception.Message
    Write-ProgressLog $failure
    if (-not $NoErrorDialog) {
        $popup = New-Object -ComObject WScript.Shell
        $popup.Popup("$failure`n`nStartup log: $logPath", 0, 'Indexify startup', 16) | Out-Null
    }
    exit 1
} finally {
    if ($hasLock) { $launchMutex.ReleaseMutex() }
    $launchMutex.Dispose()
}
