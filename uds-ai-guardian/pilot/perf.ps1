# 시험 사본(8401) 성능 측정 한 묶음: 응답 시간(3경로 × 2000번) + 프로세스 메모리 + 1분 동안 쉬는 상태 CPU 시간
# 사용: powershell -File pilot/perf.ps1 -Label sdk-on
param([string]$Label = "run", [int]$N = 2000)
$env:MSYS_NO_PATHCONV = "1"; $env:PYTHONIOENCODING = "utf-8"
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root "backend\.venv\Scripts\python.exe"
$sc = Join-Path $root "pilot\scenarios.py"
$procId = (Get-NetTCPConnection -LocalPort 8401 -State Listen).OwningProcess | Select-Object -First 1
$p = Get-Process -Id $procId
$out = [ordered]@{ label = $Label; pid = $procId }
foreach ($path in @("/api/health", "/api/_testbed/db", "/api/_testbed/raise/keyerror")) {
  $r = & $py $sc bench $path $N | ConvertFrom-Json
  $out[$path] = "p50 $($r.p50) / p95 $($r.p95) / p99 $($r.p99) / mean $($r.mean) ms"
}
$p.Refresh(); $out.rss_mb = [math]::Round($p.WorkingSet64 / 1MB, 1); $out.private_mb = [math]::Round($p.PrivateMemorySize64 / 1MB, 1)
$c0 = $p.TotalProcessorTime.TotalMilliseconds; Start-Sleep -Seconds 60; $p.Refresh()
$out.idle_cpu_ms_per_min = [math]::Round($p.TotalProcessorTime.TotalMilliseconds - $c0, 0)
$out.threads = $p.Threads.Count
$out | ConvertTo-Json
