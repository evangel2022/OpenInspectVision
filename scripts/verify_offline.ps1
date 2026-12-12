# Offline verification: prove the console works without the edge service and
# that the persisted business pages report the outage instead of inventing data.
#
#   1. stops the edge service (port 8000)
#   2. serves frontend/dist on :8090 with a history-API fallback (scripts/static_spa.py)
#   3. runs e2e/offline.spec.ts with OIV_BASE_URL pointing at that static shell
#
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\verify_offline.ps1
param(
    [int]$StaticPort = 8090
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot

if (-not (Test-Path (Join-Path $root 'frontend/dist/index.html'))) {
    throw 'frontend/dist is missing - run pnpm build first'
}

Write-Host '[offline] stopping the edge service (port 8000)...'
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -match 'openinspect' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Seconds 2

$python = Join-Path $root 'backend\.venv\Scripts\python.exe'
$static = Start-Process -FilePath $python `
    -ArgumentList (Join-Path $root 'scripts\static_spa.py'), '--root', (Join-Path $root 'frontend/dist'), '--port', $StaticPort `
    -PassThru -WindowStyle Hidden
$code = 1
try {
    Start-Sleep -Seconds 2
    Write-Host "[offline] static shell on http://127.0.0.1:$StaticPort - running e2e/offline.spec.ts"
    Push-Location (Join-Path $root 'e2e')
    try {
        $env:OIV_BASE_URL = "http://127.0.0.1:$StaticPort"
        & pnpm exec playwright test offline.spec.ts
        $code = $LASTEXITCODE
    }
    finally {
        Pop-Location
        Remove-Item Env:\OIV_BASE_URL -ErrorAction SilentlyContinue
    }
}
finally {
    Stop-Process -Id $static.Id -Force -ErrorAction SilentlyContinue
}

if ($code -ne 0) {
    Write-Host '[offline] FAILED'
    exit $code
}
Write-Host '[offline] PASSED'
