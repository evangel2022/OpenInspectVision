# OpenInspect Vision — one-command start (Windows PowerShell), Phase 4 edition
#
#   .\scripts\start.ps1                  # pre-flight, build if stale, serve on http://127.0.0.1:8000
#   .\scripts\start.ps1 -Dev             # backend :8000 + Vite dev server :5173 (hot reload)
#   .\scripts\start.ps1 -SkipBuild       # serve the existing frontend/dist
#   .\scripts\start.ps1 -Port 8123       # different port (checked first, nothing is killed)
#   .\scripts\start.ps1 -Check           # pre-flight only, exit non-zero on problems
#
# Behaviour guaranteed by this script:
#   * never kills or restarts other processes — a busy port is reported instead;
#   * never creates a Windows service, scheduled task, registry entry or autostart item;
#   * prints the local URL on success and writes a diagnostic log on failure;
#   * data (backend/data), models (backend/models) and code (backend/openinspect) are separate.
[CmdletBinding()]
param(
    [switch]$Dev,
    [switch]$SkipBuild,
    [switch]$Check,
    [switch]$Open,
    [int]$Port = 8000,
    [string]$HostAddress = '127.0.0.1'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root 'backend\.venv\Scripts\python.exe'
$fe = Join-Path $root 'frontend'
$logDir = Join-Path $root 'artifacts\startup'
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$diagLog = Join-Path $logDir "start-$stamp.log"

function Write-Step([string]$message) { Write-Host "[oiv] $message" -ForegroundColor Cyan }
function Write-Warn([string]$message) { Write-Host "[oiv] $message" -ForegroundColor Yellow }
function Write-Fail([string]$message) { Write-Host "[oiv] $message" -ForegroundColor Red }

function Write-Diagnostics([string]$reason) {
    New-Item -ItemType Directory -Force -Path $logDir | Out-Null
    $lines = @(
        "OpenInspect Vision startup diagnostics",
        "time:       $(Get-Date -Format o)",
        "reason:     $reason",
        "root:       $root",
        "python:     $py",
        "port:       $Port",
        "host:       $HostAddress",
        "cwd:        $(Get-Location)",
        "",
        "--- python ---",
        $(if (Test-Path $py) { & $py --version 2>&1 } else { 'MISSING' }),
        "",
        "--- pre-flight ---",
        $(if (Test-Path $py) { & $py -m openinspect.preflight --json 2>&1 } else { 'skipped (no python)' })
    )
    $lines | Out-File -FilePath $diagLog -Encoding utf8
    Write-Warn "diagnostics written to $diagLog"
}

if (-not (Test-Path $py)) {
    Write-Fail "Backend virtual environment not found: $py"
    Write-Fail "Create it first:  python -m venv backend\.venv;  backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt"
    Write-Diagnostics 'missing venv'
    exit 1
}

# ---------------------------------------------------------------- pre-flight
Write-Step 'checking environment...'
$preflightArgs = @('-m', 'openinspect.preflight', '--host', $HostAddress, '--port', "$Port")
if ($Check) { $preflightArgs += '--json' }
& $py @preflightArgs 2>&1 | ForEach-Object { Write-Host $_ }
if ($LASTEXITCODE -ne 0) {
    Write-Fail "pre-flight failed (exit $LASTEXITCODE)."
    Write-Diagnostics "pre-flight exit $LASTEXITCODE"
    exit $LASTEXITCODE
}
if ($Check) { exit 0 }

# ---------------------------------------------------------------- first run
$dataDir = Join-Path $root 'backend\data'
$modelsDir = Join-Path $root 'backend\models'
if (-not (Test-Path (Join-Path $dataDir 'openinspect.db'))) {
    Write-Step "first start: the database will be created at $dataDir\openinspect.db"
}
$weights = @(Get-ChildItem $modelsDir -Filter '*.onnx' -ErrorAction SilentlyContinue)
if ($weights.Count -eq 0) {
    Write-Warn "no model weights found in $modelsDir."
    Write-Warn 'The UI starts, and Live Vision will with a "no model" banner.'
    Write-Warn 'Install the reviewed SSD MobileNet weights:  backend\.venv\Scripts\python.exe scripts\fetch_models.py'
}

# ---------------------------------------------------------------- dev mode
if ($Dev) {
    Write-Step "starting edge service on http://${HostAddress}:$Port"
    Start-Process -FilePath $py -ArgumentList '-m', 'openinspect', '--port', $Port -WorkingDirectory (Join-Path $root 'backend') -WindowStyle Hidden
    Start-Sleep -Seconds 2
    Write-Step 'starting Vite dev server on http://127.0.0.1:5173'
    Push-Location $fe
    try {
        & pnpm exec vite --port 5173
    }
    finally {
        Pop-Location
    }
    exit 0
}

# ---------------------------------------------------------------- build UI
if (-not $SkipBuild -and (Test-Path (Join-Path $fe 'package.json'))) {
    $dist = Join-Path $fe 'dist\index.html'
    $src = Get-ChildItem (Join-Path $fe 'src') -Recurse -File | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not (Test-Path $dist) -or ($src -and $src.LastWriteTime -gt (Get-Item $dist).LastWriteTime)) {
        Write-Step 'building web UI...'
        Push-Location $fe
        try {
            & pnpm build
            if ($LASTEXITCODE -ne 0) {
                Write-Fail "web UI build failed (exit $LASTEXITCODE)."
                Write-Diagnostics 'pnpm build failed'
                exit $LASTEXITCODE
            }
        }
        finally {
            Pop-Location
        }
    }
}

$url = "http://${HostAddress}:$Port"
Write-Step "starting OpenInspect Vision..."
Write-Host ''
Write-Host "  Local workstation:  $url" -ForegroundColor Green
Write-Host "  API documentation:  $url/api/docs" -ForegroundColor Green
Write-Host "  Data directory:     $dataDir" -ForegroundColor DarkGray
Write-Host "  Model directory:    $modelsDir" -ForegroundColor DarkGray
Write-Host "  Logs:               $(Join-Path $dataDir 'logs')" -ForegroundColor DarkGray
Write-Host '  Press Ctrl+C to stop the service.' -ForegroundColor DarkGray
Write-Host ''

if ($Open) {
    Start-Sleep -Seconds 3
    Start-Process $url
}

Push-Location (Join-Path $root 'backend')
try {
    & $py -m openinspect --port $Port
    $code = $LASTEXITCODE
}
finally {
    Pop-Location
}

if ($code -ne 0) {
    Write-Fail "the service exited with code $code."
    Write-Diagnostics "service exit $code"
}
exit $code
