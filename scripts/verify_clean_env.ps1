# Clean-environment verification (OIV-004 §六)
#
# Proves the delivered project can be deployed from scratch in an isolated
# environment (separate venv, separate data directory, separate port) without
# touching the development database:
#
#   1. isolated venv + dependencies from requirements.txt
#   2. fresh data directory + new database
#   3. read-only model weights from the project
#   4. service start on an unused port
#   5. real ONNX model loaded on CPU
#   6. image import + measured CPU inference
#   7. video import + continuous inference
#   8. WebSocket frame stream
#   9. inspection task + persisted real detection events
#  10. restart persistence (task / events / run summary survive)
#  11. CSV / JSON export matches the database
#  12. stop + resource release
#
# Usage: powershell -ExecutionPolicy Bypass -File scripts\verify_clean_env.ps1
param(
    [string]$ProjectRoot = 'E:\AI-Robot\OpenInspectVision',
    [int]$Port = 8100,
    [switch]$SkipInstall
)

$ErrorActionPreference = 'Stop'
$envRoot = Join-Path $ProjectRoot 'artifacts\clean-env'
$venv = Join-Path $envRoot 'venv'
$data = Join-Path $envRoot 'data'
$report = Join-Path $ProjectRoot 'artifacts\phase4'
$results = Join-Path $envRoot 'results.json'
New-Item -ItemType Directory -Force -Path $envRoot, $report | Out-Null

function Step([string]$msg) { Write-Host "`n[clean-env] $msg" -ForegroundColor Cyan }
function Pass([string]$msg) { Write-Host "  PASS $msg" -ForegroundColor Green }

$failures = 0

# ------------------------------------------------------------------- 1. venv
Step '1. isolated environment from the deliverables'
if (-not $SkipInstall -and -not (Test-Path (Join-Path $venv 'Scripts\python.exe'))) {
    $devPy = Join-Path $ProjectRoot 'backend\.venv\Scripts\python.exe'
    if (-not (Test-Path $devPy)) { Write-Host '  dev venv missing; cannot bootstrap' -ForegroundColor Red; exit 1 }
    & $devPy -m venv $venv
    if ($LASTEXITCODE -ne 0) { Write-Host '  venv creation failed' -ForegroundColor Red; exit 1 }
    & (Join-Path $venv 'Scripts\python.exe') -m pip install --quiet --disable-pip-version-check `
        -r (Join-Path $ProjectRoot 'backend\requirements.txt')
    if ($LASTEXITCODE -ne 0) { Write-Host '  dependency install failed' -ForegroundColor Red; exit 1 }
}
$py = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path $py)) { Write-Host '  isolated python missing' -ForegroundColor Red; exit 1 }
Pass ("isolated python: " + ((& $py --version) -join ' '))

# ------------------------------------------------------------------- 2. data
Step '2. isolated data directory + database (development data untouched)'
if (Test-Path $data) { Remove-Item -Recurse -Force $data }
New-Item -ItemType Directory -Force -Path $data | Out-Null
$env:OIV_DATA_DIR = $data
$env:OIV_MODELS_DIR = Join-Path $ProjectRoot 'backend\models'
$env:PYTHONPATH = Join-Path $ProjectRoot 'backend'
Pass "data dir: $data"

# -------------------------------------------------------------------- 3-4.
Step "3-4. starting the service on :$Port"
$outLog = Join-Path $envRoot 'service.log'
$errLog = Join-Path $envRoot 'service.err.log'
$proc = Start-Process -FilePath $py -ArgumentList '-m', 'openinspect', '--port', "$Port" `
    -WorkingDirectory (Join-Path $ProjectRoot 'backend') `
    -RedirectStandardOutput $outLog -RedirectStandardError $errLog -PassThru -WindowStyle Hidden
$base = "http://127.0.0.1:$Port/api/v1"
$ready = $false
for ($i = 0; $i -lt 120; $i++) {
    Start-Sleep -Seconds 1
    try { Invoke-RestMethod "$base/system/health" -TimeoutSec 2 | Out-Null; $ready = $true; break } catch { }
}
if (-not $ready) {
    Write-Host '  service did not start' -ForegroundColor Red
    Get-Content $errLog -Tail 40
    Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
    exit 1
}
Pass "service ready after $($i)s (pid $($proc.Id))"

try {
    # ------------------------------------------------ 5-9, 11. functional pass
    & $py (Join-Path $ProjectRoot 'scripts\clean_env_check.py') --port $Port --results $results
    if ($LASTEXITCODE -ne 0) { $failures++ }

    # ------------------------------------------------------- 10. restart check
    Step '10. restarting the service to verify persistence'
    Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 3
    $proc = Start-Process -FilePath $py -ArgumentList '-m', 'openinspect', '--port', "$Port" `
        -WorkingDirectory (Join-Path $ProjectRoot 'backend') `
        -RedirectStandardOutput $outLog -RedirectStandardError $errLog -PassThru -WindowStyle Hidden
    $ready = $false
    for ($i = 0; $i -lt 120; $i++) {
        Start-Sleep -Seconds 1
        try { Invoke-RestMethod "$base/system/health" -TimeoutSec 2 | Out-Null; $ready = $true; break } catch { }
    }
    if (-not $ready) {
        Write-Host '  service did not restart' -ForegroundColor Red
        $failures++
    }
    else {
        Pass "service restarted after $($i)s (pid $($proc.Id))"
        & $py (Join-Path $ProjectRoot 'scripts\clean_env_check.py') --port $Port --phase post-restart --results $results
        if ($LASTEXITCODE -ne 0) { $failures++ }
    }
}
finally {
    Step '12. stopping the service and verifying resource release'
    try { Invoke-RestMethod "$base/vision/session/stop" -Method Post -TimeoutSec 30 | Out-Null } catch { }
    Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 3
    if (Get-Process -Id $proc.Id -ErrorAction SilentlyContinue) {
        Write-Host '  FAIL service process still running' -ForegroundColor Red; $failures++
    } else { Pass 'service process exited' }

    $bound = $true
    try {
        $listener = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, $Port)
        $listener.Start(); $listener.Stop(); $bound = $false
    } catch { }
    if ($bound) { Write-Host "  FAIL port $Port still bound" -ForegroundColor Red; $failures++ }
    else { Pass "port $Port released" }

    $db = Join-Path $data 'openinspect.db'
    if (Test-Path $db) { Pass ("isolated database: " + [math]::Round((Get-Item $db).Length / 1KB) + " KB") }

    $stray = Get-ChildItem $envRoot -Filter '*.log' -ErrorAction SilentlyContinue |
        Where-Object { (Get-Content $_.FullName -Tail 5 -ErrorAction SilentlyContinue) -match 'Traceback' }
    if ($stray) { Write-Host '  warning: tracebacks found in the isolated logs' -ForegroundColor Yellow }
}

# ------------------------------------------------------------------ report
$summary = [ordered]@{
    timestamp    = (Get-Date -Format o)
    port         = $Port
    isolatedData = $data
    results      = $(if (Test-Path $results) { Get-Content $results -Raw | ConvertFrom-Json } else { $null })
    failures     = $failures
    passed       = ($failures -eq 0)
}
$summary | ConvertTo-Json -Depth 5 | Out-File -FilePath (Join-Path $report 'clean-env-report.json') -Encoding utf8

if ($failures -eq 0) {
    Write-Host "`n[clean-env] PASSED" -ForegroundColor Green
    exit 0
}
Write-Host "`n[clean-env] FAILED ($failures)" -ForegroundColor Red
exit 1
