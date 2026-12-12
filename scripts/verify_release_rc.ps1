# Clean-environment validation of the 0.1.0 SOURCE RELEASE CANDIDATE (OIV-005 §四)
#
# Runs the 14 required checks against `artifacts/release/OpenInspectVision-0.1.0-rc`
# and NOT against the development tree:
#
#  1  initialise from the release directory       8  WebSocket live stream
#  2  install dependencies (fresh venv)           9  create task + events
#  3  start the service                          10  restart persistence
#  4  health status                              11  CSV / JSON export
#  5  load SSD MobileNetV1                       12  database backup + restore
#  6  image CPU inference                        13  default JPEG mode: PyAV not loaded
#  7  video CPU inference                        14  shutdown + resource release
#
# Logs and a machine-readable result are written to artifacts/phase5/.
param(
    [string]$ReleaseDir = 'E:\AI-Robot\OpenInspectVision\artifacts\release\OpenInspectVision-0.1.0-rc',
    [string]$WorkDir    = 'E:\AI-Robot\OpenInspectVision\artifacts\rc-work',
    [int]$Port = 8200,
    [switch]$SkipInstall
)

$ErrorActionPreference = 'Stop'
$phase5 = 'E:\AI-Robot\OpenInspectVision\artifacts\phase5'
New-Item -ItemType Directory -Force -Path $phase5, $WorkDir | Out-Null
$logFile = Join-Path $phase5 'clean-env-validation.log'
$results = [ordered]@{}
$failures = @()
$restoreBackupName = $null
$startedAt = Get-Date

function Log([string]$msg) {
    $line = "[{0:HH:mm:ss}] {1}" -f (Get-Date), $msg
    Write-Host $line
    Add-Content -Path $logFile -Value $line
}
function Pass([string]$id, [string]$msg) {
    Log ("PASS [$id] " + $msg)
    $results[$id] = @{ passed = $true; detail = $msg }
}
function Fail([string]$id, [string]$msg) {
    Log ("FAIL [$id] " + $msg)
    $results[$id] = @{ passed = $false; detail = $msg }
    $script:failures += "${id}: $msg"
}
Set-Content -Path $logFile -Value "OpenInspect Vision 0.1.0 - clean-environment validation" -Encoding utf8
Log "release dir: $ReleaseDir"
Log "work dir:    $WorkDir"
Log "port:        $Port"

# ---------------------------------------------------------------- 1. init
Log '--- 1. initialising from the release directory'
if (-not (Test-Path (Join-Path $ReleaseDir 'README.md'))) { Fail '1-init' 'release directory missing README'; exit 1 }
$releaseFiles = (Get-ChildItem $ReleaseDir -Recurse -File).Count
$venv = Join-Path $WorkDir 'venv'
$data = Join-Path $WorkDir 'data'
if (-not $SkipInstall -and (Test-Path $venv)) { Remove-Item -Recurse -Force $venv }
if (Test-Path $data) { Remove-Item -Recurse -Force $data }
New-Item -ItemType Directory -Force -Path $data | Out-Null
Copy-Item (Join-Path $ReleaseDir 'backend\requirements.txt') (Join-Path $WorkDir 'requirements.txt') -Force
Pass '1-init' "$releaseFiles files in the release tree; isolated data dir created"

# ---------------------------------------------------------------- 2. deps
Log '--- 2. installing dependencies into a fresh venv'
$py = Join-Path $venv 'Scripts\python.exe'
if (-not $SkipInstall -or -not (Test-Path $py)) {
    $bootstrap = 'E:\AI-Robot\OpenInspectVision\backend\.venv\Scripts\python.exe'
    & $bootstrap -m venv $venv
    if ($LASTEXITCODE -ne 0) { Fail '2-install' 'venv creation failed'; exit 1 }
    Log '  installing from the release requirements.txt (this takes a few minutes)...'
    & $py -m pip install --quiet --disable-pip-version-check -r (Join-Path $ReleaseDir 'backend\requirements.txt') 2>&1 |
        Tee-Object -Append -FilePath $logFile | Out-Null
    if ($LASTEXITCODE -ne 0) { Fail '2-install' 'pip install failed'; exit 1 }
}
$installed = (& $py -m pip list --format=freeze 2>$null | Measure-Object).Count
Pass '2-install' "fresh venv with $installed packages from the release requirements.txt"

# ---------------------------------------------------------------- 3. start
Log '--- 3. starting the service from the release tree'
$env:OIV_DATA_DIR = $data
$env:OIV_PHASE5_DIR = $phase5
$env:OIV_MODELS_DIR = 'E:\AI-Robot\OpenInspectVision\backend\models'
$env:PYTHONPATH = Join-Path $ReleaseDir 'backend'
$outLog = Join-Path $phase5 'rc-service.out.log'
$errLog = Join-Path $phase5 'rc-service.err.log'
$proc = Start-Process -FilePath $py -ArgumentList '-m', 'openinspect', '--port', "$Port" `
    -WorkingDirectory (Join-Path $ReleaseDir 'backend') `
    -RedirectStandardOutput $outLog -RedirectStandardError $errLog -PassThru -WindowStyle Hidden
$base = "http://127.0.0.1:$Port/api/v1"
$ready = $false
for ($i = 0; $i -lt 120; $i++) {
    Start-Sleep -Seconds 1
    try { Invoke-RestMethod "$base/system/health" -TimeoutSec 2 | Out-Null; $ready = $true; break } catch { }
}
if ($ready) { Pass '3-start' "service ready after $($i)s (pid $($proc.Id))" }
else { Fail '3-start' 'service did not start'; Get-Content $errLog -Tail 30 | Add-Content $logFile; exit 1 }

try {
    # ------------------------------------------------------------ 4. health
    Log '--- 4. health status'
    $diag = (Invoke-RestMethod "$base/system/diagnostics" -TimeoutSec 30).data
    $nonOk = @($diag.checks | Where-Object { $_.status -ne 'ok' })
    if ($diag.status -eq 'ok' -and $nonOk.Count -eq 0) {
        Pass '4-health' "diagnostics status=ok, $($diag.checks.Count) checks green"
    } else {
        Fail '4-health' ("status=" + $diag.status + "; non-ok: " + (($nonOk | ForEach-Object { $_.name + '=' + $_.status }) -join ', '))
    }

    # ------------------------------------------------------- 5. model load
    Log '--- 5. SSD MobileNetV1 loaded'
    $m = (Invoke-RestMethod "$base/models/state" -TimeoutSec 30).data
    if ($m.state -eq 'loaded' -and $m.modelId -eq 'ssd-mobilenet-v1-coco' -and $m.backend -eq 'cpu') {
        Pass '5-model' "loaded $($m.modelId) on $($m.backend) in $([math]::Round($m.loadMs)) ms"
    } else { Fail '5-model' "state=$($m.state) model=$($m.modelId)" }
    $reg = (Invoke-RestMethod "$base/models/registry" -TimeoutSec 30).data
    if ($reg.usable -contains 'ssd-mobilenet-v1-coco') { Log '  registry: model integrity + licence verified' }

    # -------------------------------------------- 6/7/8/9/11. functional
    & $py (Join-Path $ReleaseDir 'scripts\clean_env_check.py') --port $Port `
        --results (Join-Path $phase5 'rc-results.json') 2>&1 | Tee-Object -Append -FilePath $logFile | Out-Null
    if ($LASTEXITCODE -eq 0) {
        $r = Get-Content (Join-Path $phase5 'rc-results.json') -Raw | ConvertFrom-Json
        Pass '6-image'   "image inference avg $($r.imageInferenceAvgMs) ms"
        Pass '7-video'   "$($r.videoFrames) frames processed continuously"
        Pass '8-websocket' "$($r.wsFrames) frame messages received"
        Pass '9-task'    "task $($r.taskCode) with $($r.events) persisted events"
        Pass '11-export' 'CSV and JSON exports match the database'
    } else {
        Fail '6-image' 'functional checks failed (see log)'
    }

    # ------------------------------------------------- 12. backup + restore
    Log '--- 12. database backup and restore'
    $backup = (Invoke-RestMethod "$base/backups" -Method Post -TimeoutSec 120).data
    if ($backup.integrity -eq 'ok') { Log "  backup created: $($backup.fileName) ($($backup.sizeBytes) bytes)" } else { Fail '12-backup' 'backup integrity not ok' }
    # a restore without confirmation must be refused with a stable code
    $refusedCode = $null
    try {
        Invoke-RestMethod "$base/backups/restore" -Method Post -TimeoutSec 60 -ContentType 'application/json' `
            -Body (@{ fileName = $backup.fileName; confirm = $false } | ConvertTo-Json) | Out-Null
    } catch {
        $refusedCode = ($_.ErrorDetails.Message | ConvertFrom-Json).detail.code
    }
    if ($refusedCode -ne 'restore_not_confirmed') { Fail '12-backup' "restore without confirmation returned '$refusedCode'" }

    # while the service is running the database is locked: a restore must report that
    # clearly (409 restore_service_running) instead of a 500.
    $lockedCode = $null
    try {
        Invoke-RestMethod "$base/backups/restore" -Method Post -TimeoutSec 90 -ContentType 'application/json' `
            -Body (@{ fileName = $backup.fileName; confirm = $true } | ConvertTo-Json) | Out-Null
    } catch {
        $lockedCode = ($_.ErrorDetails.Message | ConvertFrom-Json).detail.code
    }
    Log "  restore while running -> $lockedCode"
    $script:restoreBackupName = $backup.fileName

    # ------------------------------------------------- 13. PyAV not loaded
    Log '--- 13. default JPEG mode: PyAV not loaded'
    $gplOut = Join-Path $phase5 'rc-gpl-boundary.json'
    $savedEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $gpl = @()
    & 'E:\AI-Robot\OpenInspectVision\backend\.venv\Scripts\python.exe' `
        (Join-Path $ReleaseDir 'scripts\verify_gpl_boundary.py') --port $Port *>&1 |
        ForEach-Object { $gpl += "$_" }
    $ErrorActionPreference = $savedEap
    ($gpl -join "`n") | Add-Content $logFile
    $gplPath = Join-Path $phase5 'gpl-boundary.json'
    $gplOk = $false
    if (Test-Path $gplPath) {
        $gplData = Get-Content $gplPath -Raw | ConvertFrom-Json
        $gplOk = [bool]$gplData.passed
        Copy-Item $gplPath $gplOut -Force
    }
    elseif ($gpl -match '"passed":\s*true') {
        $gplOk = $true
    }
    if ($gplOk) { Pass '13-gpl' 'PyAV not imported; probe gated; GPL codecs inactive' }
    else { Fail '13-gpl' 'GPL boundary verification failed' }
}
finally {
    # ------------------------------------------------------ 10. restart
    Log '--- 10. restart persistence'
    Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 3
    $proc = Start-Process -FilePath $py -ArgumentList '-m', 'openinspect', '--port', "$Port" `
        -WorkingDirectory (Join-Path $ReleaseDir 'backend') `
        -RedirectStandardOutput $outLog -RedirectStandardError $errLog -PassThru -WindowStyle Hidden
    $ready = $false
    for ($i = 0; $i -lt 120; $i++) {
        Start-Sleep -Seconds 1
        try { Invoke-RestMethod "$base/system/health" -TimeoutSec 2 | Out-Null; $ready = $true; break } catch { }
    }
    if ($ready) {
        & $py (Join-Path $ReleaseDir 'scripts\clean_env_check.py') --port $Port --phase post-restart `
            --results (Join-Path $phase5 'rc-results.json') 2>&1 | Tee-Object -Append -FilePath $logFile | Out-Null
        if ($LASTEXITCODE -eq 0) { Pass '10-restart' 'task, run summary and events survived the restart' }
        else { Fail '10-restart' 'persistence check after restart failed' }

        # --- 12 (cont.): full restore cycle with the service stopped -------------
        if ($lockedCode -eq 'restore_service_running') {
            Log '  stopping the service to perform the restore'
            try { Invoke-RestMethod "$base/vision/session/stop" -Method Post -TimeoutSec 20 | Out-Null } catch { }
            Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
            # Windows can keep a SQLite handle alive for a moment after the process
            # exits. Poll until the database files are exclusively openable.
            $dbFiles = @(
                (Join-Path $data 'openinspect.db'),
                (Join-Path $data 'openinspect.db-wal'),
                (Join-Path $data 'openinspect.db-shm')
            )
            $releasedAt = -1
            for ($w = 0; $w -lt 40; $w++) {
                $allFree = $true
                foreach ($f in $dbFiles) {
                    if (-not (Test-Path $f)) { continue }
                    try {
                        $fs = [System.IO.File]::Open($f, 'Open', 'ReadWrite', 'None')
                        $fs.Close()
                    }
                    catch { $allFree = $false; break }
                }
                if ($allFree) { $releasedAt = $w; break }
                Start-Sleep -Milliseconds 500
            }
            if ($releasedAt -ge 0) {
                Log "  service stopped; database handles released after $([math]::Round($releasedAt * 0.5, 1))s"
            }
            else {
                Log '  WARNING: database handles still held after 20s'
            }
            $restoreScript = Join-Path $WorkDir 'restore_once.py'
            @"
import importlib.util, json, sys
from pathlib import Path

# Load backup.py in isolation: importing the `openinspect` package would start the
# service bootstrap and open the very database we are about to replace.
mod_path = Path(r'$ReleaseDir') / 'backend' / 'openinspect' / 'backup.py'
spec = importlib.util.spec_from_file_location('oiv_backup_offline', mod_path)
module = importlib.util.module_from_spec(spec)
sys.modules['oiv_backup_offline'] = module   # dataclass annotations need this
spec.loader.exec_module(module)

mgr = module.BackupManager(Path(r'$data') / 'openinspect.db')
result = mgr.restore_backup(r'$($script:restoreBackupName)', confirm=True)
print('RESTORE_RESULT ' + json.dumps(result))
"@ | Set-Content -Path $restoreScript -Encoding utf8
            # The helper logs to stderr through the project logger; under
            # $ErrorActionPreference='Stop' PowerShell would treat that as a fatal
            # native-command error, so relax it just for this call.
            $savedEap = $ErrorActionPreference
            $ErrorActionPreference = 'Continue'
            $restoreOut = @()
            & $py $restoreScript *>&1 | ForEach-Object { $restoreOut += "$_" }
            $restoreCode = $LASTEXITCODE
            $ErrorActionPreference = $savedEap
            $restoreOut | Add-Content $logFile
            if ($restoreCode -eq 0 -and ($restoreOut -join "`n") -match 'RESTORE_RESULT') {
                Pass '12-backup' "backup created + restore refused when locked, then restored offline (safety copy kept)"
            } else { Fail '12-backup' 'offline restore failed' }
            # bring the service back so step 14 can shut it down cleanly
            $proc = Start-Process -FilePath $py -ArgumentList '-m', 'openinspect', '--port', "$Port" `
                -WorkingDirectory (Join-Path $ReleaseDir 'backend') `
                -RedirectStandardOutput $outLog -RedirectStandardError $errLog -PassThru -WindowStyle Hidden
            for ($i = 0; $i -lt 60; $i++) {
                Start-Sleep -Seconds 1
                try { Invoke-RestMethod "$base/system/health" -TimeoutSec 2 | Out-Null; break } catch { }
            }
            $afterRestore = (Invoke-RestMethod "$base/tasks" -TimeoutSec 20).data
            Log ("  after restore: " + $afterRestore.meta.total + ' task(s) present')
        } else {
            Fail '12-backup' "restore while running returned '$lockedCode' instead of restore_service_running"
        }
    }
    else { Fail '10-restart' 'service did not restart' }

    # ------------------------------------------------------ 14. shutdown
    Log '--- 14. shutdown and resource release'
    try { Invoke-RestMethod "$base/vision/session/stop" -Method Post -TimeoutSec 30 | Out-Null } catch { }
    Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 3
    $alive = [bool](Get-Process -Id $proc.Id -ErrorAction SilentlyContinue)
    $portFree = $true
    try {
        $l = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, $Port); $l.Start(); $l.Stop()
    } catch { $portFree = $false }
    if (-not $alive -and $portFree) { Pass '14-shutdown' "process exited and port $Port released" }
    else { Fail '14-shutdown' "alive=$alive portFree=$portFree" }
}

# ---------------------------------------------------------------- summary
$passed = @($results.Values | Where-Object { $_.passed }).Count
$total = $results.Count
$summary = [ordered]@{
    releaseDir  = $ReleaseDir
    startedAt   = $startedAt.ToString('o')
    finishedAt  = (Get-Date).ToString('o')
    port        = $Port
    checks      = $results
    passed      = $passed
    total       = $total
    failures    = $failures
    verdict     = $(if ($failures.Count -eq 0) { 'PASS' } else { 'FAIL' })
}
$summary | ConvertTo-Json -Depth 6 | Set-Content -Path (Join-Path $phase5 'clean-env-validation.json') -Encoding utf8
Log ""
Log "RESULT: $passed/$total checks passed - $($summary.verdict)"
if ($failures.Count -gt 0) { $failures | ForEach-Object { Log "  - $_" }; exit 1 }
exit 0
