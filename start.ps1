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
if ($offline) {
    $env:HF_HUB_OFFLINE = '1'
    $env:TRANSFORMERS_OFFLINE = '1'
    $env:OLLAMA_NO_CLOUD = '1'
}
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

$requirementsFile = Join-Path $PSScriptRoot 'services/api/requirements.txt'
$requirementsStamp = Join-Path $PSScriptRoot '.venv\.requirements.sha256'
$requirementsHash = (& $python -c 'import hashlib, pathlib, sys; print(hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest())' $requirementsFile).Trim().ToLowerInvariant()
if ($LASTEXITCODE -ne 0 -or -not $requirementsHash) { throw 'Failed to hash services/api/requirements.txt.' }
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
    $installOptions = @('-r', $requirementsFile)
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

$lanMode = $Mobile.IsPresent -or ($env:COMPANION_LAN_ACCESS -match '^(?i:1|true|yes|on)$')
$tlsCertPath = $TlsCert.Trim()
$tlsKeyPath = $TlsKey.Trim()
if ([bool]$tlsCertPath -xor [bool]$tlsKeyPath) {
    throw 'Provide both -TlsCert and -TlsKey together to enable HTTPS.'
}
$useTls = [bool]($tlsCertPath -and $tlsKeyPath)
if ($useTls) {
    if (-not (Test-Path -LiteralPath $tlsCertPath -PathType Leaf)) {
        throw "TLS certificate file not found: $tlsCertPath"
    }
    if (-not (Test-Path -LiteralPath $tlsKeyPath -PathType Leaf)) {
        throw "TLS private key file not found: $tlsKeyPath"
    }
}

$bindHost = if ($lanMode) { '0.0.0.0' } else { '127.0.0.1' }
$portCheck = @'
import socket
import sys

with socket.socket() as listener:
    if sys.platform == 'win32':
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        listener.bind((sys.argv[1], int(sys.argv[2])))
        listener.listen(1)
    except OSError:
        raise SystemExit(1) from None
'@
& $python -c $portCheck $bindHost $Port
if ($LASTEXITCODE -ne 0) {
    if ($lanMode) {
        throw "Cannot bind LAN port $Port. Close the other app or choose a different port."
    }
    throw "Cannot bind loopback port $Port. Close the other app or choose a different port."
}

$env:PYTHONPATH = Join-Path $PSScriptRoot 'services/api'
$env:COMPANION_PORT = "$Port"
if ($lanMode) {
    $env:COMPANION_LAN_ACCESS = '1'
}
if ($LanHost.Trim()) {
    $env:COMPANION_LAN_HOST = $LanHost.Trim()
}
if ($useTls) {
    $env:COMPANION_TLS_ENABLED = '1'
}

$scheme = if ($useTls) { 'https' } else { 'http' }
$url = "${scheme}://127.0.0.1:$Port"
$healthPoll = @'
import json
import ssl
import sys
import time
from urllib.error import URLError
from urllib.request import HTTPSHandler, ProxyHandler, build_opener

address = sys.argv[1]
handlers = [ProxyHandler({})]
if address.startswith('https://'):
    handlers.append(HTTPSHandler(context=ssl._create_unverified_context()))
opener = build_opener(*handlers)
deadline = time.monotonic() + 30
while time.monotonic() < deadline:
    try:
        with opener.open(f'{address}/healthz', timeout=1) as response:
            if response.status == 200:
                payload = json.loads(response.read().decode('utf-8'))
                if isinstance(payload, dict) and payload.get('ok'):
                    raise SystemExit(0)
    except (URLError, OSError, ValueError):
        pass
    time.sleep(0.25)
raise SystemExit(1)
'@
$browserJob = $null
if (-not $NoBrowser) {
    $browserJob = Start-Job -ArgumentList $url, $python, $healthPoll -ScriptBlock {
        param($address, $py, $script)
        & $py -c $script $address
        if ($LASTEXITCODE -eq 0) {
            Start-Process $address
        }
    }
}
$uvicornArgs = @('-m', 'uvicorn', 'app.main:app', '--host', $bindHost, '--port', "$Port", '--no-proxy-headers')
if ($useTls) {
    $uvicornArgs += @('--ssl-certfile', $tlsCertPath, '--ssl-keyfile', $tlsKeyPath)
}
if ($lanMode) {
    Write-Host "[Companion Space] Mobile LAN mode enabled on ${bindHost}:${Port} (connect phone on the same Wi-Fi; allow TCP ${Port} in firewall)."
}
$ttsProcess = $null
try {
    $ttsUrl = $env:COMPANION_LOCAL_NEURAL_TTS_URL
    if (-not $NoLocalTts -and $env:COMPANION_BUILTIN_NEURAL_TTS -notmatch '^(?i:0|false|no|off)$' -and
        (-not $ttsUrl -or $ttsUrl.TrimEnd('/') -eq 'http://127.0.0.1:8001')) {
        $ttsPython = if ($env:COMPANION_TTS_PYTHON) {
            $env:COMPANION_TTS_PYTHON
        } elseif (Test-Path -LiteralPath (Join-Path $PSScriptRoot '.venv-tts\Scripts\python.exe') -PathType Leaf) {
            Join-Path $PSScriptRoot '.venv-tts\Scripts\python.exe'
        } elseif (Test-Path -LiteralPath 'F:\Gemini\envs\local-tts-venv\Scripts\python.exe' -PathType Leaf) {
            'F:\Gemini\envs\local-tts-venv\Scripts\python.exe'
        } else {
            ''
        }
        & $python -c $portCheck '127.0.0.1' 8001
        if ($LASTEXITCODE -ne 0) {
            Write-Host '[Companion Space] Port 8001 already has a listener. Checking the existing local voice in settings.'
        } elseif ($ttsPython -and (Test-Path -LiteralPath $ttsPython -PathType Leaf) -and
                  (Get-Command nvidia-smi.exe -ErrorAction SilentlyContinue)) {
            $cudaDevices = & nvidia-smi.exe -L
            if ($LASTEXITCODE -ne 0 -or -not ($cudaDevices -match '^GPU [0-9]+:')) {
                Write-Host '[Companion Space] No CUDA device detected. Using configured voice fallback.'
                $cudaDevices = $null
            }
            $launcher = Join-Path $PSScriptRoot 'START-LOCAL-TTS.ps1'
            $ttsArguments = @(
                '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ('"{0}"' -f $launcher),
                '-PythonExe', ('"{0}"' -f $ttsPython), '-CachedOnly'
            )
            if ($cudaDevices) {
                try {
                    $ttsProcess = Start-Process -FilePath 'powershell.exe' -ArgumentList $ttsArguments -WindowStyle Hidden -PassThru
                    Write-Host '[Companion Space] Local neural voice starting. Check readiness in Tutor settings.'
                } catch {
                    Write-Warning '[Companion Space] Local neural voice could not start. Check Tutor settings.'
                }
            }
        }
    }
    & $python @uvicornArgs
    exit $LASTEXITCODE
} finally {
    if ($ttsProcess -and -not $ttsProcess.HasExited) {
        $owned = @($ttsProcess.Id)
        $started = $ttsProcess.StartTime
        for ($index = 0; $index -lt $owned.Count; $index++) {
            $children = Get-CimInstance Win32_Process -Filter "ParentProcessId=$($owned[$index])" -ErrorAction SilentlyContinue |
                Where-Object { $_.CreationDate -ge $started }
            $owned += @($children | ForEach-Object { [int]$_.ProcessId })
        }
        Stop-Process -Id $owned -ErrorAction SilentlyContinue
    }
    if ($browserJob) {
        Stop-Job -Job $browserJob -ErrorAction SilentlyContinue
        Remove-Job -Job $browserJob -ErrorAction SilentlyContinue
    }
}
