<#
Makes sure the loopback-only sign-in helper (scripts/docker-local-session.cjs) is running.

Docker cannot identify a Windows browser as loopback, so the portal gets its local
administrator session from this host-only helper. It is used by the desktop launcher
and, after scripts/install-local-signin.ps1, at every Windows logon -- Docker Desktop
and the containers already start by themselves, and without the helper the portal
opened directly asks for keys.

The helper is lazy: it runs `docker compose exec` only when the portal asks, so starting
it before Docker is ready is safe. Nothing is printed except a failure, and never a key.
Exit code 0 means the helper answers and is this project's.
#>
param(
    [string]$ProjectDirectory = (Split-Path -Parent $PSScriptRoot),
    [string]$NodeExecutable = '',
    [string]$DockerExecutable = '',
    [int]$TimeoutSeconds = 10
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$healthUrl = 'http://127.0.0.1:18777/health'

function Get-SessionHealth {
    try { return Invoke-RestMethod -Uri $healthUrl -TimeoutSec 2 } catch { return $null }
}

function Test-ProjectSessionHelper($health) {
    return $health -and $health.service -eq 'holycow-local-session' -and $health.version -eq 1 -and $health.project -eq $ProjectDirectory
}

$health = Get-SessionHealth
if (-not (Test-ProjectSessionHelper $health)) {
    if ($health) { throw 'Local portal sign-in could not start. Check whether port 18777 is used by another application.' }
    if (-not $NodeExecutable) {
        . (Join-Path $PSScriptRoot 'resolve-node.ps1')
        $NodeExecutable = Resolve-IndexifyNode -ProjectDirectory $ProjectDirectory
    }
    if (-not (Test-Path -LiteralPath $NodeExecutable)) { throw 'Node.js is required for the local portal sign-in.' }
    if (-not $DockerExecutable) {
        $docker = Get-Command docker.exe -ErrorAction SilentlyContinue
        $DockerExecutable = if ($docker) { $docker.Source } else { Join-Path $env:ProgramFiles 'Docker/Docker/resources/bin/docker.exe' }
    }
    $script = Join-Path $ProjectDirectory 'scripts/docker-local-session.cjs'
    if (-not (Test-Path -LiteralPath $script)) { throw "The local sign-in helper was not found: $script" }
    Start-Process -FilePath $NodeExecutable -ArgumentList @(('"' + $script + '"'), ('"' + $DockerExecutable + '"')) `
        -WorkingDirectory $ProjectDirectory -WindowStyle Hidden | Out-Null
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    do {
        Start-Sleep -Milliseconds 250
        $health = Get-SessionHealth
    } while (-not $health -and (Get-Date) -lt $deadline)
}
if (-not (Test-ProjectSessionHelper $health)) {
    throw 'Local portal sign-in could not start. Check whether port 18777 is used by another application.'
}
& (Join-Path $ProjectDirectory 'scripts/start-local-browser.ps1') -ProjectDirectory $ProjectDirectory -DockerExecutable $DockerExecutable
