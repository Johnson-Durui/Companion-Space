[CmdletBinding()]
param(
    [ValidateSet('default', 'cn')][string]$Mirror = 'default',
    [string]$OutputDirectory,
    [switch]$SkipWebBuild,
    [switch]$KeepStaging,
    [switch]$ExcludeVideoClips
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$version = '1.0.0'
$pythonVersion = '3.14.10'
$pythonArchive = "python-$pythonVersion-embed-amd64.zip"
$pythonUrl = "https://www.python.org/ftp/python/$pythonVersion/$pythonArchive"
$pythonSha256 = '90905e64a840557d8c1bc4f5b74db3d7ee85e3ffb217611cac1c7813acea4159'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$OutputDirectory = if ($OutputDirectory) { $OutputDirectory } else { Join-Path $root 'outputs' }
$output = [System.IO.Path]::GetFullPath($OutputDirectory)
$work = Join-Path $output '.portable-work'
$cache = Join-Path $output '.portable-cache'
$stage = Join-Path $work "Companion-Space-$version-windows-x64"
$runtime = Join-Path $stage 'runtime'
$artifactName = "Companion-Space-$version-windows-x64"
$artifactDirectory = Join-Path $output $artifactName
$artifactZip = Join-Path $output "$artifactName.zip"
$hostPython = Join-Path $root '.venv\Scripts\python.exe'

function Invoke-Checked {
    param([Parameter(Mandatory)][scriptblock]$Command, [Parameter(Mandatory)][string]$Failure)
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "$Failure (exit code $LASTEXITCODE)" }
}

function Copy-Tree {
    param([Parameter(Mandatory)][string]$RelativePath)
    $source = Join-Path $root $RelativePath
    if (-not (Test-Path -LiteralPath $source)) { throw "Required path is missing: $RelativePath" }
    $destination = Join-Path $stage $RelativePath
    $parent = Split-Path -Parent $destination
    New-Item -ItemType Directory -Path $parent -Force | Out-Null
    Copy-Item -LiteralPath $source -Destination $destination -Recurse -Force
}

if ($env:OS -ne 'Windows_NT') { throw 'The portable Windows package must be built on Windows.' }
if (-not (Test-Path -LiteralPath $hostPython -PathType Leaf)) {
    throw 'Create the project .venv with Python 3.14 x64 before building the portable package.'
}

$pythonProbe = & $hostPython -c "import platform,sys; print(f'{sys.version_info.major}.{sys.version_info.minor}|{platform.machine()}')"
if ($LASTEXITCODE -ne 0 -or $pythonProbe.Trim() -notmatch '^3\.14\|(AMD64|x86_64)$') {
    throw "The build .venv must use Python 3.14 x64; found '$pythonProbe'."
}

New-Item -ItemType Directory -Path $output -Force | Out-Null
if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force }
New-Item -ItemType Directory -Path $cache, $runtime -Force | Out-Null

if (-not $SkipWebBuild) {
    $npm = Get-Command npx.cmd -ErrorAction SilentlyContinue
    if (-not $npm) { throw 'Node.js 24 with npx.cmd is required to build the web app.' }
    Push-Location $root
    try {
        Invoke-Checked { & $npm.Source --yes npm@11.21.2 ci } 'npm ci failed'
        Invoke-Checked { & $npm.Source --yes npm@11.21.2 run build --workspace web } 'Web build failed'
    } finally { Pop-Location }
}
if (-not (Test-Path -LiteralPath (Join-Path $root 'apps\web\dist\index.html') -PathType Leaf)) {
    throw 'apps/web/dist/index.html is missing. Build the web app or omit -SkipWebBuild.'
}
foreach ($pwaAsset in @('manifest.webmanifest', 'sw.js', 'icons\icon-192.png', 'icons\icon-512.png', 'icons\icon-maskable-512.png')) {
    if (-not (Test-Path -LiteralPath (Join-Path $root "apps\web\dist\$pwaAsset") -PathType Leaf)) {
        throw "PWA asset missing from web dist: apps/web/dist/$pwaAsset. Rebuild the web app."
    }
}

$archivePath = Join-Path $cache $pythonArchive
if (-not (Test-Path -LiteralPath $archivePath -PathType Leaf) -or
    (Get-FileHash -LiteralPath $archivePath -Algorithm SHA256).Hash -ne $pythonSha256) {
    Invoke-WebRequest -Uri $pythonUrl -OutFile $archivePath -UseBasicParsing
}
$actualHash = (Get-FileHash -LiteralPath $archivePath -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actualHash -ne $pythonSha256) {
    throw "Embedded Python checksum mismatch: expected $pythonSha256, got $actualHash."
}
Expand-Archive -LiteralPath $archivePath -DestinationPath $runtime -Force

$pth = Get-ChildItem -LiteralPath $runtime -Filter 'python*._pth' | Select-Object -First 1
if (-not $pth) { throw 'Embedded Python path configuration was not found.' }
@(
    'python314.zip'
    '.'
    'Lib'
    'Lib\site-packages'
    '..\services\api'
    '..'
    'import site'
) | Set-Content -LiteralPath $pth.FullName -Encoding ascii

$sitePackages = Join-Path $runtime 'Lib\site-packages'
New-Item -ItemType Directory -Path $sitePackages -Force | Out-Null
$pipArgs = @(
    '-m', 'pip', 'install', '--disable-pip-version-check', '--no-compile', '--only-binary=:all:',
    '--target', $sitePackages,
    '-r', (Join-Path $root 'services\api\requirements.txt'),
    '-r', (Join-Path $root 'services\api\requirements-local-stt.txt')
)
if ($Mirror -eq 'cn') { $pipArgs += @('--index-url', 'https://pypi.tuna.tsinghua.edu.cn/simple') }
Invoke-Checked { & $hostPython @pipArgs } 'Portable dependency installation failed'

$copyApplication = "import shutil, sys; shutil.copytree(sys.argv[1], sys.argv[2], ignore=shutil.ignore_patterns('__pycache__', '*.py[co]'))"
Invoke-Checked {
    & $hostPython -c $copyApplication (Join-Path $root 'services\api\app') (Join-Path $stage 'services\api\app')
} 'Application source copy failed'
Copy-Tree 'services\api\requirements.txt'
Copy-Tree 'services\api\requirements-local-stt.txt'
Copy-Tree 'scripts\course_backup.py'
Copy-Tree 'COURSE-DATA.ps1'
Copy-Tree '课程备份与恢复.bat'
Copy-Tree 'START-LOCAL-TTS.ps1'
Copy-Tree 'services\tts\app.py'
Copy-Tree 'services\tts\requirements.txt'
Copy-Tree 'apps\web\dist'
Copy-Tree 'libs\prompts'
Copy-Tree 'libs\schemas'
Copy-Tree 'assets\avatars'
if ($ExcludeVideoClips) {
    $avatarRoot = Join-Path $stage 'assets\avatars'
    # Derived mouth atlases and stills inherit the source video's distribution terms.
    foreach ($row in Get-Content -LiteralPath (Join-Path $avatarRoot 'LICENSES.md') -Encoding UTF8) {
        if ($row -match '^\| `(packs/[a-zA-Z0-9_-]+/(?:stills/[a-zA-Z0-9_-]+|mouth_atlas)\.webp)` .*allow_redistribution: false') {
            $asset = Join-Path $avatarRoot $Matches[1]
            if (Test-Path -LiteralPath $asset -PathType Leaf) { Remove-Item -LiteralPath $asset }
        }
    }
    Get-ChildItem -LiteralPath (Join-Path $stage 'assets\avatars\packs') -Directory -ErrorAction SilentlyContinue | ForEach-Object {
        $clipsDir = Join-Path $_.FullName 'clips'
        if (Test-Path -LiteralPath $clipsDir) { Remove-Item -LiteralPath $clipsDir -Recurse -Force }
    }
    $voicesDir = Join-Path $stage 'assets\avatars\voices'
    if (Test-Path -LiteralPath $voicesDir) { Remove-Item -LiteralPath $voicesDir -Recurse -Force }
}
Copy-Tree 'assets\fonts\LICENSES'
Copy-Tree 'assets\THIRD_PARTY_NOTICES.md'
Copy-Tree 'content\characters'
Copy-Tree 'content\sample-course'
if ($ExcludeVideoClips) {
    $narrationDir = Join-Path $stage 'content\sample-course\probability-basics\narration'
    if (Test-Path -LiteralPath $narrationDir -PathType Container) {
        $stagedNarration = (Resolve-Path -LiteralPath $narrationDir).Path
        if (-not $stagedNarration.StartsWith("$stage\", [System.StringComparison]::OrdinalIgnoreCase)) {
            throw "Sample narration is outside the portable stage: $stagedNarration"
        }
        Remove-Item -LiteralPath $stagedNarration -Recurse -Force
    }
}
Copy-Tree 'content\tracks'
Copy-Tree 'content\analysis'
Copy-Tree 'content\speech'
Copy-Tree 'LICENSE'
Copy-Tree 'NOTICE'
Copy-Tree 'README.md'
Copy-Tree 'README.en.md'
Copy-Tree 'CHANGELOG.md'
Copy-Tree 'docs\images\hero-demo.webp'
Copy-Tree 'docs\film\light-zh.webp'
Copy-Tree 'docs\film\light-en.webp'
Copy-Tree 'docs\images\all-19-tutors-roster.jpg'
Copy-Tree 'docs\images\ppt-classroom-showcase.png'
Copy-Tree 'docs\images\game-world-showcase.png'
Copy-Tree 'docs\images\game-world-5-styles.png'
Copy-Tree 'docs\images\minigames-showcase.png'
Copy-Tree 'docs\images\welcome-showcase.png'
Copy-Tree 'docs\images\characters-showcase.png'
Copy-Tree 'docs\images\audition-27-showcase.png'
Copy-Tree 'docs\images\ai-connect-showcase.png'
Copy-Tree 'docs\images\today-showcase.png'
Copy-Tree 'docs\images\course-map-showcase.png'
Copy-Tree 'docs\images\classroom-showcase.png'
Copy-Tree 'docs\images\solve-showcase.png'
Copy-Tree 'docs\images\notes-showcase.png'
Copy-Tree 'docs\images\reader-showcase.png'
Copy-Tree 'docs\images\progress-showcase.png'
Copy-Tree 'docs\images\mobile-classroom-showcase.png'
Copy-Tree 'docs\images\mobile-connect-showcase.png'
New-Item -ItemType Directory -Path (Join-Path $stage 'data') -Force | Out-Null

$clipModeNote = if ($ExcludeVideoClips) {
    'This build excludes restricted video clips (Google Flow Omni 1.2 Flash 720p MP4s & MiniMax H3-Base 576p WebMs), non-redistributable derived stills and mouth atlases (`allow_redistribution: false` in `assets/avatars/LICENSES.md`), voice references, and sample lesson narration derived from those voices (`-ExcludeVideoClips`). Built-in tutors use their static portraits and distributable Apache-2.0 expression stills/puppets. Optional local clip packs can be extracted into `data/avatar_packs/<tutor-id>/`.'
} else {
    'Includes local-use Google Flow Omni 1.2 Flash 720p MP4s, Nano Banana 3 derived stills, MiniMax H3-Base 576p WebMs, derived mouth atlases, voice references, and sample lesson narration derived from those voices. See per-file terms and regional/no-redistribution notices in `assets/THIRD_PARTY_NOTICES.md` and `assets/avatars/LICENSES.md`.'
}
@"
# Portable asset eligibility

Per-file permissions for tutor artwork and derived stills are recorded in assets/avatars/LICENSES.md.
$clipModeNote

Retired 3D VRM models (`assets-archive/retired-vrm/`) and retired legacy
portraits (`assets-archive/retired-portraits/`) are excluded from this package.
"@ | Set-Content -LiteralPath (Join-Path $stage 'PORTABLE-ASSET-STATUS.md') -Encoding utf8

$portableStart = @'
[CmdletBinding()]
param(
    [ValidateRange(1, 65535)][int]$Port = 8000,
    [Alias('Lan')][switch]$Mobile,
    [string]$LanHost = '',
    [string]$TlsCert = '',
    [string]$TlsKey = '',
    [switch]$NoBrowser,
    [ValidateSet('Online', 'Offline')][string]$Mode,
    [switch]$NoLocalTts
)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if ($Mode) {
    $env:COMPANION_OFFLINE = if ($Mode -eq 'Offline') { '1' } else { '0' }
}
if ($env:COMPANION_OFFLINE -match '^(?i:1|true|yes|on)$') {
    $env:HF_HUB_OFFLINE = '1'
    $env:TRANSFORMERS_OFFLINE = '1'
    $env:OLLAMA_NO_CLOUD = '1'
}
$python = Join-Path $PSScriptRoot 'runtime\python.exe'
$data = if ($env:COMPANION_DATA_DIR) { $env:COMPANION_DATA_DIR } else { Join-Path $PSScriptRoot 'data' }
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
$scheme = if ($useTls) { 'https' } else { 'http' }
$url = "${scheme}://127.0.0.1:$Port"

New-Item -ItemType Directory -Path $data -Force | Out-Null
$portCheck = @"
import socket
import sys

with socket.socket() as listener:
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        listener.bind((sys.argv[1], int(sys.argv[2])))
        listener.listen(1)
    except OSError:
        raise SystemExit(1) from None
"@
& $python -c $portCheck $bindHost $Port
if ($LASTEXITCODE -ne 0) {
    if ($lanMode) { throw "Cannot bind LAN port $Port. Close the other app or choose a different port." }
    throw "Cannot bind loopback port $Port. Close the other app or choose a different port."
}

$env:APP_ENV = 'production'
$env:APP_BASE_URL = $url
$env:API_BASE_URL = $url
$env:COMPANION_DATA_DIR = $data
$env:COMPANION_PORT = "$Port"
if ($lanMode) { $env:COMPANION_LAN_ACCESS = '1' }
if ($LanHost.Trim()) { $env:COMPANION_LAN_HOST = $LanHost.Trim() }
if ($useTls) { $env:COMPANION_TLS_ENABLED = '1' }
$env:PYTHONPATH = Join-Path $PSScriptRoot 'services\api'

$healthPoll = @"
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
"@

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
        } else {
            'F:\Gemini\envs\local-tts-venv\Scripts\python.exe'
        }
        & $python -c $portCheck '127.0.0.1' 8001
        if ($LASTEXITCODE -ne 0) {
            Write-Host '[Companion Space] Port 8001 already has a listener. Checking the existing local voice in settings.'
        } elseif ((Test-Path -LiteralPath $ttsPython -PathType Leaf) -and
                  (Get-Command nvidia-smi.exe -ErrorAction SilentlyContinue)) {
            $launcher = Join-Path $PSScriptRoot 'START-LOCAL-TTS.ps1'
            $ttsArguments = @(
                '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ('"{0}"' -f $launcher),
                '-PythonExe', ('"{0}"' -f $ttsPython), '-CachedOnly'
            )
            try {
                $ttsProcess = Start-Process -FilePath 'powershell.exe' -ArgumentList $ttsArguments -WindowStyle Hidden -PassThru
                Write-Host '[Companion Space] Local neural voice starting. Check readiness in Tutor settings.'
            } catch {
                Write-Warning '[Companion Space] Local neural voice could not start. Check Tutor settings.'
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
'@
$portableStart | Set-Content -LiteralPath (Join-Path $stage 'start.ps1') -Encoding ascii
@(
    '@echo off'
    'setlocal'
    'cd /d "%~dp0"'
    'set "PS_ARGS="'
    ':parse_args'
    'if "%~1"=="" goto run_ps'
    'if /i "%~1"=="--online" (set "PS_ARGS=%PS_ARGS% -Mode Online" & goto next_arg)'
    'if /i "%~1"=="--offline" (set "PS_ARGS=%PS_ARGS% -Mode Offline" & goto next_arg)'
    'if /i "%~1"=="--no-local-tts" (set "PS_ARGS=%PS_ARGS% -NoLocalTts" & goto next_arg)'
    'if /i "%~1"=="--mobile" (set "PS_ARGS=%PS_ARGS% -Mobile" & goto next_arg)'
    'if /i "%~1"=="--lan" (set "PS_ARGS=%PS_ARGS% -Lan" & goto next_arg)'
    'if /i "%~1"=="--port" (set "PS_ARGS=%PS_ARGS% -Port" & goto next_arg)'
    'if /i "%~1"=="--no-browser" (set "PS_ARGS=%PS_ARGS% -NoBrowser" & goto next_arg)'
    'if /i "%~1"=="--lan-host" (set "PS_ARGS=%PS_ARGS% -LanHost" & goto next_arg)'
    'if /i "%~1"=="--tls-cert" (set "PS_ARGS=%PS_ARGS% -TlsCert" & goto next_arg)'
    'if /i "%~1"=="--tls-key" (set "PS_ARGS=%PS_ARGS% -TlsKey" & goto next_arg)'
    'set "PS_ARGS=%PS_ARGS% %1"'
    ':next_arg'
    'shift /1'
    'goto parse_args'
    ':run_ps'
    'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1"%PS_ARGS%'
    'set "result=%errorlevel%"'
    'if not "%result%"=="0" pause'
    'exit /b %result%'
) | Set-Content -LiteralPath (Join-Path $stage 'start.bat') -Encoding ascii

if (Test-Path -LiteralPath $artifactDirectory) { Remove-Item -LiteralPath $artifactDirectory -Recurse -Force }
if (Test-Path -LiteralPath $artifactZip) { Remove-Item -LiteralPath $artifactZip -Force }
Move-Item -LiteralPath $stage -Destination $artifactDirectory
Compress-Archive -LiteralPath $artifactDirectory -DestinationPath $artifactZip -CompressionLevel Optimal
$zipHash = (Get-FileHash -LiteralPath $artifactZip -Algorithm SHA256).Hash.ToLowerInvariant()
"$zipHash  $([System.IO.Path]::GetFileName($artifactZip))" | Set-Content -LiteralPath "$artifactZip.sha256" -Encoding ascii

if (-not $KeepStaging -and (Test-Path -LiteralPath $work)) {
    Remove-Item -LiteralPath $work -Recurse -Force
}
Write-Host "Portable package: $artifactZip"
Write-Host "SHA256: $zipHash"

