<#
.SYNOPSIS
    Starts the local GPU neural TTS sidecar (Qwen3-TTS) natively on Windows CUDA
    without requiring Docker Desktop. All model caches are stored on F:\.
#>
[CmdletBinding()]
param(
    [int]$Port = 8001,
    [string]$BindHost = "127.0.0.1",
    [string]$CacheRoot = "F:\Gemini\caches",
    [string]$PythonExe = "",
    [switch]$InstallDeps
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$ServiceDir = Join-Path $RepoRoot "services\tts"

if (-not (Test-Path (Join-Path $ServiceDir "app.py"))) {
    throw "Cannot locate services\tts\app.py under $RepoRoot"
}

$HfCache = Join-Path $CacheRoot "huggingface"
$TorchCache = Join-Path $CacheRoot "torch"
$PipCache = Join-Path $CacheRoot "pip"
New-Item -ItemType Directory -Force -Path $HfCache, $TorchCache, $PipCache | Out-Null

$env:HF_HOME = $HfCache
$env:HUGGINGFACE_HUB_CACHE = $HfCache
$env:TTS_MODEL_CACHE = $HfCache
$env:TORCH_HOME = $TorchCache
$env:PIP_CACHE_DIR = $PipCache
$env:TTS_DEVICE = if ($env:TTS_DEVICE) { $env:TTS_DEVICE } else { "auto" }

$VenvRoot = "F:\Gemini\envs\local-tts-venv"
$VenvPython = Join-Path $VenvRoot "Scripts\python.exe"

if (-not $PythonExe) {
    $Candidates = @(
        $env:COMPANION_TTS_PYTHON,
        $VenvPython,
        (Join-Path $RepoRoot ".venv\Scripts\python.exe")
    ) | Where-Object { $_ -and (Test-Path $_) }
    $PythonExe = $Candidates | Select-Object -First 1
}

if (-not $PythonExe -or -not (Test-Path $PythonExe)) {
    throw "No suitable Python runtime found. Set -PythonExe or COMPANION_TTS_PYTHON."
}

Write-Host "[local-tts] Using Python: $PythonExe"
Write-Host "[local-tts] Model cache:  $HfCache"
Write-Host "[local-tts] Endpoint:     http://${BindHost}:${Port}"

$ProbeScript = @"
import importlib.util
missing = [m for m in ('fastapi', 'uvicorn', 'torch', 'librosa', 'qwen_tts', 'huggingface_hub') if importlib.util.find_spec(m) is None]
print(','.join(missing))
"@
$Missing = ($ProbeScript | & $PythonExe -).Trim()

if ($Missing) {
    if ($InstallDeps) {
        if ($PythonExe -like "*ComfyUI*") {
            throw "Refusing to modify a ComfyUI embedded Python environment. Use -PythonExe pointing to a dedicated venv (e.g. $VenvPython)."
        }
        $env:UV_PYTHON_INSTALL_DIR = Join-Path $CacheRoot "uv-python"
        New-Item -ItemType Directory -Force -Path $env:UV_PYTHON_INSTALL_DIR | Out-Null
        if (-not (Test-Path $VenvPython)) {
            $UvCmd = Get-Command uv -ErrorAction SilentlyContinue
            if ($UvCmd) {
                Write-Host "[local-tts] Creating isolated Python 3.12 venv on F:\ at $VenvRoot via uv ..."
                & uv venv --python 3.12 --python-preference only-managed $VenvRoot
            } else {
                Write-Host "[local-tts] Creating isolated venv on F:\ at $VenvRoot ..."
                & $PythonExe -m venv $VenvRoot
            }
            if ($LASTEXITCODE -ne 0) { throw "venv creation failed" }
        }
        $PythonExe = $VenvPython
        Write-Host "[local-tts] Installing PyTorch CUDA (cu128) + Qwen3-TTS packages ($Missing) into $VenvRoot ..."
        $UvCmd = Get-Command uv -ErrorAction SilentlyContinue
        if ($UvCmd) {
            & uv pip install --python $PythonExe torch torchaudio --index-url https://download.pytorch.org/whl/cu128
            if ($LASTEXITCODE -ne 0) {
                throw "PyTorch CUDA install failed with exit code $LASTEXITCODE"
            }
            & uv pip install --python $PythonExe qwen-tts fastapi "uvicorn[standard]" soundfile librosa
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
