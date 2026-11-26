param([string]$DesktopDirectory = [Environment]::GetFolderPath('Desktop'))

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$iconPath = Join-Path $PSScriptRoot 'indexify.ico'

# Render the existing public/indexify.svg geometry at Windows icon sizes.
Add-Type -AssemblyName System.Drawing
$frames = @()
foreach ($size in @(16, 32, 48, 64, 128, 256)) {
    $bitmap = New-Object Drawing.Bitmap($size, $size)
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    $graphics.SmoothingMode = 'AntiAlias'
    $graphics.ScaleTransform(($size / 64.0), ($size / 64.0))
    $background = New-Object Drawing.SolidBrush([Drawing.ColorTranslator]::FromHtml('#100921'))
    $green = New-Object Drawing.SolidBrush([Drawing.ColorTranslator]::FromHtml('#c8ff65'))
    $purple = New-Object Drawing.SolidBrush([Drawing.ColorTranslator]::FromHtml('#a78bfa'))
    $shape = New-Object Drawing.Drawing2D.GraphicsPath
    $shape.AddArc(0, 0, 32, 32, 180, 90)
    $shape.AddArc(32, 0, 32, 32, 270, 90)
    $shape.AddArc(32, 32, 32, 32, 0, 90)
    $shape.AddArc(0, 32, 32, 32, 90, 90)
    $shape.CloseFigure()
    $graphics.FillPath($background, $shape)
    $graphics.FillRectangle($green, 20, 17, 24, 7)
    $graphics.FillRectangle($green, 28, 24, 8, 16)
    $graphics.FillRectangle($green, 20, 40, 24, 7)
    $graphics.FillEllipse($purple, 44, 11, 10, 10)
    $stream = New-Object IO.MemoryStream
    $bitmap.Save($stream, [Drawing.Imaging.ImageFormat]::Png)
    $frames += ,@{ Size = $size; Bytes = $stream.ToArray() }
    $stream.Dispose(); $shape.Dispose(); $graphics.Dispose(); $bitmap.Dispose()
    $background.Dispose(); $green.Dispose(); $purple.Dispose()
}
$file = [IO.File]::Create($iconPath)
$writer = New-Object IO.BinaryWriter($file)
try {
    $writer.Write([uint16]0); $writer.Write([uint16]1); $writer.Write([uint16]$frames.Count)
    $offset = 6 + 16 * $frames.Count
    foreach ($frame in $frames) {
        $dimension = if ($frame.Size -eq 256) { 0 } else { $frame.Size }
        $writer.Write([byte]$dimension); $writer.Write([byte]$dimension)
        $writer.Write([byte]0); $writer.Write([byte]0)
        $writer.Write([uint16]1); $writer.Write([uint16]32)
        $writer.Write([uint32]$frame.Bytes.Length); $writer.Write([uint32]$offset)
        $offset += $frame.Bytes.Length
    }
    foreach ($frame in $frames) { $writer.Write([byte[]]$frame.Bytes) }
} finally { $writer.Dispose(); $file.Dispose() }

$shell = New-Object -ComObject WScript.Shell
$shortcutPath = Join-Path $DesktopDirectory 'Indexify Docker.lnk'
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/powershell.exe'
$shortcut.Arguments = '-NoProfile -ExecutionPolicy Bypass -File "' + (Join-Path $project 'start_holycow_docker.ps1') + '" -NoBuild'
$shortcut.WorkingDirectory = $project
$shortcut.IconLocation = $iconPath + ',0'
$shortcut.Description = 'Start Indexify with Docker, wait for the server and open the portal.'
$shortcut.WindowStyle = 7
$shortcut.Save()
Write-Output $shortcutPath
