<#
.SYNOPSIS
    Starts the local GPU real-time anime talking-head sidecar (Ditto-TalkingHead
    PyTorch CUDA FP16 CUDA-Graph) natively on Windows CUDA without Docker Desktop.
    Configure paths via parameters or COMPANION_CACHE_ROOT / DITTO_REPO_DIR / DITTO_CKPT_DIR.
#>
[CmdletBinding()]
param(
    [int]$Port = 8090,
    [string]$BindHost = "127.0.0.1",
    [string]$Adapter = "ditto_pytorch",
    [string]$CacheRoot = "",
    [string]$DittoRepoDir = "",
    [string]$DittoCkptDir = "",
    [string]$PythonExe = "",
    [int]$SamplingSteps = 10,
    [int]$OverlapV2 = 75,
    [int]$JpegQuality = 86
)

$ErrorActionPreference = "Stop"

if ($env:COMPANION_OFFLINE -match '^(?i:1|true|yes|on)$' -and $BindHost -notin @("127.0.0.1", "::1")) {
    throw "Offline avatar sidecar must bind to a loopback address."
}

$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$SidecarDir = Join-Path $RepoRoot "sidecars\local-gpu-avatar"
if (-not (Test-Path (Join-Path $SidecarDir "server.py"))) {
    throw "Cannot locate sidecars\local-gpu-avatar\server.py under $RepoRoot"
}

$hasGeminiDrive = Test-Path "F:\Gemini"
if (-not $CacheRoot) {
    $CacheRoot = if ($env:COMPANION_CACHE_ROOT) {
        $env:COMPANION_CACHE_ROOT
    } elseif ($hasGeminiDrive) {
        "F:\Gemini\caches"
    } else {
        Join-Path $RepoRoot ".caches"
    }
}
if (-not $DittoRepoDir) {
    $DittoRepoDir = if ($env:DITTO_REPO_DIR) {
        $env:DITTO_REPO_DIR
    } elseif ($hasGeminiDrive) {
        "F:\Gemini\tools\ditto-talkinghead"
    } else {
        Join-Path $SidecarDir "ditto-talkinghead"
    }
}
if (-not $DittoCkptDir) {
    $DittoCkptDir = if ($env:DITTO_CKPT_DIR) {
        $env:DITTO_CKPT_DIR
    } elseif ($hasGeminiDrive) {
        "F:\Gemini\models\ditto-talkinghead\checkpoints"
    } else {
        Join-Path $DittoRepoDir "checkpoints"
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
$env:TORCH_HOME = $TorchCache
$env:PIP_CACHE_DIR = $PipCache
$env:UV_CACHE_DIR = $UvCache
$env:TMP = $TmpCache
$env:TEMP = $TmpCache
$env:HF_HUB_DISABLE_SYMLINKS_WARNING = "1"
$env:HF_HUB_OFFLINE = "1"

$env:AVATAR_ADAPTER = if ($env:AVATAR_ADAPTER) { $env:AVATAR_ADAPTER } else { $Adapter }
$env:DITTO_REPO_DIR = if ($env:DITTO_REPO_DIR) { $env:DITTO_REPO_DIR } else { $DittoRepoDir }
$env:DITTO_CKPT_DIR = if ($env:DITTO_CKPT_DIR) { $env:DITTO_CKPT_DIR } else { $DittoCkptDir }
$env:DITTO_SAMPLING_STEPS = if ($env:DITTO_SAMPLING_STEPS) { $env:DITTO_SAMPLING_STEPS } else { "$SamplingSteps" }
$env:DITTO_OVERLAP_V2 = if ($env:DITTO_OVERLAP_V2) { $env:DITTO_OVERLAP_V2 } else { "$OverlapV2" }
$env:DITTO_JPEG_QUALITY = if ($env:DITTO_JPEG_QUALITY) { $env:DITTO_JPEG_QUALITY } else { "$JpegQuality" }

$VenvPython = if ($env:COMPANION_AVATAR_VENV) {
    Join-Path $env:COMPANION_AVATAR_VENV "Scripts\python.exe"
} elseif ($hasGeminiDrive) {
    "F:\Gemini\envs\local-avatar-venv\Scripts\python.exe"
} else {
    Join-Path $RepoRoot ".venv-avatar\Scripts\python.exe"
}
if (-not $PythonExe) {
    $Candidates = @(
        $env:COMPANION_AVATAR_PYTHON,
        $VenvPython,
        (Join-Path $RepoRoot ".venv-avatar\Scripts\python.exe"),
        (Join-Path $RepoRoot ".venv\Scripts\python.exe")
    ) | Where-Object { $_ -and (Test-Path $_) }
    $PythonExe = $Candidates | Select-Object -First 1
}

if (-not $PythonExe -or -not (Test-Path $PythonExe)) {
    throw "No suitable Python runtime found. Expected $VenvPython or set -PythonExe."
}

if ($env:AVATAR_ADAPTER -in @("ditto_pytorch", "ditto")) {
    if (-not (Test-Path (Join-Path $env:DITTO_REPO_DIR "stream_pipeline_online.py"))) {
        throw "Ditto repository not found at $($env:DITTO_REPO_DIR)"
    }
    $RequiredFiles = @(
        "ditto_cfg\v0.4_hubert_cfg_pytorch.pkl",
        "ditto_pytorch\models\appearance_extractor.pth",
        "ditto_pytorch\models\motion_extractor.pth",
        "ditto_pytorch\models\stitch_network.pth",
        "ditto_pytorch\models\warp_network.pth",
        "ditto_pytorch\models\lmdm_v0.4_hubert.pth",
        "ditto_pytorch\models\decoder.pth",
        "ditto_pytorch\aux_models\det_10g.onnx",
        "ditto_pytorch\aux_models\2d106det.onnx",
        "ditto_pytorch\aux_models\landmark203.onnx",
        "ditto_pytorch\aux_models\face_landmarker.task",
        "ditto_pytorch\aux_models\hubert_streaming_fix_kv.onnx"
    )
    foreach ($rel in $RequiredFiles) {
        $full = Join-Path $env:DITTO_CKPT_DIR $rel
        if (-not (Test-Path $full)) {
            throw "Missing Ditto checkpoint file: $full"
        }
    }
}

Write-Host "[local-avatar] Using Python:  $PythonExe"
Write-Host "[local-avatar] Adapter:       $($env:AVATAR_ADAPTER)"
Write-Host "[local-avatar] Ditto repo:    $($env:DITTO_REPO_DIR)"
Write-Host "[local-avatar] Checkpoints:   $($env:DITTO_CKPT_DIR)"
Write-Host "[local-avatar] Endpoint:      http://${BindHost}:${Port}"
Write-Host "[local-avatar] Preloading GPU models and capturing CUDA Graph ..."

& $PythonExe -m uvicorn server:app --app-dir $SidecarDir --host $BindHost --port $Port
