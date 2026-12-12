# FINAL_ADMIN_GUIDE — 관리자·개발자 안내

## 1. 역할과 권한

| 역할 | 할 수 있는 것 |
|---|---|
| owner(대표) | 전부 + 시스템 설정·긴급 정지·운영 배포 대상 켜기·자동 롤백 허용·매우 민감 서비스의 AI 허용 |
| admin | 서비스 등록·수정·키·관리자 관리(대표 제외)·AI 실행 |
| operator | 맡은 서비스의 오류 처리·AI 실행·정책(일부) |
| viewer | 맡은 서비스 보기 |

서비스별로 '보기/관리'를 따로 줍니다(관리자 탭). **승인 권한은 Guardian 에 없습니다**(운영실 대표).

## 2. 서비스 붙이기·끊기

- 붙이기: [NEW_SERVICE_ONBOARDING_GUIDE.md](NEW_SERVICE_ONBOARDING_GUIDE.md)
- 연결 확인: 서비스 → **연결 점검**(14항목) / 서비스 서버에서 `python -m guardian_monitor check`
- 잠시 끊기: 서비스 '수집' 끄기(받되 저장 안 함) 또는 서비스 서버 `GUARDIAN_ENABLED=0`
- 키 교체: 새 수집 키 발급 → 서비스 `.env` 교체 → 옛 키 지우기

## 3. 설정(설정 탭, 대표)

| 설정 | 기본 | 뜻 |
|---|---|---|
| emergency_stop | 끔 | 켜면 AI·수정·배포 모두 멈춤 |
| ai_analysis_enabled / ai_fix_enabled / ai_fix_auto | 끔 | AI 분석·수정안·분석 뒤 자동 수정 |
| ai_auto_min_severity | high | 이 심각도 이상 새 오류만 자동 분석 |
| ai_daily_budget_usd / ai_monthly_budget_usd | 5 / 100 | 넘으면 AI 멈춤 |
| ai_max_fix_attempts | 2 | 재수정 횟수 |
| deploy_enabled | 끔 | 승인된 수정 배포 대기열 |
| auto_deploy_enabled | 잠금 | 사람 승인 없는 배포는 켤 수 없음 |

환경 변수(서버 `.env`): `GUARDIAN_AI_PROVIDER`(disabled/anthropic/mock — 운영에서 mock 은 시작 거부), `GUARDIAN_ANTHROPIC_API_KEY`, `GUARDIAN_AI_MODEL`(기본 claude-opus-5-5), `GUARDIAN_REPOS_DIR`(저장소 사본 폴더 — 이 밖은 등록 거부), `GUARDIAN_INGEST_QUEUE_MAX`(5000), 상한들.

## 4. 장애 때

| 증상 | 확인 | 조치 |
|---|---|---|
| 현황 '작업 처리기' 빨강 | worker 하트비트 없음 | worker 재시작 — 하던 수정 작업은 2분 안에 자동 재개(1번), 그다음 '재개' 버튼 |
| 작업 큐 '적체' | 현황 하단 큐 수 | worker 늘리기·원인 오류 확인. 5,000 넘으면 수집이 503(서비스는 SDK 가 나중에 다시 보냄) |
| AI 분석이 '막힘' | 오류 상세의 사유 | 키·상한·서비스 정책·일시 중지·긴급 정지 |
| AI 429 | 작업·분석 '한도 초과' | 5·10·20분 뒤 자동 재시도, 계속이면 상한 조정 |
| 배포 rollback_failed | 작업 상세 배포 단계 | 사람이 서버 확인(자동으로 더 하지 않음) |
| 배포 'claimed' 에 오래 머묾 | 에이전트가 중간에 죽음 | 에이전트 로그·대상 파일 확인 후 수동 정리(자동 정리 없음) |

## 5. 감사·기록

설정 → 감사 로그(고칠 수 없음). 작업 상세 history·시험·배포 단계·승인자·커밋. 비용은 AI → 사용량·비용.

## 6. 개발(이 PC)

```powershell
# 저장소 사본 만들기(원본은 읽기만)
python pilot/make_repo_copy.py udj
# 시험 환경 점검
cd backend; .venv\Scripts\python ..\pilot\service_tests.py udj diary readyhae
# 시범·실패 상황
.venv\Scripts\python ..\pilot\e2e_scenarios.py collect   # 또는 pipeline / deploy / perf
# 시험
$env:PYTHONUTF8=1; .venv\Scripts\python -m pytest -q
```

로컬 구성: PostgreSQL 55432(Guardian)·56432(준비해 시험 사본), fakeredis 56379, Guardian API 8710·화면 5181, 운영실 시험 서버 8611, 스테이징 8402, 시험 사본 8401. `.local/` 은 git 에 넣지 않습니다(비밀·사본·결과).
