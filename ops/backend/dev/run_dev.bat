@echo off
rem 운영실 개발 서버(문자·앱 알림은 data-dev 의 *-dry.log 로만). 화면은 frontend\dist 를 같이 냄.
cd /d %~dp0..
set OPS_DATA_DIR=data-dev
set OPS_SMS_DRY=1
set OPS_PUSH_DRY=1
set OPS_DEV=1
set OPS_PUBLIC_URL=http://localhost:8600
rem 문의 처리(2026-11-30): 기록해 창구를 dev\fake_bridge.py(127.0.0.1:8799)로 흉내
set OPS_BRIDGE=diary^|http://127.0.0.1:8799^|devbridgedevbridgedevbridgedev1
set OPS_AGENT_TOKENS=A:devtokendevtokendevtokendevtoken
.venv\Scripts\python.exe -m uvicorn app.main:app --port 8600
