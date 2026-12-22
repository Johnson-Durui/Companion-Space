# Builds the Windows downloads. The work happens in build_portable.py; see its --help.
[CmdletBinding()]
param(
    [ValidateSet('default', 'cn')][string]$Mirror = 'default',
    [string]$OutputDirectory,
    [switch]$SkipWebBuild,
    [switch]$KeepStaging,
    # The optional second download with the tutors' video clips.
    [switch]$Motion,
    # Pack every clip for your own PC. The result may not be passed on.
    [switch]$PersonalUse
)

$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '..\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    $found = Get-Command python.exe -ErrorAction SilentlyContinue
    if (-not $found) { throw 'Install Python 3.12 or later to build the downloads.' }
    $python = $found.Source
}
$options = @((Join-Path $PSScriptRoot 'build_portable.py'), '--mirror', $Mirror)
if ($OutputDirectory) { $options += @('--output', $OutputDirectory) }
if ($SkipWebBuild) { $options += '--skip-web-build' }
if ($KeepStaging) { $options += '--keep-staging' }
if ($Motion) { $options += '--motion' }
if ($PersonalUse) { $options += '--personal-use' }
& $python @options
exit $LASTEXITCODE
