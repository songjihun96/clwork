# (서버 없이 쓸 때만) Windows 작업 스케줄러에 매일 09:00(이 PC 시간대) 예약 실행을 등록합니다.
# 백엔드 서버(register_autostart.ps1)를 쓰면 서버가 10분마다 문서를 확인하므로 이 작업은 등록하지 않습니다.
# 사용자가 직접 실행하세요(이 스크립트는 자동으로 실행되지 않습니다).
# - StartWhenAvailable: PC 가 꺼져 놓친 경우 켜진 뒤 한 번 실행(catch-up)
# - 시스템 안 '예약 실행' 토글이 꺼져 있으면 실행돼도 아무것도 하지 않고 skipped 로 남깁니다.
# 지우기: Unregister-ScheduledTask -TaskName AIWorkforce-Daily -Confirm:$false
param([string]$Time = "09:00")
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root "backend\.venv\Scripts\python.exe"
$action = New-ScheduledTaskAction -Execute $py -Argument "-X utf8 -m app.cli scheduled" -WorkingDirectory (Join-Path $root "backend")
$trigger = New-ScheduledTaskTrigger -Daily -At $Time
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 4)
Register-ScheduledTask -TaskName "AIWorkforce-Daily" -Action $action -Trigger $trigger -Settings $settings -Description "AI Workforce 매일 업무 확인" -Force
