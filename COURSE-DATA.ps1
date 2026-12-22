[CmdletBinding()]
param(
    [string]$DataDir = $env:COMPANION_DATA_DIR,
    [ValidateNotNullOrEmpty()][string]$OpenDataDir,
    [ValidateRange(1, 65535)][int]$Port = 8000,
    [switch]$NoBrowser
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$runtime = Join-Path $PSScriptRoot 'runtime\python.exe'
$portable = Test-Path -LiteralPath $runtime -PathType Leaf

function Open-CourseDirectory([string]$Path) {
    $folder = (Get-Item -LiteralPath $Path -ErrorAction Stop).FullName
    if (-not (Test-Path -LiteralPath (Join-Path $folder 'companion.db') -PathType Leaf)) {
        throw "所选目录不含课程数据库 companion.db：$folder"
    }
    $previous = $env:COMPANION_DATA_DIR
    try {
        $env:COMPANION_DATA_DIR = $folder
        if ($portable) {
            $options = @('-m', 'app.launch', '--offline', '--no-local-tts', '--port', "$Port")
            if ($NoBrowser) { $options += '--no-browser' }
            & $runtime @options
        } else {
            & (Join-Path $PSScriptRoot 'start.ps1') -Mode Offline -NoLocalTts -Port $Port -NoBrowser:$NoBrowser
        }
    } finally {
        $env:COMPANION_DATA_DIR = $previous
    }
}

if ($PSBoundParameters.ContainsKey('OpenDataDir')) {
    Open-CourseDirectory $OpenDataDir
    return
}

$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { $python = $runtime }
if (-not (Test-Path -LiteralPath $python)) { throw 'Start the application once to prepare Python.' }
if (-not $DataDir) {
    # The download keeps study data next to the program folder, a source checkout inside it.
    $DataDir = if ($portable) { Join-Path (Split-Path -Parent $PSScriptRoot) 'data' } else { Join-Path $PSScriptRoot 'storage' }
}
Add-Type -AssemblyName System.Windows.Forms
$form = New-Object Windows.Forms.Form
$form.Text = '伴学空间 · 课程存档'
$form.StartPosition = 'CenterScreen'
$form.FormBorderStyle = 'FixedDialog'
$form.MaximizeBox = $false
$form.MinimizeBox = $false
$form.AutoSize = $true
$form.AutoSizeMode = 'GrowAndShrink'
$actions = New-Object Windows.Forms.FlowLayoutPanel
$actions.AutoSize = $true
$actions.WrapContents = $false
$actions.Padding = [Windows.Forms.Padding]::new(12)
foreach ($choice in @(
    @{ Text = '备份课程'; Result = 'Yes' },
    @{ Text = '从 ZIP 恢复'; Result = 'No' },
    @{ Text = '打开已恢复课程'; Result = 'OK' }
)) {
    $button = New-Object Windows.Forms.Button
    $button.Text = $choice.Text
    $button.AutoSize = $true
    $button.DialogResult = $choice.Result
    $actions.Controls.Add($button)
}
$form.Controls.Add($actions)
try { $mode = $form.ShowDialog() } finally { $form.Dispose() }
if ($mode -eq 'OK') {
    $pick = New-Object Windows.Forms.FolderBrowserDialog
    $pick.Description = '选择上次恢复生成的课程目录（内含 companion.db）'
    if ($pick.ShowDialog() -eq 'OK') { Open-CourseDirectory $pick.SelectedPath }
    return
}
if ($mode -eq 'Yes') {
    $source = New-Object Windows.Forms.FolderBrowserDialog
    $source.Description = '选择要备份的课程目录（内含 companion.db）'
    $source.SelectedPath = $DataDir
    if ($source.ShowDialog() -ne 'OK') { return }
    $dest = New-Object Windows.Forms.SaveFileDialog
    $dest.Filter = 'Course backup (*.zip)|*.zip'
    $dest.FileName = 'Companion-courses-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.zip'
    if ($dest.ShowDialog() -ne 'OK') { return }
    & $python -m scripts.course_backup backup $source.SelectedPath $dest.FileName
} elseif ($mode -eq 'No') {
    $source = New-Object Windows.Forms.OpenFileDialog
    $source.Filter = 'Course backup (*.zip)|*.zip'
    if ($source.ShowDialog() -ne 'OK') { return }
    $dest = New-Object Windows.Forms.FolderBrowserDialog
    $dest.Description = '选择存放恢复结果的位置。将在此新建独立课程目录。'
    if ($dest.ShowDialog() -ne 'OK') { return }
    $restored = Join-Path $dest.SelectedPath ('Companion-restored-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
    & $python -m scripts.course_backup restore $source.FileName $restored
    if ($LASTEXITCODE -ne 0) { throw '课程恢复失败，请查看上面的错误信息。' }
    Write-Output "课程已恢复到 $restored"
    $open = [Windows.Forms.MessageBox]::Show(
        "已恢复到 $restored`n`n现在以离线档打开这份课程吗？请先关闭正在运行的伴学空间。",
        '伴学空间', 'YesNo', 'Question')
    if ($open -eq 'Yes') { Open-CourseDirectory $restored }
    return
} else {
    return
}
if ($LASTEXITCODE -ne 0) { throw '课程备份失败，请查看上面的错误信息。' }
