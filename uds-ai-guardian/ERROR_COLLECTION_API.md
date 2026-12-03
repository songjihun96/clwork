# ERROR_COLLECTION_API — 오류·상태 수집 API (PHASE 3)

- 작성일: 2026-12-01 · 코드: `backend/app/routers/ingest.py`, `collect/*`, `routers/errors.py`, `routers/monitoring.py`
- 2단계 API(인증·서비스·오류 읽기·관리자)는 API_SPECIFICATION.md. 이 문서는 3단계에서 더하거나 바뀐 것만.
- 표기: ✅ 구현·시험 · ⚠️ 구현했으나 일부만 확인 · ❌ 없음

## 1. 두 종류의 호출자

| 호출자 | 인증 | 경로 |
|---|---|---|
| 서비스 서버의 SDK | **서비스별 수집 키 + HMAC 서명**(사람 로그인·JWT 로는 못 씀) | `/api/ingest/v1/*` |
| 관리자 화면 | 2단계 JWT + RBAC + 서비스별 권한 | `/api/errors*`, `/api/monitoring/*`, `/api/services/{id}/ingest-keys` |

브라우저는 Guardian 을 직접 부르지 않는다. 브라우저 → 같은 주소의 서비스 서버(`/api/_guardian/client-errors`, SDK 가 만든 창구) → 서비스 서버 SDK 가 수집 키로 Guardian 에 보낸다(키가 화면에 없음).

## 2. 수집 API 공통

| 항목 | 값 |
|---|---|
| 머리글 | `X-Guardian-Key: <수집 키 id(UUID)>`, `X-Guardian-Timestamp: <유닉스 초>`, `X-Guardian-Nonce: <16~64자>`, `X-Guardian-Signature: hex(HMAC-SHA256(secret, ts\nnonce\nPOST\npath\nsha256(body)))` |
| 서비스·환경 결정 | **키가 정한다.** 본문에 서비스 이름을 넣지 않는다 → 다른 서비스 이름으로 넣을 수 없음. 키 이름 `ingest-<환경>-<짧은 id>` → 그 환경으로만 |
| 시각 | ±300초 밖이면 401 |
| nonce | 10분 안 재사용 409 |
| 본문 | JSON, 압축 금지(415), 256 KB 초과 413, 모르는 칸 422 |
| 횟수 제한 | IP 당 분당 600 · 키당 분당 120 요청 · **서비스당 분당 3,000 이벤트**(넘으면 429 + `Retry-After: 60`) |
| 인증 실패 | IP 당 10분에 20번 넘으면 그 IP 를 10분 막음(맞는 키여도 429) |
| 수집 끄기 | 설정 `ingest_enabled=false` → 503 + `Retry-After: 300`(SDK 는 임시 저장) |
| 처리 | 기본 `queue`: 검사·가림 뒤 Celery 에 넘기고 202. 큐가 안 되면 503 → SDK 가 다시 보냄. 시험은 `inline` |

| 응답 | SDK 처리 |
|---|---|
| 202 | 보냄 |
| 401·403·413·415·422 | 다시 보내도 같다 → 버림(횟수만 셈) |
| 409 | nonce 재사용 → 버림 |
| 429·5xx·연결 실패 | 디스크에 두었다가 쉬고(5초→최대 5분) 다시 |

## 3. `POST /api/ingest/v1/events` ✅

```json
{"sdk": "guardian-python/0.3.0", "instance_key": "Ab3dE...", "release": "readyhae-2026.12.01",
 "events": [{
   "event_id": "uuid", "occurred_at": "2026-12-01T03:12:00Z", "source": "backend", "kind": "exception",
   "error_type": "KeyError", "message": "'school_id'", "stacktrace": "Traceback ...", "location": "app/routes_student.py:120 in get_home",
   "request_method": "GET", "request_path": "/api/student/home", "http_status": 500, "processing_ms": 12,
   "occurrence_count": 3, "release": "", "browser": "", "os": "", "fingerprint_hint": "", "metadata": {}}]}
```

- `events` 1~100건. **잘못된 건만 거절**하고 나머지는 받는다 → 응답 `{"accepted": n, "rejected": [{"index", "reason"}], "result": null}`.
- `kind`: exception, http_error, api_failure, js_error, unhandled_rejection, render_error, page_load_failure, render_blank, db_error, db_slow, external_api, timeout, background_job, log_error, message, service_down, startup_failure
- 길이: error_type 120, message 2,000, stacktrace 8,000, location·request_path 300, release·browser·os 64, metadata 20개(키 `^[a-z][a-z0-9_]{0,39}$`, 값 200자).
- `request_path` 는 `/` 로 시작(쿼리는 서버가 다시 떼어 냄). 시각은 7일 전~5분 뒤.
- 받은 뒤: 서버 가림 → 큐 → 묶기·심각도·저장(ERROR_EVENT_SCHEMA.md).

## 4. `POST /api/ingest/v1/status` ✅ (SDK 가 1분마다, 프로세스마다)

```json
{"sdk": "...", "instance_key": "...", "release": "...", "host_label": "server-a", "started_at": "...", "recorded_at": "...",
 "window_seconds": 60,
 "requests": {"count": 120, "errors_4xx": 3, "errors_5xx": 0, "p50_ms": 8, "p95_ms": 40, "max_ms": 90, "slow": 0,
              "top_slow": [{"path": "/api/x/{id}", "ms": 900}]},
 "resources": {"cpu_percent": 12.5, "mem_percent": 40.1, "disk_percent": 73.0, "proc_rss_mb": 88.2, "load1": 0.1,
               "unavailable": ["cpu_percent: 이 운영체제(win32)에서는 읽지 않음"], "platform": "linux"},
 "db": {"ok": true, "latency_ms": 3, "error": ""},
 "health": [{"name": "process", "ok": true}, {"name": "db", "ok": true, "latency_ms": 3}],
 "sdk_stats": {"queued": 0, "dropped": 0, "buffered": 0, "send_failures": 0, "internal_errors": 0}}
```

- 값 범위 검사(예: cpu 0~100 밖이면 422). 읽지 못한 값은 `unavailable` 에 이유와 함께 → 화면에 "수집 불가"로 표시(만든 값 없음).

## 5. `POST /api/ingest/v1/health`, `POST /api/ingest/v1/resources` ✅

- 다른 수집기(예: 나중에 운영실 수집기)가 헬스체크 결과나 자원만 보낼 때. 형식은 `backend/app/collect/schemas.py` 의 `HealthReport`, `ResourceReport`.
- Guardian 자신도 1분마다 서비스 환경의 `health_url` 을 바깥에서 확인한다(`probe`, 설정 `probe_enabled`). 2번 연속 실패하면 서비스 상태 '장애' + critical 오류 묶음(`service_down`).

## 6. 수집 키 ✅

| 메서드·경로 | 권한 | 내용 |
|---|---|---|
| `POST /api/services/{id}/ingest-keys` `{environment}` | credentials:manage + 그 서비스 manage | 키 발급. 응답에 **비밀값이 이번 한 번만** 들어 있다. 저장은 Fernet 암호화, 이후 끝 4자리만 |
| `DELETE /api/services/{id}/credentials/{key_id}` | 같음 | 지우면 그 즉시(캐시까지) 못 씀 |
| | | 등록하지 않은 환경은 409. 감사 로그 `ingest_key.create` |

## 7. 조회 API (관리자 화면)

| 메서드·경로 | 권한 | 내용 |
|---|---|---|
| `GET /api/monitoring/overview` | services:read | 등록·정상·주의·장애·보고 없음 서비스 수, 오늘 오류 수(KST), 미해결 수, 심각도별 미해결 |
| `GET /api/monitoring/services` | services:read | 서비스별 상태·이유·마지막 보고·보고 중 프로세스·최근 자원·마지막 헬스체크·오늘 오류·최근 오류 |
| `GET /api/monitoring/services/{id}?hours=24` | services:read | 위 + 인스턴스 목록, 10분 단위 요청·5xx·p95·CPU·메모리·디스크·DB 시간, 헬스체크 20건 |
| `GET /api/errors` | errors:read | `service_id, status, severity, source, q, days, sort(last_seen/severity/count/first_seen), page, size` |
| `GET /api/errors/statistics?days=7` | errors:read | 상태·심각도·미해결 심각도·출처·서비스별, 오늘·기간·일별 발생(저장 상한과 무관한 정확한 횟수) |
| `GET /api/errors/trend?bucket=hour&span=48` | errors:read | 전체(또는 `service_id`) 발생 추이. hour 최대 168, day 최대 90 |
| `GET /api/errors/{id}` | errors:read | 묶음 상세 + fingerprint·환경·저장 수·처리한 사람 + 최근 이벤트 20건(가린 값) |
| `GET /api/errors/{id}/trend` | errors:read | 그 묶음의 발생 추이 |
| `PATCH /api/errors/{id}` `{status?, severity?, reason?}` | **errors:manage**(새 권한: owner·admin·operator) + 그 서비스 manage | 처리 상태(open/resolved/muted)·심각도 변경. 심각도를 바꾸면 `severity_source=admin` → 규칙이 다시 덮지 않음. 감사 로그 `error.update` |

- 볼 수 없는 서비스의 묶음은 목록·통계·추이에 나오지 않고, 상세는 404(2단계 규칙 그대로).

### 서비스 상태 판정
| 상태 | 조건 |
|---|---|
| 보고 없음(unknown) | SDK 보고도 헬스체크 기록도 없음 |
| 장애(down) | Guardian 헬스체크 2번 연속 실패, 또는 보고하던 프로세스가 모두 180초 넘게 조용함 |
| 주의(degraded) | 최근 보고에서 DB 확인 실패, 15분 안에 critical/high 미해결 오류, 5분 안 5xx |
| 정상(ok) | 그 밖 |

## 8. 운영실 알림 인터페이스 ✅ (Mock)

- 새 묶음·회귀(해결했던 오류가 다시 남)·critical 로 올라감 → 설정 `error_notify_min_severity`(기본 high) 이상이면 `error.detected` 를 notifications 에 넣고 Celery 로 전달(2단계 Adapter).
- 같은 묶음은 1시간에 한 번까지. 무시(muted)한 묶음은 알리지 않음. 긴급 정지·운영실 전송 끄기 설정을 따름.
- 본문: 계약 v1 그대로 + 선택 칸 `severity`, `source`, `regressed`(OPS_ROOM_API_CONTRACT.md §3). 스택·메시지 원문은 싣지 않는다(운영실이 필요하면 `errors/{id}` 로 다시 물음).
- 운영실에 받는 창구(`/api/event/ai`)가 아직 없어 **지금은 Mock 으로만 간다.** 운영실 쪽 API 를 새로 만들지 않았다.

## 9. 브라우저 창구(서비스 서버 쪽, SDK 가 만듦) ✅

`POST /api/_guardian/client-errors` (준비해 서버 안, 같은 출처)

| 방어 | 값 |
|---|---|
| Origin | 요청 Host 와 같거나 `GUARDIAN_ALLOWED_ORIGINS` 에 있어야(아니면 403) |
| 횟수 | IP 당 분당 30(메모리, IP 는 저장·전송 안 함) → 429 |
| 크기 | 32 KB(413), 한 번에 10건, 허용한 `kind` 6개만 |
| 담는 칸 | 허용 목록만 옮김. 브라우저·OS 는 서버가 User-Agent 에서 종류·주 버전만 뽑음 |
| 응답 | 항상 빈 204(내부 오류도) |
