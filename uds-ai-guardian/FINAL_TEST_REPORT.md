# FINAL_TEST_REPORT — 최종 시험 결과 (2026-12-02)

**실행한 것만** 적었다. 이 PC(Windows 11), 격리 환경. AI 는 시험용 Mock.

## 1. 자동 시험

| 묶음 | 결과 | 명령 |
|---|---|---|
| Guardian 백엔드(pytest) | **82 통과** (PHASE 2~3 51 · AI 13 · 등록·정책 6 · PHASE 9~10 새 12) | `PYTHONUTF8=1 pytest -q` (backend) |
| 배포 에이전트 | **6 통과** | `pytest deployer/tests` |
| Python SDK | **19 통과** | `pytest sdk/python/tests` (시험 사본 venv) |
| 브라우저 SDK | **3 통과** | `node --test sdk/js/guardian-browser.test.mjs` |
| 운영실(브랜치 ec7d085) | **31 통과** | 운영실 `pytest -q` |
| 관리자 화면 빌드 | 성공 | `npm run build` (tsc + vite) |
| 마이그레이션 | 0005 적용, `alembic check` 변경 없음 | |
| 정적·보안 | bandit High 0 · ruff 버그 규칙 0 | SECURITY_VALIDATION_REPORT |

참고: 백엔드 시험은 `PYTHONUTF8=1` 이 필요하다(CLI 시험이 한글 출력을 cp949 로 읽다가 실패 — 기존 환경 문제, 기능 문제 아님).

## 2. 통합·시범(실제 프로세스, HTTP)

| 묶음 | 결과 |
|---|---|
| 12-01 기본 흐름 | 승인→배포 성공 3 · 거절 1 · 누락 0/60 (PILOT_RESULTS) |
| 12-02 실패 상황 C1~C15 | **15/15 PASS**(처음 실패 5건 원인·조치 기록) |
| 운영 안정성 R1·R2 | **2/2 PASS** |
| 성능 | 기록(PERFORMANCE_TEST_REPORT) |

## 3. 서비스별 시험 환경 점검(기존 서비스 시험을 Guardian 이 돌림)

| 서비스 | PASS | FAIL | BLOCKED | N/A | 비고 |
|---|---|---|---|---|---|
| 준비해 | 20 | 1 | 1 | 5 | FAIL=dormant(운영본에 기능 없음), BLOCKED=회원가입(시험 없음) |
| UDJ | 6 | 0 | 1 | 5 | 회귀 110 검사 OK |
| 기록해 | 8 | 2 | 1 | 4 | FAIL=회귀의 PDF 1(글꼴 환경)과 그에 묶인 '기능:일지' |

## 4. SDK 를 붙인 사본에서 기존 시험(원본 미적용)

| 서비스 | SDK 없음 | SDK 있음(로컬 Guardian 으로 전송) |
|---|---|---|
| UDJ | 110 OK · 0 FAIL | 110 OK · 0 FAIL |
| 기록해 | 33 OK · 1 FAIL(pdf) | 33 OK · 1 FAIL(pdf) |

## 5. 화면 확인(브라우저)

현황(AI 처리 흐름·큐) · 서비스 상세(연결·통합·연결 점검 14항목·AI/수집 설정) · AI 승인 탭(이력 9건) · AI 사용량·비용 탭 — 모두 표시·API 200 확인.

## 6. 하지 않은 시험(이유)

| 시험 | 이유 |
|---|---|
| 실제 Claude 분석·수정 | API 키 없음(BLOCKED) |
| 운영 서버·운영 운영실 | 승인 전 금지 |
| Docker 구성 | 이 PC 에 Docker 없음 |
| 브라우저 자동 시험(Playwright)·반응형 | 설치 승인 필요 |
| 시험 실행 네트워크 격리 | Windows 개발 PC |
| Android·iOS SDK | 만들지 않음(규격만) |
