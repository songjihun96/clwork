# API_SPECIFICATION — UDS AI Guardian 중앙 관리 API

- 작성일: 2026-12-01 (PHASE 2, 버전 0.2.0)
- 기본 주소: `/api` (관리자 화면과 같은 출처, nginx 가 묶음)
- 개발 환경에서만 OpenAPI 문서가 열린다: `/api/docs`, `/api/openapi.json` (운영 `GUARDIAN_ENV=production` 에서는 꺼짐)
- 운영실 연동 계약은 [OPS_ROOM_API_CONTRACT.md](OPS_ROOM_API_CONTRACT.md)

## 1. 공통

| 항목 | 내용 |
|---|---|
| 인증 | `Authorization: Bearer <access_token>`(JWT HS256, 15분). 쿠키로는 API 를 인증하지 않는다 |
| 갱신 | `POST /api/auth/refresh` — HttpOnly refresh 쿠키 + `X-CSRF-Token` 머리글 |
| 요청 검증 | 모든 본문은 Pydantic 모델, **모르는 칸은 422**(`extra=forbid`). 목록 매개변수도 형식·범위 검사 |
| 오류 응답 | `{"detail": "한국어 메시지"}`. 입력 검증 오류는 `{"detail": "입력값을 확인하세요", "errors": [{"loc": [...], "msg": "..."}]}` — **입력값 자체는 돌려주지 않는다** |
| 500 | `{"detail": "서버 오류", "request_id": "..."}` — 내부 정보 숨김 |
| 요청 ID | 모든 응답에 `X-Request-ID` |
| 크기 | 본문 1 MB 초과 413, 압축 본문 415 |
| 횟수 제한 | IP 당 분당 300(기본). 넘으면 429 + `Retry-After` |
| 페이지 | `?page=1&size=50` (size 최대 100) → `{"items": [...], "total": n, "page": 1, "size": 50}` |
| 권한 실패 | 로그인 없음·만료 401 / 권한 없음 403 / **볼 수 없는 서비스의 자료는 404**(존재 여부도 숨김) |
| 비밀번호를 바꿔야 하는 계정 | `/api/auth/*` 말고는 403 "비밀번호를 먼저 바꿔야 합니다" |

### 권한 코드와 역할

| 권한 | owner | admin | operator | viewer |
|---|---|---|---|---|
| system:read | ✔ | ✔ | ✔ | |
| services:read | ✔ | ✔ | ✔ | ✔ |
| services:create | ✔ | ✔ | | |
| services:update | ✔ | ✔ | ✔(manage 로 맡은 서비스) | |
| services:delete | ✔ | ✔ | | |
| credentials:manage | ✔ | ✔ | | |
| errors:read | ✔ | ✔ | ✔ | ✔ |
| users:read | ✔ | ✔ | | |
| users:manage | ✔ | | | |
| settings:read | ✔ | ✔ | | |
| settings:manage | ✔ | | | |
| audit:read | ✔ | ✔ | | |
| integrations:manage | ✔ | ✔ | | |
| 볼 수 있는 서비스 | 전부 | 전부 | 맡은 것만 | 맡은 것만 |

- 서비스 단위 동작은 **역할 권한 AND 서비스 접근 수준**을 둘 다 본다. 읽기는 `read` 이상, 수정·자격 증명·삭제는 `manage`.

## 2. 인증

### `POST /api/auth/login`
본문 `{"email": "a@b.kr", "password": "..."}`

- 200: `{"access_token", "token_type": "bearer", "expires_in": 900, "user": Me}` + 쿠키 `guardian_refresh`(HttpOnly, SameSite=Strict, Path=/api/auth, 7일), `guardian_csrf`(JS 가 읽음, SameSite=Strict)
- 401: "이메일 또는 비밀번호가 맞지 않거나, 잠시 잠긴 계정입니다" — 계정 없음·비밀번호 틀림·잠김·꺼짐을 구분하지 않음
- 429: IP 또는 계정 단위 분당 10회 초과
- 5번 틀리면 15분 잠금(감사 로그 `auth.lock`)

### `POST /api/auth/refresh`
머리글 `X-CSRF-Token: <guardian_csrf 쿠키 값>`, 쿠키 `guardian_refresh`.
- 200: 로그인과 같은 형식, refresh 쿠키는 **새 값으로 회전**
- 403: CSRF 불일치 또는 허용되지 않은 `Origin`
- 401: 만료·폐기·없음. **이미 회전된 옛 토큰이 오면 그 사용자의 모든 세션을 끊고 access token 도 무효**(탈취 감지)

### `POST /api/auth/logout`
머리글 `X-CSRF-Token`. refresh 세션을 폐기하고 두 쿠키를 지운다. 200 `{"ok": true}`

### `GET /api/auth/me`
200 `Me` = `{id, email, name, role, role_label, is_active, must_change_password, locked, last_login_at, created_at, service_access: [{service_id, access_level}], permissions: [...], all_services}`

### `POST /api/auth/password` (화면용 보조)
본문 `{"current_password", "new_password"}` — 12자 이상, 3종류 이상 글자, 이메일 아이디 포함 금지.
성공하면 다른 기기 세션·토큰을 모두 끊고 이 기기에는 새 토큰을 준다.

## 3. 서비스

### `GET /api/services`
매개변수: `status`(active/paused/archived), `q`(이름·키, 64자), `page`, `size`
항목: `{id, key, name, description, status, is_pilot, data_sensitivity, created_at, updated_at, open_errors, my_access}`

### `POST /api/services` — services:create
```json
{"key": "readyhae", "name": "준비해", "description": "", "status": "active", "is_pilot": true,
 "data_sensitivity": "medium",
 "environments": [{"name": "production", "base_url": "https://readyhae.ggm.kr", "health_url": "", "server_label": "A", "notes": ""}]}
```
201 `ServiceDetail` / 409 같은 키 / 422 형식 오류(키 패턴, http(s) 아닌 주소 등)

### `GET /api/services/{service_id}`
`ServiceDetail` = Service + `environments[]` + `credentials[]`(끝 4자리만) + `errors_24h` + `last_error_at`

### `PATCH /api/services/{service_id}` — services:update + manage
바꿀 칸만: `name, description, status, is_pilot, data_sensitivity, environments`(보내면 목록 전체 교체). 빈 본문 422.

### `DELETE /api/services/{service_id}` — services:delete + manage
**소프트 삭제**: 목록에서 숨김, 상태 archived, 자격 증명은 지움, 오류·감사 기록은 남김. 같은 키를 다시 등록할 수 있다. 시범 서비스는 owner 만. 204.

### 자격 증명(화면용 보조)
- `POST /api/services/{id}/credentials` — credentials:manage. `{"name", "kind", "secret"(8자 이상)}` → 201 `{id, name, kind, secret_last4, rotated_at, created_at}`. 같은 이름이면 교체.
- `DELETE /api/services/{id}/credentials/{credential_id}` — 204

## 4. 시스템

### `GET /api/health` (인증 없음)
`{"status": "ok"}` — 내부 정보를 내보내지 않는다. 횟수 제한에서 뺌.

### `GET /api/system/status` — system:read
```json
{"app": {"version": "0.2.0", "env": "production", "uptime_seconds": 120, "phase": 2},
 "database": {"ok": true, "latency_ms": 0.9, "version": "16.6", "detail": ""},
 "redis": {"ok": true, "latency_ms": 0.4, "detail": ""},
 "worker": {"ok": true, "workers": 1, "names": ["celery@host"], "detail": ""},
 "ops_room": {"mode": "mock", "ok": true, "detail": "..."},
 "emergency_stop": false,
 "counts": {"services": 1, "admins": 1, "notifications": {"pending": 0, "sent": 1, "failed": 0, "skipped": 0}, "approvals_pending": 0},
 "features": {"error_collection": "phase3", "ai_analysis": "phase4", "approval_flow": "contract_only", "deploy": "not_planned_in_phase2"}}
```
- worker 는 Celery 방송 ping 대신 **worker 가 10초마다 남기는 Redis 하트비트 키(35초 TTL)** 로 판단한다.

## 5. 오류 (2단계 기준 — PHASE 3 에서 심각도 5단계·처리 변경·추이·수집 API 가 더해짐: ERROR_COLLECTION_API.md)

### `GET /api/errors`
매개변수: `service_id`, `status`(open/resolved/muted), `level`(critical/error/warning), `q`(100자), `days`(1~365, 기본 30), `page`, `size`
항목: `{id, service_id, service_key, service_name, title, exception_type, location, level, status, first_seen_at, last_seen_at, event_count, source}`

### `GET /api/errors/statistics`
매개변수: `service_id`, `days`(1~90, 기본 7)
```json
{"days": 7, "total_groups": 3, "open_groups": 2, "events_in_period": 6,
 "by_status": {"open": 2, "resolved": 1, "muted": 0}, "by_level": {"critical": 1, "error": 1, "warning": 1},
 "by_service": [{"service_id": "...", "key": "readyhae", "name": "준비해", "open": 2, "total": 3}],
 "daily": [{"day": "2026-11-25", "events": 0}, "... (KST 날짜, days 개)"]}
```

### `GET /api/errors/{error_id}`
ErrorGroup + `external_ref`, `environment`, `events`(최근 20개: `{id, occurred_at, level, message, stacktrace, request_path, release, context, masked}`)

## 6. 관리자 계정·설정·감사 (화면용)

| 메서드·경로 | 권한 | 내용 |
|---|---|---|
| GET /api/roles | users:read | 역할과 권한 목록 |
| GET /api/users | users:read | 계정 목록 |
| POST /api/users | users:manage | `{email, name, role, temporary_password, service_access[]}` → 201, 첫 로그인 때 비밀번호 변경 강제 |
| PATCH /api/users/{id} | users:manage | `{name?, role?, is_active?, unlock?, service_access?}`. 역할을 낮추거나 끄면 그 사용자의 세션·토큰을 즉시 끊음. 마지막 owner·자기 자신 강등/끄기는 409 |
| GET /api/settings | settings:read | 허용된 설정 5개 `{key, label, value, description, kind, locked, updated_at}` |
| PATCH /api/settings/{key} | settings:manage | `{value}`. 잠긴 설정(준비 중 기능) 409, 형식 오류 422 |
| GET /api/audit-logs | audit:read | `?action=service.` 앞부분 일치, 페이지 |

## 7. 운영실 연동

| 메서드·경로 | 인증 | 내용 |
|---|---|---|
| GET /api/integrations/ops-room | system:read | 모드·상태·최근 이벤트 20개 |
| POST /api/integrations/ops-room/test | integrations:manage | `{service_id, message?}` → 202 `{notification_id, queued, detail}`. Celery 로 보냄 |
| GET /api/integrations/ops-room/errors/{id} | **서버 서명**(운영실) | 계약 §4 |
| POST /api/integrations/ops-room/approval-result | **서버 서명**(운영실) | 계약 §4 |

- 서버 서명 창구는 관리자 JWT 로는 쓸 수 없다(시험으로 확인).

## 8. 감사 로그에 남는 동작

`auth.login`(성공·실패·횟수 초과) · `auth.lock` · `auth.logout` · `auth.refresh_reuse` · `auth.password_change` · `service.create/update/delete` · `credential.create/rotate/delete` · `user.create/update` · `setting.update` · `opsroom.test_event` · `opsroom.error_detail` · `opsroom.approval_result`
