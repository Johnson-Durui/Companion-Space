# Proves a Windows download on this PC. The work happens in smoke_portable.py; see its --help.
[CmdletBinding()]
param(
    [string]$PackagePath,
    # Study data folder of an earlier version; it is copied, never changed.
    [string]$OldData,
    [string]$MotionPack,
    [string]$SmokeRoot,
    [switch]$KeepExtracted
)

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if (-not $PackagePath) {
    $candidate = Get-ChildItem -LiteralPath (Join-Path $repoRoot 'outputs') -Filter 'Companion-Space-*-windows-x64.zip' -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTimeUtc -Descending | Select-Object -First 1
    if (-not $candidate) { throw 'No download was found under outputs. Run scripts/build-portable.ps1 first.' }
    $PackagePath = $candidate.FullName
}
$python = Join-Path $repoRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { $python = (Get-Command python.exe).Source }
$options = @((Join-Path $PSScriptRoot 'smoke_portable.py'), $PackagePath)
if ($OldData) { $options += @('--old-data', $OldData) }
if ($MotionPack) { $options += @('--motion', $MotionPack) }
if ($SmokeRoot) { $options += @('--work', $SmokeRoot) }
if ($KeepExtracted) { $options += '--keep' }
& $python @options
exit $LASTEXITCODE
