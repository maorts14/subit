param(
    [switch]$BackendOnly,
    [switch]$FrontendOnly,
    [switch]$SkipDocker
)

$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$LogRoot = Join-Path $ProjectRoot ".data\logs"

if (-not (Test-Path $VenvPython)) {
    throw "Python environment is missing. Run .\setup.ps1 first."
}
if (-not $SkipDocker -and -not $FrontendOnly) {
    & docker compose -f (Join-Path $ProjectRoot "docker-compose.yml") up -d postgres
    $Ready = $false
    for ($Attempt = 0; $Attempt -lt 30; $Attempt++) {
        & docker compose -f (Join-Path $ProjectRoot "docker-compose.yml") exec -T postgres pg_isready -U subit -d subit *> $null
        if ($LASTEXITCODE -eq 0) {
            $Ready = $true
            break
        }
        Start-Sleep -Seconds 1
    }
    if (-not $Ready) {
        throw "PostgreSQL did not become healthy."
    }
    Push-Location $ProjectRoot
    try {
        & $VenvPython -m alembic upgrade head
    }
    finally {
        Pop-Location
    }
}

if ($BackendOnly) {
    & $VenvPython -m uvicorn subit.main:app --app-dir (Join-Path $ProjectRoot "backend") --host 127.0.0.1 --port 8000 --reload
    exit $LASTEXITCODE
}

if ($FrontendOnly) {
    Push-Location (Join-Path $ProjectRoot "frontend")
    try {
        & npm run dev
    }
    finally {
        Pop-Location
    }
    exit $LASTEXITCODE
}

New-Item -ItemType Directory -Force -Path $LogRoot | Out-Null
$BackendLog = Join-Path $LogRoot "backend.log"
$BackendErrorLog = Join-Path $LogRoot "backend-error.log"
$FrontendLog = Join-Path $LogRoot "frontend.log"
$FrontendErrorLog = Join-Path $LogRoot "frontend-error.log"

$Backend = Start-Process -FilePath $VenvPython -ArgumentList @(
    "-m", "uvicorn", "subit.main:app",
    "--app-dir", (Join-Path $ProjectRoot "backend"),
    "--host", "127.0.0.1", "--port", "8000"
) -WorkingDirectory $ProjectRoot -WindowStyle Hidden -RedirectStandardOutput $BackendLog -RedirectStandardError $BackendErrorLog -PassThru

$Frontend = Start-Process -FilePath "npm.cmd" -ArgumentList @("run", "dev") -WorkingDirectory (Join-Path $ProjectRoot "frontend") -WindowStyle Hidden -RedirectStandardOutput $FrontendLog -RedirectStandardError $FrontendErrorLog -PassThru

Write-Host "Subit is starting at http://127.0.0.1:5173"
Write-Host "Press Ctrl+C to stop the local application. Logs: $LogRoot"

try {
    while (-not $Backend.HasExited -and -not $Frontend.HasExited) {
        Start-Sleep -Seconds 1
    }
}
finally {
    foreach ($Process in @($Backend, $Frontend)) {
        if ($Process -and -not $Process.HasExited) {
            Stop-Process -Id $Process.Id
        }
    }
}
