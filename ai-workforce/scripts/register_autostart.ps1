# AI Company 를 '앱'처럼 쓰게 등록합니다.
#  1) Windows 로그인 때 백엔드(127.0.0.1:8710, 화면 포함)를 창 없이 자동 시작 — 작업 이름 AIWorkforce-Server
#     꺼지면 1분 뒤 다시 켬(최대 3번). 실행 시간 제한 없음.
#  2) 바탕화면·시작 메뉴에 'AI Company' 바로가기 — Edge 앱 창(--app)으로 열림
#  3) 지금 바로 백엔드를 켬
# 실행: powershell -ExecutionPolicy Bypass -File scripts\register_autostart.ps1
# 되돌리기: powershell -ExecutionPolicy Bypass -File scripts\register_autostart.ps1 -Remove
param([switch]$Remove)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$task = "AIWorkforce-Server"
$name = "AI Company"
$desktopLnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "$name.lnk"
$startLnk = Join-Path ([Environment]::GetFolderPath("Programs")) "$name.lnk"

if ($Remove) {
    Stop-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $task -Confirm:$false -ErrorAction SilentlyContinue
    Remove-Item $desktopLnk, $startLnk -ErrorAction SilentlyContinue
    Write-Host "지웠습니다: 작업 $task, 바로가기 2개 (data 폴더는 그대로)"
    return
}

# 1) 로그인 때 자동 시작
$pyw = Join-Path $root "backend\.venv\Scripts\pythonw.exe"
if (-not (Test-Path $pyw)) { throw "파이썬 가상환경이 없습니다: $pyw" }
$action = New-ScheduledTaskAction -Execute $pyw -Argument "`"$root\scripts\run_server.py`"" -WorkingDirectory "$root\backend"
$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger -Settings $settings -Principal $principal `
    -Description "AI Workforce 백엔드·화면(127.0.0.1:8710) 자동 시작" -Force | Out-Null
Write-Host "등록: 작업 스케줄러 '$task' (로그인 때 자동 시작)"

# 2) 바로가기(Edge 앱 창)
$edge = (Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe" -ErrorAction SilentlyContinue).'(default)'
if (-not $edge) { $edge = "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe" }
$shell = New-Object -ComObject WScript.Shell
foreach ($lnk in @($desktopLnk, $startLnk)) {
    $s = $shell.CreateShortcut($lnk)
    $s.TargetPath = $edge
    $s.Arguments = "--app=http://127.0.0.1:8710/#home"
    $s.IconLocation = "$root\scripts\aiw.ico,0"
    $s.Description = "AI Company · 가상 사무실"
    $s.Save()
}
Write-Host "바로가기: $desktopLnk"
Write-Host "바로가기: $startLnk"

# 3) 지금 켜기
Start-ScheduledTask -TaskName $task
$ok = $false
foreach ($i in 1..20) {
    Start-Sleep -Seconds 1
    try { $h = Invoke-RestMethod "http://127.0.0.1:8710/api/health" -TimeoutSec 2; $ok = $true; break } catch {}
}
if ($ok) { Write-Host "백엔드 응답: $($h | ConvertTo-Json -Compress)" }
else { Write-Host "백엔드가 20초 안에 응답하지 않았습니다. 로그: $root\data\logs\server.out.log" }
