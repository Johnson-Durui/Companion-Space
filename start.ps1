[CmdletBinding()]
param(
    [ValidateSet('default', 'cn')][string]$Mirror = 'default',
    [ValidateRange(1, 65535)][int]$Port = 8000,
    [Alias('Lan')][switch]$Mobile,
    [string]$LanHost = '',
    [string]$TlsCert = '',
    [string]$TlsKey = '',
    [switch]$NoBrowser,
    [ValidateSet('Online', 'Offline')][string]$Mode,
    [switch]$NoLocalTts,
    [switch]$Reinstall
)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if ($Mode) {
    $env:COMPANION_OFFLINE = if ($Mode -eq 'Offline') { '1' } else { '0' }
}
$offline = $env:COMPANION_OFFLINE -match '^(?i:1|true|yes|on)$'
$uv = Get-Command uv.exe -ErrorAction SilentlyContinue
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$versionCheck = 'import sys; sys.exit(sys.version_info < (3, 12))'

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    if ($offline) { throw 'Prepare the application environment in Online mode before starting Offline mode.' }
    $interpreter = $null
    $candidates = @(
        @{ Name = 'py.exe'; Arguments = @('-3') }
        @{ Name = 'python3.exe'; Arguments = @() }
        @{ Name = 'python.exe'; Arguments = @() }
    )
    foreach ($candidate in $candidates) {
        $command = Get-Command $candidate.Name -ErrorAction SilentlyContinue
        if (-not $command) { continue }
        $probeArguments = $candidate.Arguments + @(
            '-c',
            'import sys; print(sys.executable) if sys.version_info >= (3, 12) else sys.exit(1)'
        )
        $found = & $command.Source @probeArguments
        if ($LASTEXITCODE -eq 0 -and $found -and (Test-Path -LiteralPath $found -PathType Leaf)) {
            $interpreter = $found
            break
        }
    }
    if (-not $interpreter) { throw 'Install Python 3.12 or later, then start again.' }
    if ($uv) { & $uv.Source venv --python $interpreter .venv }
    else { & $interpreter -m venv .venv }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

& $python -c $versionCheck
if ($LASTEXITCODE -ne 0) { throw '.venv requires Python 3.12 or later. Recreate the environment before starting.' }

$requirementsFile = Join-Path $PSScriptRoot 'services/api/requirements.lock'
$requirementsStamp = Join-Path $PSScriptRoot '.venv\.requirements.sha256'
$requirementsHash = (& $python -c 'import hashlib, pathlib, sys; print(hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest())' $requirementsFile).Trim().ToLowerInvariant()
if ($LASTEXITCODE -ne 0 -or -not $requirementsHash) { throw 'Failed to hash services/api/requirements.lock.' }
$importCheck = @'
import sys
try:
    import fastapi
    import uvicorn
except Exception:
    sys.exit(1)
'@
$needsInstall = $Reinstall.IsPresent
if (-not $needsInstall) {
    $savedHash = ''
    if (Test-Path -LiteralPath $requirementsStamp -PathType Leaf) {
        $rawHash = Get-Content -LiteralPath $requirementsStamp -Raw
        if ($null -ne $rawHash) { $savedHash = $rawHash.Trim().ToLowerInvariant() }
    }
    if ($savedHash -ne $requirementsHash) {
        $needsInstall = $true
    } else {
        & $python -c $importCheck
        if ($LASTEXITCODE -ne 0) {
            $needsInstall = $true
        }
    }
}
if ($needsInstall -and $offline) {
    & $python -c $importCheck
    if ($Reinstall -or $LASTEXITCODE -ne 0) {
        throw 'Prepare Python dependencies in Online mode before starting Offline mode.'
    }
} elseif ($needsInstall) {
    $installOptions = @('--require-hashes', '-r', $requirementsFile)
    if ($Mirror -eq 'cn') { $installOptions += @('--index-url', 'https://pypi.tuna.tsinghua.edu.cn/simple') }
    if ($uv) { & $uv.Source pip install --python $python @installOptions }
    else { & $python -m pip install @installOptions }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Set-Content -LiteralPath $requirementsStamp -Value $requirementsHash -NoNewline -Encoding ASCII
}

if (-not (Test-Path -LiteralPath 'apps/web/dist/index.html' -PathType Leaf)) {
    if ($offline) { throw 'Build the web app in Online mode before starting Offline mode.' }
    if (-not (Get-Command npx.cmd -ErrorAction SilentlyContinue)) {
        throw 'Install Node.js 24 to build the web app from source.'
    }
    npx.cmd --yes npm@11.21.2 ci
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    npx.cmd --yes npm@11.21.2 run build --workspace web
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

# The launcher owns everything from here on: port, browser, phone mode, HTTPS and the optional GPU voice.
$env:PYTHONPATH = Join-Path $PSScriptRoot 'services/api'
$launchArgs = @('-m', 'app.launch')
if ($PSBoundParameters.ContainsKey('Port')) { $launchArgs += @('--port', "$Port") }
if ($NoBrowser) { $launchArgs += '--no-browser' }
if ($Mobile) { $launchArgs += '--mobile' }
if ($LanHost.Trim()) { $launchArgs += @('--lan-host', $LanHost.Trim()) }
if ($TlsCert.Trim()) { $launchArgs += @('--tls-cert', $TlsCert.Trim()) }
if ($TlsKey.Trim()) { $launchArgs += @('--tls-key', $TlsKey.Trim()) }
if ($NoLocalTts) { $launchArgs += '--no-local-tts' }
& $python @launchArgs
exit $LASTEXITCODE
