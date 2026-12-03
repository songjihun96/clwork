# SERVICE_ONBOARDING_GUIDE — 새 서비스를 Guardian 에 붙이는 법 (PHASE 10)
> 2026-12-02: 새 판은 [NEW_SERVICE_ONBOARDING_GUIDE.md](NEW_SERVICE_ONBOARDING_GUIDE.md). 이 문서는 기록으로 둔다.

- 서비스마다 기술 구조·DB·인증·배포가 다르므로 **합치지 않고 등록만 한다.** 서비스 원본 코드는 바꾸지 않고, 붙이는 몇 줄은 각 서비스 담당이 검토해 반영한다.
- 예시 프로필: `onboarding/profiles/` — readyhae(시범), udj, diary(기록해), template-fastapi-react(새 서비스)

## 1. 프로필 쓰기

| 칸 | 뜻 |
|---|---|
| service | key(운영실 platform id 와 같게)·이름·민감도(low~very_high)·시범 여부 |
| environments | production/staging/development 주소·헬스체크 주소 |
| repo | 수정 허용 경로(glob), 보호 경로(특별 위험), AI 에 보내지 않을 경로 |
| test_profile | 시험 Python·백엔드 폴더·앱 모듈·시험 명령·연기 시험·오류 재현 주소·기능 목록 |
| deploy | 배포 경로, 자동 롤백 허용(기본 false), 켜짐(기본 false) |
| ai_policy | ai_allowed(AI 로 보내도 되나), auto_analyze, fix_enabled — 민감도 very_high 면 기본으로 AI 금지 |

## 2. 등록

```powershell
cd uds-ai-guardian\backend
.venv\Scripts\python -m app.cli onboard-service --profile ..\onboarding\profiles\template-fastapi-react.json
# 수집 키까지(비밀값은 파일에만, 화면에 안 찍음)
.venv\Scripts\python -m app.cli onboard-service --profile ..\onboarding\profiles\udj.json --ingest-key production --key-out ..\.local\keys\udj-production.env
# AI 수정까지 쓰려면 Guardian 이 관리하는 저장소 복사본(git)을 지정
.venv\Scripts\python -m app.cli onboard-service --profile ..\onboarding\profiles\readyhae.json --repo ..\.local\repos\readyhae
```

여러 번 돌려도 같은 결과(서비스·환경·저장소 규칙을 고침). 수집 키는 돌릴 때마다 새로 발급되니 필요할 때만 `--ingest-key`.

## 3. 서비스에 SDK 붙이기

MONITORING_AGENT_GUIDE.md. 요약: 백엔드 `main.py` 끝에 `setup_guardian(app, engine=engine)`, 화면 `main.jsx` 에 `init` + ErrorBoundary, API 실패에 `reportApiFailure`. 키 3개는 서버 `.env` 에만.

## 4. AI 수정·배포를 켜는 순서(서비스마다)

1. 수집만 → 1~2주 관찰(오탐·심각도 규칙)
2. 저장소 복사본 + 시험 설정 → `ai_policy.auto_analyze` (분석만)
3. 수정 켜기(`fix_enabled`) — 시험 설정의 baseline 이 대부분 통과해야 의미가 있음
4. 배포 대상: 먼저 스테이징, 운영 대상은 대표만 켤 수 있음. 배포 에이전트는 대상 서버에 전용 계정으로(DEPLOYMENT_GUIDE)

## 5. 지금 상태

| 서비스 | 등록 | 저장소 | AI 정책 | 비고 |
|---|---|---|---|---|
| 준비해 | ✅ | ✅ 시범 저장소(.local) | 분석·수정 | 시범 완료(Mock) |
| UDJ | ✅ | ❌ | 분석만(수정 꺼짐) | 계정 원본 — PHASE 1 결정대로 마지막·제안까지만 |
| 기록해 | ✅ | ❌ | **AI 금지** | 가장 민감한 데이터·결제 — 가림 강화와 방침 검토 뒤 |
