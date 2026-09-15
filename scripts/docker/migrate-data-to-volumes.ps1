# Moves out_catalogs/ and state/ from host folders into the Docker volumes that
# docker-compose.yml mounts by default (holycow_out, holycow_state).
#
# Safe to re-run: it refuses while a crawl is running, compares file counts and sizes
# before switching anything, and never deletes the host folders -- they stay behind
# as a backup until you remove them yourself.
param(
    # Sync into a volume that already holds files (for example after an interrupted
    # run): unchanged files are skipped, and files missing on the host are removed.
    [switch]$Force
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$project = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Set-Location -LiteralPath $project

function Step([string]$Message) { Write-Host ('[' + (Get-Date -Format 'HH:mm:ss') + '] ' + $Message) }

function Invoke-Docker {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $output = & docker @args 2>&1
        if ($LASTEXITCODE -ne 0) { throw "docker $($args -join ' ') failed:`n$($output -join "`n")" }
        return $output
    } finally { $ErrorActionPreference = $previous }
}

# Runs inside a container with the host folder at /from and the volume at /to.
# Kept in a file rather than passed as an argument: Windows PowerShell drops the
# double quotes inside arguments it hands to native programs.
$copyScript = @'
set -eu
prune() { for name in $EXCLUDE; do printf -- '-path ./%s -prune -o ' "$name"; done; }
if [ -n "$(find /to -mindepth 1 -maxdepth 1 | head -n 1)" ] && [ "$REPLACE" != 1 ]; then
  echo NOT_EMPTY; exit 3
fi
for entry in /from/* /from/.[!.]* /from/..?*; do
  [ -e "$entry" ] || continue
  name=${entry#/from/}
  skip=0
  for excluded in $EXCLUDE; do [ "$name" = "$excluded" ] && skip=1; done
  [ "$skip" = 1 ] && continue
  # -u skips files an earlier run already copied unchanged (-a keeps their times).
  cp -a -u "$entry" /to/
done
# Anything an earlier run copied that is gone from the host would skew the count.
cd /to
find . $(prune) -type f -print | while IFS= read -r file; do
  [ -e "/from/$file" ] || rm -f -- "$file"
done
tally() { cd "$1" && find . $(prune) -type f -printf '%s\n' | awk '{n++; s+=$1} END {print n+0, "files,", s+0, "bytes"}'; }
source_tally=$(tally /from)
copied_tally=$(tally /to)
echo "host:   $source_tally"
echo "volume: $copied_tally"
[ "$source_tally" = "$copied_tally" ]
'@

# The embedding model has its own volume (holycow_models), so state/models stays out.
$targets = @(
    @{ Folder = 'out_catalogs'; Volume = 'holycow_out'; Exclude = @() },
    @{ Folder = 'state'; Volume = 'holycow_state'; Exclude = @('models') }
)

$config = (Invoke-Docker compose config --format json) -join "`n" | ConvertFrom-Json
$projectName = $config.name
$image = $config.services.'holycow-backend'.image
foreach ($target in $targets) {
    if (-not (Test-Path -LiteralPath (Join-Path $project $target.Folder))) { throw "Folder $($target.Folder) was not found; nothing to move." }
}

# A crawl writes into out_catalogs while it runs; copying mid-crawl would split it.
$running = (Invoke-Docker ps --filter "label=com.docker.compose.project=$projectName" --filter 'label=com.docker.compose.service=holycow-backend' --format '{{.Names}}') | Select-Object -First 1
if ($running) {
    # Skips its own pid: this check's command line names the module it looks for.
    $crawl = Invoke-Docker exec $running python -c "import os`nfor p in os.listdir('/proc'):`n    if p.isdigit() and int(p) != os.getpid():`n        try: c = open('/proc/%s/cmdline' % p, 'rb').read()`n        except OSError: continue`n        if b'backend.services.crawler_process' in c: print(p)"
    if ($crawl) { throw 'A crawl is running. Wait for it to finish (or stop it in the portal), then run this again.' }
}

$scriptFile = Join-Path ([IO.Path]::GetTempPath()) 'holycow-migrate-to-volume.sh'
[IO.File]::WriteAllText($scriptFile, ($copyScript -replace "`r", ''), (New-Object Text.UTF8Encoding($false)))

Step 'Stopping the backend so nothing writes while copying...'
Invoke-Docker compose stop holycow-backend | Out-Null

try {
    foreach ($target in $targets) {
        $volume = "${projectName}_$($target.Volume)"
        if (-not (Invoke-Docker volume ls --quiet --filter "name=^${volume}$")) {
            # Labelled the way Compose labels its own volumes, so Compose adopts it silently.
            Invoke-Docker volume create --label "com.docker.compose.project=$projectName" --label "com.docker.compose.volume=$($target.Volume)" $volume | Out-Null
        }
        $hostPath = Join-Path $project $target.Folder
        # Not $force: PowerShell names are case-insensitive, so that would be the switch.
        $replaceFlag = if ($Force) { '1' } else { '0' }
        Step "Copying $($target.Folder) into volume $volume (slow through the Windows folder mount)..."
        $previous = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        $output = & docker run --rm -v "${hostPath}:/from:ro" -v "${volume}:/to" -v "${scriptFile}:/migrate.sh:ro" `
            -e "EXCLUDE=$($target.Exclude -join ' ')" -e "REPLACE=$replaceFlag" --entrypoint sh $image /migrate.sh 2>&1
        $code = $LASTEXITCODE
        $ErrorActionPreference = $previous
        $output | ForEach-Object { Write-Host "    $_" }
        if ($code -ne 0) {
            Step 'Starting the backend again on the unchanged setup.'
            Invoke-Docker compose start holycow-backend | Out-Null
            if ($output -match 'NOT_EMPTY') { throw "Volume $volume already holds files. Re-run with -Force to sync it with the host folder." }
            throw "Copy of $($target.Folder) did not match (files and bytes differ). Nothing was switched."
        }
    }
} finally {
    Remove-Item -LiteralPath $scriptFile -ErrorAction SilentlyContinue
}

# .env may still pin the old host folders, which would override the volume defaults.
$envFile = Join-Path $project '.env'
if (Test-Path -LiteralPath $envFile) {
    $lines = Get-Content -LiteralPath $envFile -Encoding UTF8
    $updated = $lines | ForEach-Object { if ($_ -match '^\s*(CATALOG_OUT_HOST|STATE_ROOT_HOST)\s*=') { "# $_  (moved into Docker volumes)" } else { $_ } }
    if (($updated -join "`n") -ne ($lines -join "`n")) {
        [IO.File]::WriteAllLines($envFile, [string[]]$updated, (New-Object Text.UTF8Encoding($false)))
        Step 'Commented out CATALOG_OUT_HOST / STATE_ROOT_HOST in .env.'
    }
}

Step 'Recreating the backend on the volumes...'
Invoke-Docker compose up -d --wait --wait-timeout 300 holycow-backend | Out-Null
$health = Invoke-RestMethod -Uri 'http://127.0.0.1:8777/health' -TimeoutSec 15
Step "Backend is up (database connected: $($health.pgvector_connected))."
Step 'Done. The folders out_catalogs/ and state/ were left untouched as a backup; delete them once you are satisfied.'
