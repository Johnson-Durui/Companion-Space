<#
.SYNOPSIS
    Starts the local GPU neural TTS sidecar (Qwen3-TTS Base zero-shot voice cloning)
    natively on Windows CUDA without Docker Desktop.
    Configure cache/venv locations via -CacheRoot, COMPANION_CACHE_ROOT, or COMPANION_TTS_VENV.
#>
[CmdletBinding()]
param(
    [int]$Port = 8001,
    [string]$BindHost = "127.0.0.1",
    [string]$CacheRoot = "",
    [string]$SourceModelId = "Qwen/Qwen3-TTS-12Hz-0.6B-Base",
    [string]$PythonExe = "",
    [switch]$CachedOnly,
    [switch]$InstallDeps
)

$ErrorActionPreference = "Stop"
if ($CachedOnly -or $env:COMPANION_OFFLINE -match '^(?i:1|true|yes|on)$') {
    if ($InstallDeps) { throw "Install dependencies before using cached-only startup." }
    $env:TTS_LOCAL_FILES_ONLY = "1"
    $env:HF_HUB_OFFLINE = "1"
    $env:TRANSFORMERS_OFFLINE = "1"
}
if ($env:COMPANION_OFFLINE -match '^(?i:1|true|yes|on)$' -and $BindHost -notin @("127.0.0.1", "::1")) {
    throw "Offline voice must bind to a loopback address."
}
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$ServiceDir = Join-Path $RepoRoot "services\tts"

if (-not (Test-Path (Join-Path $ServiceDir "app.py"))) {
    throw "Cannot locate services\tts\app.py under $RepoRoot"
}

if (-not $CacheRoot) {
    if ($env:COMPANION_CACHE_ROOT) {
        $CacheRoot = $env:COMPANION_CACHE_ROOT
    } elseif (Test-Path "F:\Gemini") {
        $CacheRoot = "F:\Gemini\caches"
    } else {
        $CacheRoot = Join-Path $RepoRoot ".caches"
    }
}

$HfCache = Join-Path $CacheRoot "huggingface"
$TorchCache = Join-Path $CacheRoot "torch"
$PipCache = Join-Path $CacheRoot "pip"
$UvCache = Join-Path $CacheRoot "uv"
$TmpCache = Join-Path $CacheRoot "tmp"
New-Item -ItemType Directory -Force -Path $HfCache, $TorchCache, $PipCache, $UvCache, $TmpCache | Out-Null

$env:HF_HOME = $HfCache
$env:HUGGINGFACE_HUB_CACHE = $HfCache
$env:TTS_MODEL_CACHE = $HfCache
$env:TORCH_HOME = $TorchCache
$env:PIP_CACHE_DIR = $PipCache
$env:UV_CACHE_DIR = $UvCache
$env:TMP = $TmpCache
$env:TEMP = $TmpCache
$env:HF_HUB_DISABLE_SYMLINKS_WARNING = "1"
$env:TTS_DEVICE = if ($env:TTS_DEVICE) { $env:TTS_DEVICE } else { "auto" }
$env:TTS_SOURCE_MODEL_ID = if ($env:TTS_SOURCE_MODEL_ID) { $env:TTS_SOURCE_MODEL_ID } else { $SourceModelId }
$env:TTS_WARMUP_VOICES = if ($env:TTS_WARMUP_VOICES) { $env:TTS_WARMUP_VOICES } else { "all" }

$VenvRoot = if ($env:COMPANION_TTS_VENV) {
    $env:COMPANION_TTS_VENV
} elseif (Test-Path "F:\Gemini") {
    "F:\Gemini\envs\local-tts-venv"
} else {
    Join-Path $RepoRoot ".venv-tts"
}
$VenvPython = Join-Path $VenvRoot "Scripts\python.exe"

if (-not $PythonExe) {
    $Candidates = @(
        $env:COMPANION_TTS_PYTHON,
        $VenvPython,
        (Join-Path $RepoRoot ".venv-tts\Scripts\python.exe"),
        (Join-Path $RepoRoot ".venv\Scripts\python.exe")
    ) | Where-Object { $_ -and (Test-Path $_) }
    $PythonExe = $Candidates | Select-Object -First 1
}

if (-not $PythonExe -or -not (Test-Path $PythonExe)) {
    throw "No suitable Python runtime found. Set -PythonExe or COMPANION_TTS_PYTHON."
}

$UvExe = $null
$UvCmd = Get-Command uv -ErrorAction SilentlyContinue
if ($UvCmd) {
    $UvExe = $UvCmd.Source
} elseif ($env:COMPANION_UV_EXE -and (Test-Path $env:COMPANION_UV_EXE)) {
    $UvExe = $env:COMPANION_UV_EXE
}

Write-Host "[local-tts] Using Python: $PythonExe"
Write-Host "[local-tts] Source model: $($env:TTS_SOURCE_MODEL_ID)"
Write-Host "[local-tts] Model cache:  $HfCache"
Write-Host "[local-tts] Endpoint:     http://${BindHost}:${Port}"

$ProbeScript = @"
import importlib.util
missing = [m for m in ('fastapi', 'uvicorn', 'torch', 'librosa', 'soundfile', 'qwen_tts', 'huggingface_hub') if importlib.util.find_spec(m) is None]
print(','.join(missing))
"@
$Missing = ($ProbeScript | & $PythonExe -).Trim()

if ($Missing) {
    if ($InstallDeps) {
        if ($PythonExe -like "*ComfyUI*" -or $PythonExe -like "*MiniMax-H3*") {
            throw "Refusing to modify an external ComfyUI/MiniMax Python environment. Use -PythonExe pointing to $VenvPython."
        }
        $env:UV_PYTHON_INSTALL_DIR = Join-Path $CacheRoot "uv-python"
        New-Item -ItemType Directory -Force -Path $env:UV_PYTHON_INSTALL_DIR | Out-Null
        if (-not (Test-Path $VenvPython)) {
            if ($UvExe) {
                Write-Host "[local-tts] Creating isolated Python 3.12 venv at $VenvRoot via uv ..."
                & $UvExe venv --python 3.12 --python-preference only-managed $VenvRoot
            } else {
                Write-Host "[local-tts] Creating isolated venv at $VenvRoot ..."
                & $PythonExe -m venv $VenvRoot
            }
            if ($LASTEXITCODE -ne 0) { throw "venv creation failed" }
        }
        $PythonExe = $VenvPython
        Write-Host "[local-tts] Installing PyTorch CUDA (cu128) + Qwen3-TTS packages ($Missing) into $VenvRoot ..."
        if ($UvExe) {
            & $UvExe pip install --python $PythonExe torch torchaudio --index-url https://download.pytorch.org/whl/cu128
            if ($LASTEXITCODE -ne 0) {
                throw "PyTorch CUDA install failed with exit code $LASTEXITCODE"
            }
            & $UvExe pip install --python $PythonExe qwen-tts fastapi "uvicorn[standard]" soundfile librosa
        } else {
            & $PythonExe -m pip install --cache-dir $PipCache torch torchaudio --index-url https://download.pytorch.org/whl/cu128
            if ($LASTEXITCODE -ne 0) {
                throw "PyTorch CUDA install failed with exit code $LASTEXITCODE"
            }
            & $PythonExe -m pip install --cache-dir $PipCache -r (Join-Path $ServiceDir "requirements.txt")
        }
        if ($LASTEXITCODE -ne 0) {
            throw "package install failed with exit code $LASTEXITCODE"
        }
    } else {
        Write-Warning "[local-tts] Missing packages in ${PythonExe}: $Missing"
        Write-Host "[local-tts] Re-run with -InstallDeps to install into an isolated venv at $VenvRoot (zero C:\ writes):"
        Write-Host "    .\START-LOCAL-TTS.ps1 -InstallDeps"
        exit 1
    }
}

& $PythonExe -m uvicorn app:app --app-dir $ServiceDir --host $BindHost --port $Port
