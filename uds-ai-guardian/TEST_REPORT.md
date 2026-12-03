# TEST_REPORT — UDS AI Guardian 시험 결과

- PHASE 4~10(2026-12-01 밤)이 맨 위, 그 아래 PHASE 3, PHASE 2.
- 장소: 개발 PC(Windows 11). **운영 서버·운영 DB·운영 사용자 데이터는 쓰지 않았다.** 모든 오류·계정은 가상 데이터.
- **실제 Claude 호출 시험은 미실행(BLOCKED — API 키 없음).** AI 결과는 모두 시험용 Mock.

# PHASE 4~10 — AI 분석·수정·시험·승인·배포·시범·등록

| 묶음 | 결과 | 비고 |
|---|---|---|
| Guardian 백엔드 pytest | **70 성공 / 0 실패** | 이번에 더한 것: `test_ai.py` 13, `test_onboard.py` 6(나머지는 기존) |
| 배포 에이전트 `deployer/tests` | **5 성공** | 성공·자동 롤백·승인 롤백·거절 6종·백업 회전 |
| 운영실(별도 브랜치) `ops/backend/tests` | **31 성공** | 기존 26 + 승인 통합 5 |
| Python SDK / 브라우저 SDK | 18 / 3 성공 | 이번에 바뀌지 않음, 다시 돌려 확인 |
| 관리자 화면·운영실 화면 빌드 | 성공 | |
| 마이그레이션 0003·0004 왕복, `alembic check` | 성공 | |
| 실제 Claude 분석·수정 | **미실행(BLOCKED)** | 키 |
| PR 생성 | **미실행(BLOCKED)** | GitHub 미로그인 |
| 브라우저 호환성 자동 시험 | **미실행(BLOCKED)** | 도구 설치 승인 |
| 시범 전체 흐름 | PILOT_RESULTS.md | |

## 주요 자동 시험(`backend/tests/test_ai.py`)
| 시험 | 확인 |
|---|---|
| test_no_key_is_blocked_not_completed | 키 없으면 `blocked_no_key`, 분석 '완료' 아님, 비용 0, 상태 API real_ai_ready=false |
| test_mock_analysis_context_safety_and_dedupe | 결과 12항목·코드 위치가 저장소 경로, 데이터 태그, `.env`·`sk-…` 안 보냄, 같은 입력 재분석 안 함 |
| test_repo_reader_excludes_secrets | 비밀 파일 제외·비밀 줄 가림·스택 경로 변환 |
| test_budget_blocks_ai_but_collection_continues | 비용 상한 → AI 막힘, 수집 202 |
| test_cost_calc | 단가 계산 |
| test_fix_branch_tests_and_approval | guardian/fix 브랜치, 원본 main·파일 그대로, 재현 주소 수정 전 FAIL→후 PASS, N/A·BLOCKED 정직 표시, 보고서, 커밋 묶은 승인 요청 |
| test_refix_after_broken_then_pass | 1차 수정이 회귀 → 재수정 → 통과 |
| test_repeated_failure_stops | 같은 실패 반복 → 멈춤, 승인 요청 없음 |
| test_special_risk_separated | 규칙 위반 수정안 거절, 보호 경로·금지 패턴 감지 |
| test_approval_commit_binding_and_deploy_queue | 상세 창구(서명만), 다른 커밋 409, 재확인 없음 422, 승인 → 배포 대기 1 |
| test_deploy_agent_api | 에이전트 서명·대상 묶기·**다른 초에 다시 만든 묶음 해시 같음**·보고 → 배포됨·deploy.result |
| test_approval_invalidated_when_code_changes | 요청 뒤 커밋 바뀜 → 409·invalidated |
| test_rework_and_viewer_limits | viewer 분석·수정 403, 관리자 API 에 승인 없음 |

---

# PHASE 3 — 오류 수집·모니터링

## P3-1. 결과 요약

| 묶음 | 결과 |
|---|---|
| Guardian 백엔드 자동 시험 (`backend/tests`, 실제 PostgreSQL 18 + fakeredis + 실제 Celery worker) | **51개 모두 성공** (2단계 35 + 수집 15 + 큐 경로 1) |
| Python SDK 자동 시험 (`sdk/python/tests`, 준비해와 같은 FastAPI 0.115 · Python 3.11) | **18개 모두 성공** |
| 브라우저 SDK 자동 시험 (`node --test sdk/js`) | **3개 모두 성공** |
| 관리자 화면 타입 검사·빌드 | 성공 |
| 마이그레이션 왕복·`alembic check` | 성공 |
| Python SDK 3.10 문법(`ast feature_version=(3,10)`) | 성공 |
| 요청한 시험 16개 (아래 P3-2) | **성공 15 · 부분 성공 1 · 실패 0 · 미실행 0** |

## P3-2. 요청한 시험 16개

| # | 시험 | 결과 | 어떻게 (근거) |
|---|---|---|---|
| 1 | 프론트 JS 오류 수집 | **성공** | 시험 사본 화면(빌드본)에서 실제로 오류를 냄 → Guardian `js_error`(low), 메시지의 이메일 `[이메일]`, 브라우저 `Chrome 156 · Windows 10/11`, 릴리스 `web-testbed-1`. 자동: JS 시험 `오류 잡기·합치기·상한` |
| 2 | React 렌더링 오류 | **성공** | `?guardian_test=render`(시험 사본 전용) → `render_error`(high, boundary=root). 화면은 지금처럼 빈 화면 → 8초 뒤 `render_blank`(high)도 기록 |
| 3 | 백엔드 Python 예외 | **성공** | 시험 사본 `KeyError`·`ZeroDivisionError`·백그라운드 작업 예외 → 큐 → worker → 저장. 응답 500 은 SDK 없을 때와 같음. 자동: `test_backend_exception_captured_response_unchanged`, `test_background_task_failure` |
| 4 | HTTP 500 | **성공** | `HTTPException(500)` → `http_error` 묶음 `HTTP GET /api/_testbed/raise/{kind} 500` |
| 5 | API 요청 실패 | **성공** | 화면: 틀린 비밀번호 로그인 → `api_failure 401`(info). 서버: UDJ 계정 서버를 끄고 계정 확인 → `external_api`(medium) 3번, **준비해 응답은 그대로 200** |
| 6 | DB 연결 오류 | **성공** | 시험 사본 전용 PostgreSQL 을 끔 → DB 쓰는 요청 500(원래 동작), DB 안 쓰는 요청 200, `db_error`(critical) 2묶음(요청 중 실패·1분 DB 확인), 서비스 상태 '주의 · DB 확인 실패'. 다시 켜자 정상 |
| 7 | 서버 상태 수집 | **부분 성공** | 1분 상태 보고·요청 수·p50/p95·DB 확인·디스크·SDK 내부 통계 → 화면 표시 ✅. **Linux CPU·메모리·RSS 는 가짜 /proc 파일로 계산만 확인**(이 PC 는 Windows → '수집 불가 + 이유'로 정직하게 표시). 운영 Linux 실측 미실행 |
| 8 | 동일 오류 그룹화 | **성공** | 줄 번호·숫자만 다른 KeyError 2건 → 1묶음, `/api/x/77`·`/api/x/78` 503 → 1묶음. 시험 사본: 같은 KeyError 520번 → 묶음 횟수 정확히 +520 |
| 9 | 서로 다른 오류 분리 | **성공** | `KeyError 'grp_a'`·`'grp_b'` → 2묶음, 화면·서버 같은 메시지 → 출처로 분리 |
| 10 | 개인정보 마스킹 | **성공** | 공통 시험 자료 19건+경로 4건을 서버·Python·JS 가 모두 통과. 저장된 DB 값에 이메일·전화·주민번호·비밀번호·IP 없음(`test_masking_before_store`). 시험 사본 실측 `[이메일] [전화번호]` |
| 11 | 인증 안 된 요청 차단 | **성공** | 키 없음·틀린 서명·없는 키·오래된 시각 401, nonce 재사용 409, 관리자 JWT 401, 지운 키 401 |
| 12 | 비정상 요청 빈도 차단 | **성공** | 인증 실패 20번 → 그 IP 10분 429(맞는 키도), 서비스 분당 이벤트 상한 429 + Retry-After 60, 브라우저 창구 IP 분당 상한 429 |
| 13 | 중앙 서버 연결 끊김 | **성공** | Guardian 을 끈 동안 오류 30번 → 준비해 응답 정상(일반 요청 p50 1.42 ms), 오류는 디스크에 임시 저장(파일 권한 600 은 Linux 에서만 의미) |
| 14 | 연결 복구 후 재전송 | **성공** | Guardian 을 다시 켜고 약 20초 안에 임시 저장분이 모두 전송(묶음 횟수 1→16 ×2), 임시 저장 폴더 비움. 자동: 같은 event_id 로 다시 보냄 확인 |
| 15 | 서비스 성능 영향 측정 | **성공** | MONITORING_PERFORMANCE_REPORT.md — 일반 요청 +0.06 ms, DB 요청 +0.5 ms, 예외 1건 요청 안 비용 0.1 ms, 메모리 +0~2 MB, Guardian 멈춤 때도 같음 |
| 16 | 운영실 Mock 연동 | **성공** | 핵심 경로 오류(high) → `error.detected`(severity·level·스택 없음) → Mock 수신, low 는 알리지 않음, 1시간 안 같은 묶음 다시 안 알림. 헬스체크 연속 실패 → critical |

## P3-3. 자동 시험 목록

### Guardian `backend/tests/test_ingest.py` (15)
| 시험 | 확인 |
|---|---|
| test_unauthenticated_rejected | 키 없음·틀린 서명·없는 키·오래된 시각 401, nonce 재사용 409, JWT 401 |
| test_key_binds_service_and_isolation | 키가 서비스를 정함, viewer 는 맡은 서비스의 오류·상태만 |
| test_grouping_same_and_different | 같은 오류 묶기, 다른 원인 분리, 경로 숫자 {id} |
| test_frontend_vs_backend_distinct | 화면 오류 출처·심각도·브라우저/OS |
| test_masking_before_store | DB 에 개인정보 없음, 경로 정규화, 의심 → AI 제외 |
| test_privacy_vectors_server | 공통 가림 시험 자료 |
| test_dedupe_partial_reject_and_limits | 중복 event_id, 잘못된 건만 거절, 칸 길이, 413·422·415 |
| test_severity_rules_and_admin_override | 5단계 규칙, 관리자 변경 유지, 해결→재발 시 다시 열림, viewer 변경 403 |
| test_rate_abuse_blocked | IP 차단, 서비스 분당 상한 |
| test_storage_cap_keeps_counts | 저장 상한(3건 저장)에도 횟수 16·추이·오늘 건수 정확 |
| test_status_report_and_states | 상태 보고 → 정상·주의(DB 실패)·장애(보고 끊김), health·resources 창구, 값 범위 422 |
| test_ops_room_mock_notification | 알림 기준·본문·Mock 전달·1시간 제한 |
| test_probe_marks_down | Guardian 헬스체크 2번 실패 → 장애 + critical |
| test_ingest_switch_and_cleanup | 수집 끄기 503, 설정 값 검사, 보관 기간 정리 |
| test_ingest_key_issue_rules | 미등록 환경 409, 비밀값 재노출 없음, 지운 키 즉시 401 |

### Guardian `backend/tests/test_worker.py` (+1)
| test_ingest_through_queue | queue 모드: API 는 바로 202, 실제 Celery worker 가 처리해 묶음 횟수 2 |

### Python SDK (18)
`test_sdk.py` 12: 공통 가림 자료, 보내기 전 가림, 설정 없으면 꺼짐(미들웨어 안 붙음), 이상한 입력에도 예외 없음, 합치기·분당 상한, 중앙 멈춤 → 디스크 → 복구 뒤 같은 event_id 재전송, 연결 거부 상태에서 capture 속도, 임시 저장 상한, 401 은 버림, 상태 보고·DB 실패 이벤트, /proc 계산, User-Agent 요약.
`test_asgi.py` 6: 실제 FastAPI 앱 — 예외·HTTP500·404·통계, 백그라운드 작업, 브라우저 창구(Origin 403·크기 413·허용 kind·UA·가림), 창구 IP 상한, DB 연결 실패(원래 예외 그대로 + db_error + DB 확인), 외부 API 실패(원래 예외 그대로 + 경로 틀·쿼리 가림).

### 브라우저 SDK (3)
공통 가림 자료 / 오류 잡기·합치기·상한·503 때 localStorage 저장 후 재전송 / SDK 안 오류가 밖으로 안 나감.

## P3-4. 화면 확인 (CSP 를 건 미리 보기 + 실제 API)
- 현황(서비스 '주의'·심각도별 미해결·서비스별 현황), 서비스 상세(상태 이유·마지막 보고·헬스체크·수집 불가 항목), 오류 상세(심각도·fingerprint·릴리스·추이·관련 요청·스택), '해결' 버튼 → 상태·처리한 사람 표시, 설정의 알림 기준 고르기.
- 375px 에서 현황·서비스 목록·서비스 상세·오류 목록·오류 상세 가로 넘침 없음.

## P3-5. 시험 중 발견해 고친 문제

| # | 문제 | 고침 |
|---|---|---|
| 1 | SDK 의 requests 연동이 처음 client 에 묶임 | 현재 client 를 따라가게 |
| 2 | 예외 요청이 SDK 로 +19 ms | 가림을 보내는 스레드로 → 요청 안 0.1 ms |
| 3 | 같은 오류 폭주 때 횟수가 적게 잡힘(분당 상한이 합친 것까지 셈) | 새 오류만 세게 → 520/520 |
| 4 | 401 표시 문구 | '인증 실패·만료(401)' |
| 5 | (시험 도구) Git Bash 가 `/api/...` 인자를 Windows 경로로 바꿔 요청 실패 | `MSYS_NO_PATHCONV=1` |
| 6 | (시험 도구) Windows 에서 `celery worker -B` 불가, `os.execve` 로 띄운 시험 사본이 가끔 바로 끝남 | worker·beat 따로, 시험 사본은 직접 실행(아래) |

```bash
# 시험 사본 직접 실행(Git Bash): .local/testbed/readyhae-backend 에서
set -a; . ../testbed.env; set +a
PYTHONUTF8=1 ENV=development DATABASE_URL="postgresql://readyhae:$(cat ../pg-password.txt)@127.0.0.1:56432/readyhae_testbed" \
 SECRET_KEY=readyhae-testbed-only-secret-key-000000000000 PARTNER_SECRET=readyhae-dev-partner-secret \
 UDJ_API_BASE=http://127.0.0.1:8011 GUARDIAN_TESTBED=1 ../.venv/Scripts/python -m uvicorn app.main:app --port 8401
```

## P3-6. 확인하지 못한 것 [미검증]
- Linux 실제 자원 값, gunicorn 여러 worker·fork, Docker·실제 Redis 7·PostgreSQL 16(2단계와 같음), 운영실 실제 알림, 준비해 자체 시험 묶음을 SDK 붙인 사본에서 실행, Flutter 앱, 동시 부하, 휴대폰 실기기.

## P3-7. 다시 돌리는 법
```powershell
cd uds-ai-guardian\backend; $env:PYTHONUTF8=1; .venv\Scripts\python -m pytest -q                   # 51
cd ..; .local\testbed\.venv\Scripts\python -m pytest sdk\python\tests -q                          # 18 (FastAPI 0.115 venv)
node --test sdk\js\guardian-browser.test.mjs                                                       # 3
```

---

# PHASE 2 — 중앙 관리 시스템 (2026-12-01)

- 시험일: 2026-12-01 (KST)
- 장소: 개발 PC(Windows 11) — **운영 서버·운영 DB 는 쓰지 않았다**
- 결과 요약: **백엔드 자동 시험 35개 모두 통과**(2026-12-01 운영실 읽기 창구 시험 1개 추가 — 처음 34), 프론트 타입 검사·빌드 통과, 브라우저 화면 확인 통과. 확인하지 못한 항목은 §5 에 따로 적었다.

## 1. 시험 환경 (실제 운영과 다른 점 포함)

| 구성 | 시험에 쓴 것 | 운영 구성(deploy) | 차이 |
|---|---|---|---|
| Python | 3.13.15 (venv) | 3.12 (컨테이너) | 요구사항 3.12+ 안 |
| PostgreSQL | **실제 PostgreSQL 18.6** (pip `pixeltable-pgserver` 바이너리, 127.0.0.1:55432, DB `guardian`·`guardian_test`) | postgres:16 | 이 PC 에 PostgreSQL·Docker 가 없어서. 표준 SQL·`gen_random_uuid()`·plpgsql 만 써서 16 과 호환 |
| Redis | **fakeredis 2.41 TCP 서버**(+ Lua) 127.0.0.1:56379 | redis:7 | Windows 용 Redis 서버가 없어서. Redis 프로토콜 흉내 — pub/sub 은 다른 연결로 전달되지 않음(§4) |
| Celery | 5.7.0, **별도 worker 프로세스**(`--pool=solo`) | 5.7 worker + beat | Windows 라 solo 풀 |
| 프론트 | Node 24.21 / Vite 8.4 / React 19.3 / TS 5.9 / Tailwind 4.3 | node:22 빌드 → nginx 1.27 | |
| 브라우저 | Claude 앱 내장 브라우저(Chromium), `vite preview` + 운영과 같은 CSP | nginx + 같은 CSP | |

준비 명령: `scripts/local_stack.py pg-start` · `redis` · 시험은 `pytest`(시작할 때 `guardian_test` 를 `downgrade base → upgrade head` 로 새로 만듦, Redis DB 1 비움)

## 2. 요청 항목별 결과

| 요청 시험 항목 | 결과 | 근거 |
|---|---|---|
| Backend 실행 | ✅ | uvicorn 127.0.0.1:8710 기동, 화면에서 모든 API 호출 성공 |
| Frontend 빌드 | ✅ | `tsc -b && vite build` 오류 0 — JS 275 KB(gzip 83 KB), CSS 16 KB |
| DB 연결 | ✅ | `test_system_status`: PostgreSQL 버전·지연 시간. 마이그레이션 왕복(up→down→up), `alembic check` 차이 없음 |
| Redis 연결 | ✅ (fakeredis) | `test_system_status` redis ok, 횟수 제한·nonce 저장 시험 |
| 로그인 | ✅ | 성공·실패 메시지 동일·5회 잠금·refresh 회전·탈취 감지·로그아웃·첫 로그인 비밀번호 변경 |
| 권한 검증 | ✅ | 역할 4개, 서비스별 read/manage, 못 보는 서비스 404, admin 의 계정·설정 변경 403 |
| 서비스 CRUD | ✅ | 등록·목록·상세·수정·소프트 삭제·키 재사용·자격 증명 암호화/교체/삭제 |
| API 응답 | ✅ | 형식 검증(모르는 칸 422), 보안 머리글, 413·415, CORS 없음 |
| 오류 데이터 조회 | ✅ | 목록·필터·검색·상세·통계·서비스별 분리(시험 데이터를 DB 에 직접 넣음 — 수집은 PHASE 3) |
| 관리자 화면 반응형 | ✅ | 375·768·데스크톱에서 6개 화면 가로 넘침 0(§3) |
| 운영실 연동 Mock 시험 | ✅ | Mock adapter·HTTP adapter ↔ 모의 운영실(서명·멱등·거절)·승인 결과 수신·오류 상세 조회 |

## 3. 자동 시험 35개 (`pytest -v`, 21초)

### 인증·보안 (`tests/test_auth.py`, 12개) — 모두 통과
| 시험 | 확인 내용 |
|---|---|
| test_health_public | `/api/health` 는 인증 없이 `{"status":"ok"}` 만 |
| test_protected_needs_login | 보호된 5개 경로 토큰 없음·잘못된 JWT → 401 |
| test_login_me_and_generic_failure | owner 권한·서비스 범위, 틀린 비밀번호와 없는 계정의 메시지가 같음 |
| test_login_rejects_unknown_fields | 모르는 칸(`role`) 422, 응답에 입력값 없음 |
| test_lock_after_failures | 5번 실패 → 맞는 비밀번호도 거절, 감사 로그 `auth.lock`·`auth.login failure` |
| test_refresh_rotation_csrf_and_reuse_detection | 쿠키 HttpOnly·SameSite, CSRF 없으면 403, 다른 Origin 403, 회전, 옛 토큰 재사용 → 모든 세션·access 무효 |
| test_logout_revokes_refresh | 로그아웃 뒤 refresh 401 |
| test_must_change_password_flow | 첫 로그인 계정은 다른 API 403, 약한 비밀번호 422, 바꾼 뒤 옛 토큰 401·새 토큰 200 |
| test_password_is_hashed_with_argon2 | 모든 해시가 `$argon2id$`, 평문 없음 |
| test_rate_limiter_blocks | 제한 초과 시 RateLimited |
| test_allowed_origins_parsed_from_csv | 쉼표 목록 환경 변수 → 허용 출처 |
| test_cli_rejects_bad_email_and_weak_password | 초기 관리자 CLI: `.local` 이메일·짧은 비밀번호 거절 |

### 서비스·계정·설정·감사 (`tests/test_services.py`, 8개) — 모두 통과
| 시험 | 확인 내용 |
|---|---|
| test_crud_and_validation | 등록(환경 포함)·중복 409·잘못된 키·모르는 칸·`javascript:` 주소 422, 목록·상세·수정, 빈 수정 422, 없는 id 404, 검색어 `' OR 1=1 --%_` → 0건 |
| test_delete_is_soft_and_frees_key | 삭제 뒤 404, 같은 키 다시 등록, DB 에는 deleted_at 으로 남음 |
| test_credentials_encrypted_and_masked | 응답에 끝 4자리만, DB 원문에 평문 없음, 복호화 일치, 감사 로그에 값 없음, 교체·삭제 |
| test_rbac_and_service_isolation | viewer 는 맡은 서비스만·다른 서비스 404·등록/수정 403, operator manage 는 수정 가능·read 는 403, 삭제·자격 증명 403, 계정·설정·감사 화면 403 |
| test_admin_cannot_manage_users_or_settings | admin: 계정 보기 200, 만들기·설정 변경 403 |
| test_users_api | 약한 임시 비밀번호 422, 이메일 소문자화·첫 로그인 강제, 중복 409, 역할 변경·끄기, 자기 강등 409, 역할 순서 |
| test_settings | 잠긴 설정 409, 형식 오류 422, 없는 키 404, 범위 밖 422, 정상 변경 |
| test_audit_log_is_append_only | 앞부분 필터, **UPDATE·DELETE 가 DB 에서 거절** |

### 오류·시스템 (`tests/test_errors_system.py`, 5개) — 모두 통과
| 시험 | 확인 내용 |
|---|---|
| test_errors_list_detail_filters | 상태·등급·검색 필터, 잘못된 상태 422, 상세 이벤트 3건(가림 표시) |
| test_errors_isolated_per_service | 맡은 서비스 오류만, 다른 서비스 상세 404, service_id 로 우회 불가, 통계도 분리 |
| test_statistics | 묶음·열림·등급별·기간 발생 수·일별 7칸 합계, days=0 422 |
| test_system_status | DB·Redis ok, 운영실 mock, 기능 단계 표시 |
| test_security_headers_and_limits | 보안 머리글 5종, no-store, 1 MB 초과 413, gzip 415, 모르는 Origin 에 CORS 머리글 없음 |

### 운영실 연동 (`tests/test_opsroom.py`, 7개) — 모두 통과
| 시험 | 확인 내용 |
|---|---|
| test_test_event_via_mock | 시험 이벤트 → notifications → Mock 수신, 계약 형식, 상태 화면 '보냄' |
| test_retry_then_fail | 재시도 가능한 실패 5번 → failed |
| test_emergency_stop_and_toggle_skip | 긴급 정지·전송 끄기 → skipped, Mock 에 안 감 |
| test_http_adapter_against_mock_ops_room | **실제 HTTP 형식**으로 승인 요청·AI 작업 상태·배포 결과 전달, 같은 event_id 재전송 멱등, 틀린 토큰·서명 거절(재시도 안 함), 계약 위반은 보내기 전 차단, 연결 실패는 재시도 대상 |
| test_inbound_approval_result | 승인 결과 반영, 같은 nonce 409, 같은 결과 재전송 200(멱등), 반대 결정 409 |
| test_inbound_rejections | 틀린 토큰·서명·오래된 시각·본문 변조 401, 재확인 없음 422, 모르는 칸 422, 없는 요청 404, 만료 410(expired 로 바뀜), 거절도 감사 로그 |
| test_inbound_error_detail | 서명된 요청으로 가림된 상세 조회, context 미포함, 서명 없음·관리자 JWT 401 |
| test_errors_client_against_mock_ops_room | (12-01 추가) 운영실 읽기 전용 오류 창구 클라이언트: query 포함 서명, cursor 페이지 넘김, sample 빼기, 상세, 404·401 은 재시도 안 함, `../admin` 같은 ID 는 보내기 전 거절, 계약 밖 값은 형식 오류 |

### 작업 처리기 (`tests/test_worker.py`, 2개) — 모두 통과
| 시험 | 확인 내용 |
|---|---|
| test_worker_heartbeat_in_status | **실제 Celery worker 프로세스**를 띄워 하트비트 → 상태 API `worker.ok` |
| test_notification_delivered_by_worker | API 가 큐에 넣은 알림을 worker 가 처리해 DB 상태 `sent` |

### 운영실 쪽 읽기 창구 (`clwork/ops/backend/tests/test_guardian.py`, 7개, 2026-12-01) — 모두 통과
운영실 전체 시험 26개(기존 19 + 7) 통과. 운영 서버 A 의 Python 3.10.12 로 문법 확인(FastAPI 0.162).

| 시험 | 확인 내용 |
|---|---|
| test_off_without_config | 설정이 없거나 토큰이 짧으면 404(창구가 없는 것처럼) |
| test_auth_rejections | 토큰·서명·오래된 시각·짧은 nonce 401, nonce 재사용 409, 서명과 다른 query 401 |
| test_ip_allowlist | 허용 밖 IP 403, 허용 IP 200 |
| test_list_scope_mask_and_readonly | 허용 플랫폼만, 14일 기본 범위, 이메일·전화·주민번호·`token=` 가림, `sample=0`, **운영실 errors 표가 그대로인지** |
| test_cursor_paging | 같은 시각 오류도 sig 로 이어 받기, 다시 난 오류는 다시 나옴, 잘못된 cursor 422 |
| test_detail | 상세·72시간 횟수, 허용 밖 플랫폼·없는 오류 404 |
| test_signature_matches_guardian_side | 서명 문자열 규칙이 Guardian 과 같음 |

**상호 운용 확인(1회, 메모리 안)**: Guardian `OpsErrorsClient` → 실제 운영실 앱(`ops/backend/app/main.py`)에 붙여 오류 5건을 2건씩 페이지로 모두 받음, udj 는 섞이지 않음, 표본의 이메일·전화번호 가림, 허용 밖 플랫폼 상세 404, 틀린 서명 401.

## 4. 브라우저 화면 확인 (`vite preview` + 운영과 같은 CSP, 백엔드 실제 연결)

| 확인 | 결과 |
|---|---|
| 로그인 → 현황 | 실제 API 값(DB 18.6·Redis·worker·Mock·긴급 정지) 표시 |
| worker 를 끈 상태 | '작업 처리기 멈춤' 으로 정확히 표시(가짜 '정상' 없음) |
| 새로고침 | refresh 쿠키로 로그인 유지 |
| 서비스 등록 → 상세 | 준비해(시범) 등록, 환경·자격 증명·연동 시험 버튼 |
| 시험 이벤트 | worker 처리 → 설정 화면 '보냄', 감사 로그 3건(로그인·등록·시험) |
| 오류 화면 | 수집 전이라 "아직 수집된 오류가 없습니다 … 3단계에서 연결" — 더미 데이터 없음 |
| 준비 중 표시 | 현황 '다음 단계 기능' 3개, 설정의 AI 분석·자동 배포는 '준비 중'으로 잠김 |
| 반응형 | 375×812·768×1024·데스크톱에서 현황·서비스·서비스 상세·오류·관리자·설정 6개 화면 `scrollWidth == clientWidth`(가로 넘침 0) |
| CSP | 콘솔에 CSP 위반 0건 |

## 5. 시험 중 발견해 고친 문제 (숨기지 않음)

| # | 문제 | 원인 | 조치 |
|---|---|---|---|
| 1 | 서비스 수정 응답 500 | 커밋 뒤 `updated_at` 을 비동기 세션 밖에서 읽음 | 응답 전에 refresh |
| 2 | Celery 시험 멈춤 | fakeredis 에 Lua(EVALSHA)가 없음 | `fakeredis[lua]` |
| 3 | worker 상태 확인이 항상 실패 | Celery `control.ping`·결과 조회는 Redis pub/sub 를 쓰는데 fakeredis TCP 서버는 다른 연결로 메시지를 전달하지 않음 | 상태 확인을 **worker 하트비트 키**로 바꿈(실제 Redis 에서도 더 가벼움). 작업 결과를 기다리는 코드는 없음(`task_ignore_result`) |
| 4 | `.local` 이메일로 만든 대표 계정이 로그인 불가 | 로그인은 EmailStr 로 검사하는데 CLI 는 검사하지 않음 | CLI 도 같은 검사 + 시험 |
| 5 | 새로고침하면 로그아웃됨(refresh 403) | Origin 검사가 요청 Host 기준이라 프록시 뒤에서 어긋남(운영 nginx 의 http/https 차이도 같은 문제) | 허용 출처를 설정값(`PUBLIC_BASE_URL` + `ALLOWED_ORIGINS`)으로 명시 + 시험 |
| 6 | 쉼표 목록 환경 변수를 읽지 못함 | pydantic-settings 가 목록을 JSON 으로만 읽음 | `NoDecode` + 시험 |
| 7 | 현황 타일 줄 어긋남, 검색 버튼 두 줄 | `.card + .card` 여백이 격자에도 걸림, 버튼 줄바꿈 | CSS 수정 |
| 8 | web nginx 의 CSP 가 일부 경로에서 빠질 뻔함 | location 에 add_header 가 있으면 server 머리글을 물려받지 않음 | 보안 머리글 include 파일로 모든 location 에 |

## 6. 확인하지 못한 항목 [미검증]

| 항목 | 이유 | 언제 |
|---|---|---|
| Docker 이미지 빌드·`docker compose up` | 이 PC 에 Docker 없음. compose 파일은 YAML 문법만 확인 | 서버 C 첫 배포 |
| 실제 Redis 7(비밀번호·AOF)·Celery 결과 백엔드·`control.ping` | fakeredis 한계 | 서버 C 첫 배포 |
| PostgreSQL 16 에서 마이그레이션 | 로컬은 18.6 | 서버 C 첫 배포(`migrate` 컨테이너 로그) |
| web 컨테이너 nginx 설정·보안 머리글 | nginx 없음(CSP 는 vite preview 로 같은 값 확인) | `curl -I` |
| 호스트 nginx 사이트 파일 예시 | 서버 없음 | 외부 공개 때 `nginx -t` |
| 실제 운영실과의 연결 | 운영실에 Guardian 창구가 없음(계약만 확정) | 운영실 작업 뒤 |
| Celery beat(대기 알림 60초 재전송) | 로컬에서 beat 를 띄우지 않음(작업 함수 자체는 sweep 로직만) | 배포 뒤 로그 |
| 부하·동시 접속 | 범위 밖 | 필요 시 |

## 7. 다시 돌리는 법

```powershell
cd uds-ai-guardian\backend
.venv\Scripts\python scripts\local_stack.py pg-start
Start-Process .venv\Scripts\python -ArgumentList "scripts\local_stack.py","redis"
$env:PYTHONUTF8=1; .venv\Scripts\python -m pytest -v
cd ..\frontend; npm run build
```
