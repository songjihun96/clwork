# ERROR_EVENT_SCHEMA — 오류 데이터 구조 (PHASE 3)

- 작성일: 2026-12-01 · 마이그레이션 `backend/alembic/versions/20261201_0002_phase3_collection.py`
- 2단계 표 전체는 DATABASE_SCHEMA.md. 여기는 3단계에서 바뀌거나 더한 것.
- 마이그레이션 확인: 올림 → 내림(0001) → 올림 왕복 성공, `alembic check` "No new upgrade operations detected".

## 1. 요청 항목 ↔ 실제 칸

| 요청 항목 | 저장 위치 | 비고 |
|---|---|---|
| event_id | `error_events.event_id` (UUID, **고유**) | SDK 가 만든 값. 다시 보내도 한 번만(Redis 2일 + DB 고유 색인) |
| service_id | `error_events.service_id` | **수집 키가 정함**(본문 값 아님) |
| environment | `error_events.environment_id` → service_environments | 키 이름의 환경 |
| error_type | `error_events.error_type` / `error_groups.exception_type` | 이름은 2단계 칸을 그대로 둠 |
| error_message | `error_events.message` | 가림 뒤, 2,000자 |
| error_fingerprint | `error_events.fingerprint`, `error_groups.fingerprint` | §3 |
| error_location | `error_events.location` | `파일:줄 in 함수`(서비스 코드 쪽 마지막 프레임) |
| request_method / request_path | `error_events.request_method`, `request_path` | 경로는 **틀만**(`/api/x/{id}`), 쿼리·해시 없음 |
| http_status | `error_events.http_status` | |
| occurred_at / received_at | `error_events.occurred_at`, `received_at`(DB 기본값 now) | |
| severity | `error_events.severity`, `error_groups.severity` | 5단계, §4 |
| occurrence_count | 이벤트: `occurrence_count`(SDK 가 짧은 시간 안에 합친 수) / 묶음: `event_count`(전체) / 시간별: `error_counts` | |
| release_version | `error_events.release`, `error_groups.last_release` | |
| browser_information / operating_system | `error_events.browser`, `os` | 종류·주 버전만("Chrome 131", "iOS 17") |
| processing_time | `error_events.processing_ms` | |
| additional_metadata | `error_events.context`(JSONB) | 허용한 키만(page, boundary, component, resource …), 값은 가림 |
| (추가) source | `error_events.source`, `error_groups.source` | backend / frontend / ops_room / monitor — **프론트·백엔드 구분** |
| (추가) kind | `error_events.kind`, `error_groups.kind` | exception, js_error … (ERROR_COLLECTION_API §3) |
| (추가) pii_suspect / ai_eligible | `error_events` | 가림 뒤에도 의심 → AI 분석 대상에서 뺌(§5) |
| (추가) instance_id | `error_events.instance_id` → service_instances | 어느 프로세스에서 났는지 |

## 2. 바뀐·새 표

### error_groups (바뀜)
| 칸 | 내용 |
|---|---|
| `level` → **`severity`** | critical/high/medium/low/info. 옮길 때 critical→critical, error→medium, warning→low |
| severity_source / severity_reason | `rule` 또는 `admin`(관리자가 바꾸면 규칙이 덮지 않음) / 판정 이유 |
| status_changed_at / status_changed_by_id | 처리 상태를 바꾼 시각·사람(자동으로 다시 열리면 사람 없음) |
| stored_count | 실제 저장한 이벤트 수(event_count 와 다르면 저장 상한이 걸린 것) |
| last_release, last_notified_at, kind | |
| 색인 | `(service_id, last_seen_at)`, `(status)`, **`(severity)`** 추가 |

### error_events (칸 추가) — §1 표

### service_instances (새)
- SDK 가 붙은 프로세스 하나(gunicorn worker 마다). `(service_id, instance_key)` 고유. instance_key 는 SDK 가 만든 무작위 값(호스트명·PID 원문 아님).
- last_report_at, last_status(최근 보고 요약 JSONB), sdk, release, host_label, started_at.

### metric_samples (새)
- 1분 단위: requests, errors_4xx/5xx, p50/p95/max_ms, cpu/mem/disk_percent, proc_rss_mb, db_ok, db_latency_ms, extra(수집 불가 사유·느린 경로·SDK 내부 통계). 색인 `(service_id, recorded_at)`.

### health_checks (새)
- source `sdk`(서비스가 스스로) / `probe`(Guardian 이 바깥에서), name, ok, status_code, latency_ms, detail(가림). 색인 `(service_id, checked_at)`.

### error_counts (새)
- 묶음별 **시간 단위 발생 횟수** `(group_id, bucket)` 고유. 이벤트를 다 저장하지 않아도 오늘 건수·추이가 정확하다.

### service_credentials
- kind 에 `ingest_key` 추가(CHECK 제약 교체).

### system_settings (허용 키 추가)
| 키 | 기본 | 뜻 |
|---|---|---|
| metric_retention_days | 14 | 상태·자원·헬스체크 보관 일수 |
| ingest_enabled | true | 끄면 수집 API 503 |
| probe_enabled | true | Guardian 헬스체크 확인 |
| error_notify_min_severity | high | 운영실 알림 기준 |
| (기존) error_retention_days | 90 | 이제 실제로 적용(매일 정리) |

## 3. 묶기(fingerprint) 규칙 — `backend/app/collect/fingerprint.py`

SHA-256(앞 40자) of:

| 경우 | 재료 |
|---|---|
| `fingerprint_hint` 가 있으면 | 서비스 · 출처 · hint (SDK 가 정한 묶음 — DB 끊김 등) |
| http_error, api_failure, external_api, timeout | 서비스 · 출처 · 종류 · 메서드 · **경로 틀** · 상태 코드 · 오류 유형 (외부 API 는 + 상대 주소) |
| 그 밖(예외·화면 오류) | 서비스 · 출처 · 종류 · 오류 유형 · **정규화 메시지** · 서비스 코드 쪽 스택 상위 프레임(파일·함수, 줄 번호 없음) — 프레임이 없으면 위치·경로 |

- 정규화: UUID·16진수·숫자 → 자리표, 긴(25자 넘는)·공백 있는 따옴표 문자열 → `'<str>'`. 짧은 식별자(`'school_id'`)는 남긴다.
- 라이브러리 프레임(site-packages, 표준 라이브러리, starlette/fastapi/uvicorn, SDK)은 뺀다.
- 브라우저: 축약된 함수 이름(1~2글자)·라이브러리 프레임은 쓰지 않고 메시지·화면 경로로 묶는다. 파일 이름의 빌드 해시는 뗀다.
- 시험으로 확인: 줄 번호·숫자만 다른 같은 오류 → 한 묶음 / `KeyError 'grp_a'` 와 `'grp_b'` → 두 묶음 / `/api/x/77`·`/api/x/78` 503 → 한 묶음.

## 4. 심각도 규칙 — `backend/app/collect/severity.py` (위에서부터 첫 규칙)

| 심각도 | 규칙 |
|---|---|
| CRITICAL | DB 연결 실패(db_error), 서비스 멈춤·헬스체크 연속 실패(service_down), 시작 실패 |
| HIGH | 화면 전체 렌더링 실패(ErrorBoundary root), 화면 파일 로딩 실패·빈 화면, **핵심 경로**(`/api/auth`, `/login`, `/api/license`, `/license`, `/pay`, `/api/apply`, `/apply` — 설정 `GUARDIAN_HIGH_SEVERITY_PATHS`)의 예외·5xx |
| MEDIUM | 그 밖의 처리 안 된 예외·5xx, 백그라운드 작업 실패, 오류 로그, 외부 API 실패, 처리 시간 초과, 화면 일부 렌더링 오류, API 요청 5xx·연결 실패 |
| LOW | 브라우저 JS 오류·Promise 오류, API 400·403·404, 느린 DB |
| INFO | 401(인증 실패·만료), message |

- 같은 묶음에 더 높은 심각도 이벤트가 오면 올린다(규칙일 때만). 관리자가 정한 값은 그대로.

## 5. 저장·보관·삭제

| 항목 | 규칙 |
|---|---|
| 저장 상한 | 같은 묶음 **시간당 30건**, 묶음당 1,000건, 서비스당 **하루 20,000건**까지 이벤트를 저장. 넘으면 횟수(`event_count`, `error_counts`)만 올림 |
| 회귀 | 해결(resolved)한 묶음에 같은 오류가 오면 다시 열고 알림. 무시(muted)는 그대로 |
| 자동 정리 | 매일 04:40(KST) Celery: `error_retention_days`(기본 90) 지난 이벤트·시간별 횟수, 이벤트 없는 오래된 묶음, `metric_retention_days`(기본 14) 지난 자원·헬스체크, 30일 넘게 보고 없는 인스턴스 |
| AI 대상 | `ai_eligible = (가림 완료) AND NOT pii_suspect AND severity != info`. PHASE 4 는 이 칸이 참인 이벤트만 읽어야 한다(아직 AI 기능 없음) |
