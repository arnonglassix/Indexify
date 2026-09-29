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

function Get-KnownDockerSocketFailure([datetime]$SinceUtc) {
    $backendLog = Join-Path $env:LOCALAPPDATA 'Docker/log/host/com.docker.backend.exe.log'
    if (-not (Test-Path -LiteralPath $backendLog)) { return $null }
    $lines = @(Get-Content -LiteralPath $backendLog -Tail 300 -ErrorAction SilentlyContinue)
    [array]::Reverse($lines)
    foreach ($line in $lines) {
        if ($line -notmatch '^\[([^\]]+)\].*initializing (Ingest server|Secrets Engine):.*(sailor-ingest|engine)\.sock:.*The file cannot be accessed by the system') { continue }
        $timestamp = $Matches[1]
        $service = $Matches[2]
        $socket = $Matches[3]
        $loggedAt = [datetimeoffset]::MinValue
        if (-not [datetimeoffset]::TryParse($timestamp, [ref]$loggedAt) -or $loggedAt.UtcDateTime -lt $SinceUtc) { continue }
        if ($service -eq 'Ingest server' -and $socket -eq 'sailor-ingest') { return 'run' }
        if ($service -eq 'Secrets Engine' -and $socket -eq 'engine') { return 'docker-secrets-engine' }
    }
    return $null
}

function Repair-KnownDockerSocketFailure([string]$DirectoryName) {
    if (Test-DockerReady) { return }
    if ($DirectoryName -notin @('run', 'docker-secrets-engine')) { throw 'Unknown Docker socket directory.' }
    $parent = if ($DirectoryName -eq 'run') { Join-Path $env:LOCALAPPDATA 'Docker' } else { $env:LOCALAPPDATA }
    $parent = [IO.Path]::GetFullPath($parent)
    $socketDirectory = [IO.Path]::GetFullPath((Join-Path $parent $DirectoryName))
    if ((Split-Path -Parent $socketDirectory) -ne $parent) {
        throw 'The Docker socket directory could not be verified.'
    }
    # A failure logged before an earlier attempt moved the directory aside: there is
    # nothing left to move, and a fresh Docker Desktop start recreates it.
    $present = Test-Path -LiteralPath $socketDirectory
    if ($present) {
        $socketItem = Get-Item -LiteralPath $socketDirectory -Force
        if (-not $socketItem.PSIsContainer -or ($socketItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'The Docker socket directory is not a regular directory.'
        }
    }
    # The failed Docker Desktop instance holds the broken socket. Preserve the
    # directory for diagnosis; never remove it or any Docker image/data volume.
    foreach ($name in @('Docker Desktop', 'com.docker.backend', 'com.docker.build', 'vpnkit')) {
        Get-Process -Name $name -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep -Seconds 3
    if ($present) {
        $aside = $DirectoryName + '-stale-' + (Get-Date -Format 'yyyyMMddHHmmss')
        Rename-Item -LiteralPath $socketDirectory -NewName $aside -ErrorAction Stop
        Write-ProgressLog "Preserved the failed Docker $DirectoryName socket directory and retrying Docker Desktop."
    } else {
        Write-ProgressLog "The failed Docker $DirectoryName socket directory was already moved aside; retrying Docker Desktop."
    }
}

function Continue-RestoredDockerVersion {
    try {
        Add-Type -AssemblyName UIAutomationClient
        $root = [System.Windows.Automation.AutomationElement]::RootElement
        foreach ($process in @(Get-Process -Name 'Docker Desktop' -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 })) {
            $processCondition = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ProcessIdProperty, $process.Id)
            $window = $root.FindFirst([System.Windows.Automation.TreeScope]::Children, $processCondition)
            if (-not $window) { continue }
            $messageCondition = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::NameProperty, 'An error occurred while applying the update. The previous version of Docker Desktop has been restored and is ready to use.')
            $message = $window.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $messageCondition)
            if (-not $message) { continue }
            $buttonCondition = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::NameProperty, 'Continue')
            $button = $window.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $buttonCondition)
            if (-not $button) { continue }
            $button.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
            Write-ProgressLog 'Continuing with the already restored Docker Desktop version.'
            return $true
        }
    } catch { }
    return $false
}

try {
    try { $hasLock = $launchMutex.WaitOne(0) }
    catch [Threading.AbandonedMutexException] { $hasLock = $true }
    if (-not $hasLock) { throw 'Indexify startup is already running. Please wait for the portal to open.' }
    Set-Location -LiteralPath $projectDirectory
    $dockerCommand = Get-Command docker.exe -ErrorAction SilentlyContinue
    $script:dockerExecutable = if ($dockerCommand) { $dockerCommand.Source } else { Join-Path $env:ProgramFiles 'Docker/Docker/resources/bin/docker.exe' }
    if (-not (Test-Path -LiteralPath $script:dockerExecutable)) { throw 'Docker Desktop is not installed.' }

    # The portal is served from a separate host mount. A missing or stale build
    # must be repaired even when -NoBuild skips rebuilding the Docker image.
    $nodeCommand = Get-Command node.exe -ErrorAction SilentlyContinue
    $nodeExecutable = if ($nodeCommand) { $nodeCommand.Source } else { Join-Path $env:ProgramFiles 'nodejs/node.exe' }
    if (-not (Test-Path -LiteralPath $nodeExecutable)) { throw 'Node.js is required for the local portal.' }
    $portalCheck = Join-Path $projectDirectory 'scripts/admin-portal/scripts/portal-runtime-ready.cjs'
    $portalStatus = & $nodeExecutable $portalCheck
    $portalCheckExitCode = $LASTEXITCODE
    if ($portalCheckExitCode -eq 10) {
        Write-ProgressLog "Building and publishing the portal: $portalStatus"
        $npmCommand = Get-Command npm.cmd -ErrorAction SilentlyContinue
        if (-not $npmCommand) { throw 'npm is required to build the local portal.' }
        Push-Location (Join-Path $projectDirectory 'scripts/admin-portal')
        try {
            & $npmCommand.Source run build >> $logPath 2>&1
            if ($LASTEXITCODE -ne 0) { throw 'Portal build failed. See the startup log for details.' }
        } finally { Pop-Location }
        & $nodeExecutable $portalCheck | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'The built portal is incomplete. See the startup log for details.' }
    } elseif ($portalCheckExitCode -ne 0) {
        throw 'Portal preflight failed. Check the portal build configuration.'
    }

    if (-not (Test-DockerReady)) {
        Write-ProgressLog 'Starting Docker Desktop...'
        $desktopExecutable = Join-Path $env:ProgramFiles 'Docker/Docker/Docker Desktop.exe'
        if (-not (Test-Path -LiteralPath $desktopExecutable)) { throw 'Docker Desktop executable was not found.' }
        # A failed Desktop dialog can remain open between launcher attempts. A
        # recent matching error still belongs to this cold-start incident.
        $desktopStartUtc = (Get-Date).ToUniversalTime().AddMinutes(-15)
        Start-Process -FilePath $desktopExecutable -WindowStyle Hidden | Out-Null
        $dockerDeadline = (Get-Date).AddMinutes(4)
        $recoveredSocketDirectories = @()
        $updateDialogContinued = $false
        $nextDialogCheck = Get-Date
        while (-not (Test-DockerReady)) {
            if (-not $updateDialogContinued -and (Get-Date) -ge $nextDialogCheck) {
                $updateDialogContinued = Continue-RestoredDockerVersion
                $nextDialogCheck = (Get-Date).AddSeconds(5)
            }
            $failedSocketDirectory = Get-KnownDockerSocketFailure $desktopStartUtc
            if ($failedSocketDirectory -and $failedSocketDirectory -in $recoveredSocketDirectories) {
                throw "Docker Desktop's $failedSocketDirectory socket failure recurred after recovery. Check Docker Desktop and security software."
            }
            if ($failedSocketDirectory) {
                Repair-KnownDockerSocketFailure $failedSocketDirectory
                $recoveredSocketDirectories += $failedSocketDirectory
                $desktopStartUtc = (Get-Date).ToUniversalTime()
                $updateDialogContinued = $false
                Start-Process -FilePath $desktopExecutable -WindowStyle Hidden | Out-Null
                $dockerDeadline = (Get-Date).AddMinutes(4)
            }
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
