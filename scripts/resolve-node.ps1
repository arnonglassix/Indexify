function Resolve-IndexifyNode {
    param([Parameter(Mandatory = $true)][string]$ProjectDirectory)

    # Desktop/logon processes may have an old PATH or different LOCALAPPDATA.
    # Prefer stable per-user installations, including the migrated host runtime.
    $candidates = @()
    foreach ($root in @($env:LOCALAPPDATA, [Environment]::GetFolderPath('LocalApplicationData'))) {
        if ($root) { $candidates += Join-Path $root 'Indexify/tools/node/node.exe' }
    }
    $candidates += Join-Path (Split-Path -Parent $ProjectDirectory) '.tools/node.exe'
    if ($env:ProgramFiles) { $candidates += Join-Path $env:ProgramFiles 'nodejs/node.exe' }
    $command = Get-Command node.exe -ErrorAction SilentlyContinue
    if ($command) { $candidates += $command.Source }
    foreach ($candidate in ($candidates | Select-Object -Unique)) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            return [IO.Path]::GetFullPath($candidate)
        }
    }
    throw 'Node.js was not found in the Indexify runtime or installed locations.'
}
