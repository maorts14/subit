param(
    [switch]$SkipModels,
    [switch]$SkipGpuTest
)

$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
$RuntimeRoot = Join-Path $ProjectRoot ".runtime"
$FfmpegRoot = Join-Path $RuntimeRoot "ffmpeg"
$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"

function Assert-Command($Name, $InstallHint) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "$Name is required. $InstallHint"
    }
}

Assert-Command "python" "Install Python 3.12."
Assert-Command "node" "Install Node.js."
Assert-Command "npm" "Install npm with Node.js."
Assert-Command "docker" "Install Docker Desktop."

if (-not (Test-Path (Join-Path $ProjectRoot ".env"))) {
    Copy-Item -LiteralPath (Join-Path $ProjectRoot ".env.example") -Destination (Join-Path $ProjectRoot ".env")
}

New-Item -ItemType Directory -Force -Path $RuntimeRoot, (Join-Path $ProjectRoot ".data"), (Join-Path $ProjectRoot ".models") | Out-Null

if (-not (Test-Path $VenvPython)) {
    & python -m venv (Join-Path $ProjectRoot ".venv")
}

& $VenvPython -m pip install --upgrade pip
if (Get-Command "nvidia-smi" -ErrorAction SilentlyContinue) {
    Write-Host "Installing the CUDA-enabled PyTorch runtime..."
    & $VenvPython -m pip install `
        --index-url "https://download.pytorch.org/whl/cu128" `
        "torch==2.8.0+cu128" `
        "torchvision==0.23.0+cu128" `
        "torchaudio==2.8.0+cu128"
}
& $VenvPython -m pip install -e "${ProjectRoot}[dev]"

Push-Location (Join-Path $ProjectRoot "frontend")
try {
    & npm install
}
finally {
    Pop-Location
}

if (-not (Test-Path (Join-Path $FfmpegRoot "bin\ffmpeg.exe"))) {
    $ArchivePath = Join-Path $RuntimeRoot "ffmpeg-release-essentials.zip"
    $ExtractRoot = Join-Path $RuntimeRoot "ffmpeg-extract"
    $RuntimeResolved = [System.IO.Path]::GetFullPath($RuntimeRoot)
    $ExtractResolved = [System.IO.Path]::GetFullPath($ExtractRoot)
    if (-not $ExtractResolved.StartsWith($RuntimeResolved, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "FFmpeg extraction path escaped the runtime directory."
    }
    Write-Host "Downloading the project-local FFmpeg build..."
    Invoke-WebRequest -Uri "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" -OutFile $ArchivePath
    if (Test-Path $ExtractRoot) {
        Remove-Item -LiteralPath $ExtractRoot -Recurse -Force
    }
    Expand-Archive -LiteralPath $ArchivePath -DestinationPath $ExtractRoot
    $Extracted = Get-ChildItem -LiteralPath $ExtractRoot -Directory | Select-Object -First 1
    if (-not $Extracted) {
        throw "The FFmpeg archive did not contain an extracted directory."
    }
    if (Test-Path $FfmpegRoot) {
        Remove-Item -LiteralPath $FfmpegRoot -Recurse -Force
    }
    Move-Item -LiteralPath $Extracted.FullName -Destination $FfmpegRoot
    Remove-Item -LiteralPath $ArchivePath -Force
    Remove-Item -LiteralPath $ExtractRoot -Recurse -Force
}

if (-not $SkipModels) {
    & $VenvPython (Join-Path $ProjectRoot "scripts\download_models.py")
}

if (-not $SkipGpuTest) {
    try {
        & $VenvPython (Join-Path $ProjectRoot "scripts\gpu_self_test.py")
    }
    catch {
        Write-Warning "GPU inference is not ready. Subit will use its visible fallback path. Details: $($_.Exception.Message)"
    }
}

Write-Host "Subit setup is complete. Run .\start.ps1"
