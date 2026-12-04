[CmdletBinding()]
param(
    [string]$PackagePath,
    [string]$SmokeRoot = 'E:\Codex\cs-smoke',
    [ValidateRange(15, 300)][int]$TimeoutSeconds = 120,
    [switch]$KeepExtracted,
    [ValidateNotNullOrEmpty()][string]$ExistingTempDirectory
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path

if (-not $PackagePath) {
    $candidate = Get-ChildItem -LiteralPath (Join-Path $repoRoot 'outputs') -Filter 'Companion-Space-*-windows-x64.zip' |
        Sort-Object LastWriteTimeUtc -Descending | Select-Object -First 1
    if (-not $candidate) { throw 'No portable package was found under outputs. Run scripts/build-portable.ps1 first.' }
    $PackagePath = $candidate.FullName
}
$package = (Resolve-Path -LiteralPath $PackagePath).Path
$smokeRootFull = [System.IO.Path]::GetFullPath($SmokeRoot).TrimEnd('\')
$allowedRoot = [System.IO.Path]::GetFullPath('E:\Codex').TrimEnd('\')
if (-not $smokeRootFull.StartsWith("$allowedRoot\", [System.StringComparison]::OrdinalIgnoreCase)) {
    throw "SmokeRoot must be a child of $allowedRoot."
}
$runRoot = Join-Path $smokeRootFull ([Guid]::NewGuid().ToString('N'))

for ($directory = [System.IO.DirectoryInfo]::new($runRoot); $directory; $directory = $directory.Parent) {
    if ($directory.Exists -and ($directory.Attributes -band [System.IO.FileAttributes]::ReparsePoint)) {
        throw "Smoke directory must not traverse a junction or link: $($directory.FullName)"
    }
    if ($directory.FullName -eq $allowedRoot) { break }
}

function Resolve-IsolatedPath {
    param([string]$Path, [string]$Parent)

    $resolved = (Resolve-Path -LiteralPath $Path).ProviderPath
    if (-not $resolved.StartsWith("$Parent\", [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Expected an isolated path under $Parent, got $resolved."
    }
    for ($entry = Get-Item -LiteralPath $resolved -Force; $entry.FullName -ne $Parent;
         $entry = Get-Item -LiteralPath (Split-Path -Parent $entry.FullName) -Force) {
        if ($entry.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
            throw "An isolated path must not traverse a junction or link: $($entry.FullName)"
        }
    }
    return $resolved
}

function Resolve-ExistingTempDirectory {
    param([string]$Path, [string]$AllowedRoot)

    $fullPath = [System.IO.Path]::GetFullPath($Path).TrimEnd('\')
    if (-not $fullPath.StartsWith("$AllowedRoot\", [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "ExistingTempDirectory must be a child of $AllowedRoot."
    }
    if (-not (Test-Path -LiteralPath $fullPath -PathType Container)) {
        throw "ExistingTempDirectory must be an existing directory: $fullPath"
    }
    for ($entry = [System.IO.DirectoryInfo]::new($fullPath); $entry; $entry = $entry.Parent) {
        if ($entry.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
            throw "ExistingTempDirectory must not traverse a junction or link: $($entry.FullName)"
        }
        if ($entry.FullName -eq $AllowedRoot) { break }
    }
    return $fullPath
}

$sharedTempPath = if ($PSBoundParameters.ContainsKey('ExistingTempDirectory')) {
    Resolve-ExistingTempDirectory -Path $ExistingTempDirectory -AllowedRoot $allowedRoot
}

function Stop-ProcessTree {
    param([int]$ProcessId)
    if (Get-Process -Id $ProcessId -ErrorAction SilentlyContinue) {
        & taskkill.exe /PID $ProcessId /T /F | Out-Null
    }
}

New-Item -ItemType Directory -Path $runRoot -Force | Out-Null
$runRoot = Resolve-IsolatedPath -Path $runRoot -Parent $smokeRootFull
$process = $null
$originalEnv = @{}
foreach ($name in @('COMPANION_DATA_DIR', 'COMPANION_LAN_ACCESS', 'COMPANION_BUILTIN_NEURAL_TTS', 'TEMP', 'TMP')) {
    $originalEnv[$name] = [System.Environment]::GetEnvironmentVariable($name, 'Process')
}
try {
    $checksumPath = "$package.sha256"
    if (Test-Path -LiteralPath $checksumPath -PathType Leaf) {
        $expected = ((Get-Content -LiteralPath $checksumPath -Raw).Trim() -split '\s+')[0].ToLowerInvariant()
        $actual = (Get-FileHash -LiteralPath $package -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($expected -ne $actual) { throw "Package checksum mismatch: expected $expected, got $actual." }
    }
    Expand-Archive -LiteralPath $package -DestinationPath $runRoot -Force
    $start = Get-ChildItem -LiteralPath $runRoot -Filter 'start.ps1' -Recurse | Select-Object -First 1
    if (-not $start) { throw 'Portable package does not contain start.ps1.' }
    $startPath = Resolve-IsolatedPath -Path $start.FullName -Parent $runRoot
    $packageRoot = Split-Path -Parent $startPath
    $runtime = Join-Path $packageRoot 'runtime\python.exe'
    if (-not (Test-Path -LiteralPath $runtime -PathType Leaf)) { throw 'Portable Python runtime is missing.' }
    Resolve-IsolatedPath -Path $runtime -Parent $runRoot | Out-Null

    $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 0)
    $listener.Start()
    $port = ([System.Net.IPEndPoint]$listener.LocalEndpoint).Port
    $listener.Stop()
    $dataPath = Join-Path $runRoot 'isolated-data'
    if (Test-Path -LiteralPath $dataPath) { throw 'Smoke data directory must be new.' }
    New-Item -ItemType Directory -Path $dataPath | Out-Null
    $tempPath = $sharedTempPath
    if (-not $tempPath) {
        $tempPath = Join-Path $runRoot 'isolated-temp'
        if (Test-Path -LiteralPath $tempPath) { throw 'Smoke temporary directory must be new.' }
        New-Item -ItemType Directory -Path $tempPath | Out-Null
        $tempPath = Resolve-IsolatedPath -Path $tempPath -Parent $runRoot
    }

    $env:COMPANION_DATA_DIR = Resolve-IsolatedPath -Path $dataPath -Parent $runRoot
    $env:COMPANION_LAN_ACCESS = '0'
    $env:COMPANION_BUILTIN_NEURAL_TTS = '0'
    $env:TEMP = $tempPath
    $env:TMP = $env:TEMP
    $stdout = Join-Path $runRoot 'server.stdout.log'
    $stderr = Join-Path $runRoot 'server.stderr.log'
    $process = Start-Process powershell.exe -ArgumentList @(
        '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ('"{0}"' -f $startPath),
        '-NoBrowser', '-Port', $port
    ) -WorkingDirectory $packageRoot -PassThru -WindowStyle Hidden -RedirectStandardOutput $stdout -RedirectStandardError $stderr

    $deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
    $health = $null
    while ([DateTime]::UtcNow -lt $deadline) {
        if ($process.HasExited) {
            $errorText = if (Test-Path $stderr) { Get-Content $stderr -Raw } else { '' }
            throw "Portable server exited with code $($process.ExitCode). $errorText"
        }
        try {
            $health = Invoke-RestMethod -Uri "http://127.0.0.1:$port/healthz" -TimeoutSec 2
            if ($health.ok) { break }
        } catch { Start-Sleep -Milliseconds 250 }
    }
    if (-not $health -or -not $health.ok) { throw "Portable /healthz did not become ready within $TimeoutSeconds seconds." }

    $page = Invoke-WebRequest -Uri "http://127.0.0.1:$port/welcome" -UseBasicParsing -TimeoutSec 10
    if ($page.StatusCode -ne 200 -or $page.Content -notmatch '<div id="root"></div>') {
        throw 'Portable UI smoke failed: /welcome did not return the built SPA shell.'
    }
    $db = Join-Path $dataPath 'companion.db'
    if (-not (Test-Path -LiteralPath $db -PathType Leaf)) { throw 'Portable runtime did not create its database in isolated storage.' }
    Write-Host "Portable smoke passed: healthz + UI on loopback port $port"
} finally {
    foreach ($name in $originalEnv.Keys) {
        [System.Environment]::SetEnvironmentVariable($name, $originalEnv[$name], 'Process')
    }
    if ($process -and -not $process.HasExited) { Stop-ProcessTree -ProcessId $process.Id }
    if (-not $KeepExtracted -and (Test-Path -LiteralPath $runRoot)) {
        $checkedRoot = Resolve-IsolatedPath -Path $runRoot -Parent $smokeRootFull
        Remove-Item -LiteralPath $checkedRoot -Recurse -Force
    }
}

