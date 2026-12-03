# PHASE_PROGRESS — UDS AI Guardian PHASE 4~10 진행 기록

- 갱신: 2026-12-02 13시(KST) · 보고서: [PHASE4_10_REPORT.md](PHASE4_10_REPORT.md) · 시범: [PILOT_RESULTS.md](PILOT_RESULTS.md)
- **12-02 추가 지시(PHASE 9 후반·PHASE 10 원문)** 반영: [PHASE9_IMPLEMENTATION_REPORT.md](PHASE9_IMPLEMENTATION_REPORT.md) · [PHASE10_IMPLEMENTATION_REPORT.md](PHASE10_IMPLEMENTATION_REPORT.md) · [FINAL_TEST_REPORT.md](FINAL_TEST_REPORT.md). 아래 '12-02' 절이 최신이다.
- 상태 값: DONE · IN_PROGRESS · BLOCKED · NOT_STARTED. **실제로 만들고 시험한 것만 DONE.** "DONE(Mock)" 은 시험용 모의 AI 로만 확인했다는 뜻.
- 공통 BLOCKED: **Anthropic API 키 없음** → 실제 Claude 호출 확인. 풀리는 조건: 대표가 Guardian 전용 키를 `uds-ai-guardian/backend/.env.local`
  에 `GUARDIAN_ANTHROPIC_API_KEY=…` 로 넣고 `GUARDIAN_AI_PROVIDER=anthropic`(지금은 mock), Celery·API 재시작.
- (12-01) 지시문이 PHASE 9 중간에서 끊겨 가정으로 진행 → 12-02 원문을 받아 보완(가정했던 지표·확장 범위를 원문 기준으로 다시 정리).

## 0. 복구 시점 상태 (작업 시작 전 확인)

| 항목 | 상태 |
|---|---|
| PHASE 1~3 | 문서·코드 있음. uds-ai-guardian 폴더 **미커밋**(지금도) |
| PHASE 4~10 코드 | 없었음(계획 문서만) |
| DB 마이그레이션 | 0001·0002 → 이번에 0003·0004 추가 |
| 시험 | Guardian 51 · Python SDK 18 · JS 3 |
| 서버 A·B | 읽기만(nproc·free·df·uptime) — 변경 없음. A 디스크 73%, B 15% |

## PHASE 4 — Claude AI 오류 분석

| 기능 | 상태 | 근거 |
|---|---|---|
| Anthropic 클라이언트(공식 SDK 2.15·스트리밍·구조화 출력·effort·시간 제한·재시도·거절/잘림·요청 ID) | DONE(코드) / **BLOCKED(실호출)** | `app/ai/provider.py`, SDK 서명 확인 |
| 키·모델 환경 변수, 키 저장·출력 안 함 | DONE | `config.py` |
| Mock 제공자(시험 전용·운영 시작 거부·결과 is_mock 표시) | DONE | 시험 |
| 키 없을 때 완료로 안 보이게 | DONE | `test_no_key_is_blocked_not_completed` |
| 분석 파이프라인·결과 12항목(요약~위험도·필요 정보) | DONE(Mock) | `test_mock_analysis_context_safety_and_dedupe` |
| 코드 탐색(스택→저장소 경로·함수·파일 이력·커밋 고정) | DONE | 시범에서 `_testbed_faults.py:17` 찾음 |
| 비밀 제외·가림·프롬프트 인젝션 방어 | DONE | `test_repo_reader_excludes_secrets` |
| 비용 기록·단가 설정·하루/월/시간 상한·중복 분석 방지·상한 때 수집 계속 | DONE | 시험 3개 |
| 자동 분석(Celery, 새 묶음·회귀, 기준 심각도, 서비스 정책) | DONE | 시범 4회 |
| 실제 Claude 로 원인·근거·해결 제시 | **BLOCKED** | 키 |

## PHASE 5 — AI 자동 코드 수정

| 기능 | 상태 | 근거 |
|---|---|---|
| 격리 worktree·브랜치 guardian/fix/{service}/error-{id}(재작업 -v2…) | DONE | 시험·시범(v1~v5) |
| 원본 저장소 main·작업 트리 무변경, 보호 브랜치 거부 | DONE | 시험에서 main 해시·파일 비교 |
| 백업(base)·커밋·diff·변경 파일·이유·동작 변화·이력 | DONE | |
| 수정안 검증(허용 경로·제외·1회 일치·10개·6천 자) | DONE | `test_special_risk_separated` |
| 특별 위험 분리 → needs_special_review, 대표만 진행 | DONE | |
| 금지 패턴·비밀·인증 제거 감지 | DONE | |
| PR 자동 생성 | **BLOCKED** | GitHub CLI 미로그인·원격 쓰기 승인 없음 |

## PHASE 6 — 자동 시험·품질

| 기능 | 상태 | 근거 |
|---|---|---|
| 수정 전·후 시험·회귀·PASS/FAIL/BLOCKED/N/A | DONE | 시험·시범(항목 25~26개) |
| 문법·정적(ruff)·보안(bandit)·의존성·타입(N/A)·서버 기동·연기·재현 | DONE | |
| 서비스 기존 시험 스크립트(준비해 9개)·수정 전 실패는 '이전부터 실패'로 표시 | DONE | dormant_test 가 운영본에서 원래 실패 |
| 기능 목록(시험 없는 기능 BLOCKED, 없는 기능 N/A) | DONE | 회원가입 BLOCKED, 결제 N/A |
| 재수정(최대 횟수·같은 실패 반복 금지·비용 상한) | DONE | 시험 2개 |
| 화면 빌드 시험 | DONE(코드) / 시범 미발생 | 시범 수정은 백엔드만 |
| 브라우저 호환성·반응형 자동 시험 | BLOCKED | Playwright 등 설치 승인 필요 |
| 네트워크 격리 | BLOCKED | Windows 개발 PC |
| 실제 서비스 대상 파괴적 보안 시험 | 하지 않음(지시대로) | |

## PHASE 7 — 운영실 승인 통합

| 기능 | 상태 | 근거 |
|---|---|---|
| Guardian: 커밋 묶은 승인 요청·상세 창구·커밋 불일치/재확인 없음 거절·무효화·재수정/추가 검토 | DONE | 시험 4개 |
| AI 자기 승인 불가 | DONE | 관리자 API 에 승인 없음 |
| 운영실(별도 브랜치): /api/event/ai·알림 2종·AI 탭·대표+인증번호·결과 전송·이력 | DONE | 운영실 시험 31(기존 26+5), 시범 4회, 화면 확인 |
| 운영실 원본 반영·운영 배포 | BLOCKED | 대표 승인 |
| Guardian 쪽 무효를 운영실에 바로 알리기 | NOT_STARTED | 계약에 이벤트 없음(결정 때 409 로 앎) |

## PHASE 8 — 배포·롤백

| 기능 | 상태 | 근거 |
|---|---|---|
| 배포 방식 선택: 혼합(pull 에이전트) | DONE | DEPLOYMENT_METHOD_COMPARISON 근거 |
| 승인 → 대기열(조건 6개), 결정적 서명 묶음, 금지 파일 거절 | DONE | 시험·시범 |
| 에이전트: 서명·해시·승인 커밋·경로 검사·백업(회전)·반영·재시작·헬스체크 | DONE | 에이전트 시험 5 + 시범 |
| 자동 롤백(사전 승인 정책)·승인 롤백(운영실 긴급 승인) | DONE | 에이전트 시험 |
| 시험 환경(스테이징 8402) 배포·헬스체크 | DONE | 시범: 재현 주소 500→200 |
| 운영 배포·운영 서버 에이전트 설치 | BLOCKED(설계상) | 사용자 승인 전 안 함 |

## PHASE 9 — 시범(준비해 시험 사본, Mock)

| 기능 | 상태 | 근거 |
|---|---|---|
| 오류→수집→분석→수정→시험→운영실 승인→배포→확인 반복 | DONE | PILOT_RESULTS.md |
| 거절 경로 | DONE | PILOT_RESULTS.md |
| 누락·중복 | DONE | PILOT_RESULTS.md |
| 실제 Claude 분석 정확도 | BLOCKED | 키 |
| PHASE 9 원문 나머지 지표 | 가정으로 대체 | 지시문 끊김 |

## PHASE 10 — 서비스 확장(가정)

| 기능 | 상태 | 근거 |
|---|---|---|
| 프로필로 서비스 등록(onboard-service)·수집 키 파일(600) | DONE | `test_onboard.py` |
| 서비스별 AI 정책(전송 허용·자동 분석·수정) | DONE | 기록해 AI 금지 확인 |
| UDJ·기록해 로컬 Guardian 등록 | DONE | 저장소 없음 → AI 수정 막힘 |
| UDJ·기록해 저장소 복사본·SDK 적용 | BLOCKED | 승인·방침 검토 |
| 새 서비스 템플릿 | DONE | `onboarding/profiles/template-fastapi-react.json` |

## 시험 기록

| 묶음 | 결과 |
|---|---|
| Guardian 백엔드(pytest) | **70 통과**(51 + AI 13 + 등록·정책 6) |
| Python SDK | 18 통과(이번에 바뀌지 않음) |
| 브라우저 SDK | 3 통과 |
| 배포 에이전트 | 5 통과 |
| 운영실(브랜치) | 31 통과 |
| 관리자 화면·운영실 화면 빌드 | 성공 |
| 마이그레이션 0003·0004 왕복·`alembic check` | 성공 |
| 시범 전체 흐름 | PILOT_RESULTS.md |


---

## 12-02 — PHASE 9 후반·PHASE 10 (원문 기준)

### PHASE 9 시범·안정성

| 기능 | 상태 | 근거 |
|---|---|---|
| 전체 14단계 연결(수집~롤백) | DONE(Mock) | INTEGRATION_TEST_REPORT §1 |
| 실패 상황 15개(화면 JS·React·API·DB·외부 API·자원·네트워크·반복·동시·잘못된 수정·시험 실패·거절·승인 뒤 변경·헬스 실패·롤백) | DONE — 15/15 PASS | INTEGRATION_TEST_REPORT §2 |
| 지표 14개 | DONE(측정한 것) · AI 분석/수정 품질·비용 실측 **BLOCKED(키)** · 사람 승인 대기 시간 미측정 | PILOT_OPERATION_REPORT |
| Guardian 장애 때 서비스 정상 | DONE | R2: 30/30 정상 |
| 전송 실패 재시도·횟수 제한 | DONE | C7·R2, SDK |
| 큐 적체 보호 | DONE(코드·설정) / 발동 시험 안 함(최대 468 < 5,000) | ingest.py |
| 중복 이벤트 방지 | DONE | C7 |
| 재시작 뒤 작업 복구·중단/재개 | DONE | R1(144.5초), 단위 |
| 로그·감사 보존 | DONE(PHASE 2 트리거) | |
| API 호출 한도 초과 | DONE(Mock 429·재시도) / 실제 429 BLOCKED | 단위 |
| 배포 에이전트 중간 사망 자동 정리 | NOT_STARTED | FAILURE_RECOVERY §5 |
| 보고서 8개 | DONE | |

### PHASE 10 확장·통합

| 기능 | 상태 | 근거 |
|---|---|---|
| UDJ·기록해·준비해 등록·저장소 사본·시험 환경 | DONE(로컬) | MULTI_SERVICE_INTEGRATION_REPORT |
| 세 서비스 SDK 패치 | DONE(사본 브랜치·`git apply --check`) / 원본 적용 **BLOCKED(승인)** | pilot/{udj,diary,readyhae} |
| 서비스 등록 API·연결 점검·연결 시험 | DONE | 단위·화면 |
| 서비스별 수집·가림 설정·전송 통계 | DONE | 단위 |
| 대시보드 A~G | DONE | PHASE10_IMPLEMENTATION_REPORT §3, 브라우저 확인 |
| SDK: Python·JS·TS·React | DONE / Android·iOS SDK NOT_STARTED(규격만) | GUARDIAN_SDK_GUIDE |
| 운영실 통합 | DONE(별도 브랜치 ec7d085, 시험 서버 실제 HTTP) / 운영 반영 **BLOCKED(승인)** | OPERATION_ROOM_INTEGRATION_REPORT |
| 보안 원칙 12개 | DONE(네트워크 격리만 BLOCKED) | FINAL_SECURITY_AUDIT |
| 운영 Docker 구성(git·볼륨·격리 시험) | NOT_STARTED(Docker 없음) | FINAL_DEPLOYMENT_GUIDE §1 |
| 문서 13개 | DONE | |

### 12-02 시험

| 묶음 | 결과 |
|---|---|
| Guardian 백엔드 | 82 통과 |
| 배포 에이전트 | 6 통과 |
| Python SDK | 19 통과 |
| 브라우저 SDK | 3 통과 |
| 운영실(브랜치) | 31 통과 |
| 화면 빌드·마이그레이션 0005·alembic check | 성공 |
| 시나리오 C1~C15·R1·R2 | 17/17 PASS(최종) |

### 공통 BLOCKED(풀리는 조건)

| 항목 | 조건 |
|---|---|
| 실제 Claude 분석·수정·비용 | Guardian 전용 Anthropic 키 + 방침 검토 |
| 운영실 운영 반영 | 브랜치 ec7d085 병합·배포 승인 |
| Guardian 운영 배포 | 서버 결정(기존 서버 B 제안) + 승인 |
| 서비스 원본 SDK 적용 | 서비스별 승인 |
| UDJ·기록해 운영본 기준 사본 | 운영 서버 읽기 복사 승인 |
| PR 자동 생성 | GitHub 로그인·원격 쓰기 승인 |
| 브라우저 자동 시험 | Playwright 설치 승인 |
