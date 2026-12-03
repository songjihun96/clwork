# DATABASE_SCHEMA — UDS AI Guardian 중앙 DB

> PHASE 3(2026-12-01) 변경: 오류 칸 확장·`level`→`severity`·새 표 4개 → ERROR_EVENT_SCHEMA.md

- 작성일: 2026-12-01 (PHASE 2)
- DB: PostgreSQL **독립 DB `guardian`**. 운영 DB(udt·diary·readyhae·univ)와 운영 PostgreSQL 은 쓰지도 바꾸지도 않는다.
  - 배포: Docker 의 `postgres:16-alpine`(호스트 포트 없음)
  - 로컬 시험: PostgreSQL 18.6(pip `pixeltable-pgserver` 바이너리, 127.0.0.1:55432)
- 마이그레이션: Alembic `backend/alembic/versions/20261201_0001_initial_schema.py`
  - `alembic upgrade head` → `downgrade base` → `upgrade head` 를 왕복 확인했다.
  - `alembic check` 결과 "No new upgrade operations detected"(모델과 마이그레이션이 같음).
- 모델 코드: `backend/app/models.py`

## 1. 공통 규칙

| 규칙 | 구현 |
|---|---|
| UUID 식별자 | 모든 표의 `id UUID PK` — 앱에서 `uuid4`, DB 기본값 `gen_random_uuid()` |
| 생성·수정 시각 | `created_at`·`updated_at TIMESTAMPTZ DEFAULT now()`, 수정 때 `updated_at` 갱신. `audit_logs` 는 `created_at` 만 |
| 외래키 | 모두 선언. 삭제 동작은 표마다 다름(아래) |
| 값 제한 | 상태·등급·종류 칸은 `CHECK` 제약으로 허용 값만 |
| 서비스별 분리 | 서비스에 딸린 표(환경·자격 증명·오류·알림·승인)는 `service_id` 외래키. API 는 사용자가 볼 수 있는 서비스로만 거른다(`app/deps.py`, `routers/errors.py::_scope`) |
| 민감정보 | `service_credentials.secret_encrypted` = Fernet(AES-128-CBC + HMAC-SHA256). 키는 환경 변수 `GUARDIAN_DATA_ENCRYPTION_KEYS`(여러 개 → 키 교체 가능) |
| 비밀번호 | `users.password_hash` = argon2id |
| 감사 로그 | `audit_logs` 는 트리거로 UPDATE·DELETE·TRUNCATE 를 막는다(append-only) |

## 2. 표 목록 (15개)

요청된 초기 표 11개에 4개를 더했다.

| 표 | 요청 목록 | 용도 |
|---|---|---|
| users | ✔ | 관리자 계정 |
| roles | ✔ | 역할(owner·admin·operator·viewer) |
| permissions | ✔ | 권한 코드 13개 |
| services | ✔ | 관리 대상 서비스 |
| service_credentials | ✔ | 서비스별 비밀값(암호화) |
| service_environments | ✔ | 운영·스테이징·개발 환경 |
| error_events | ✔ | 오류 한 건(가림 처리된 값) |
| error_groups | ✔ | 오류 묶음(운영실 errors.sig 대응) |
| notifications | ✔ | 운영실로 보낼(보낸) 이벤트 |
| audit_logs | ✔ | 감사 로그 |
| system_settings | ✔ | 시스템 설정(허용된 키만) |
| role_permissions | 추가 | 역할↔권한 연결(다대다) |
| user_service_access | 추가 | 서비스별 접근 권한(read/manage) |
| user_sessions | 추가 | refresh token 해시·회전·탈취 감지 |
| approval_requests | 추가 | 운영실 승인 요청과 결과(계약 방향 B) |

## 3. 표 상세

### users
| 칸 | 형식 | 비고 |
|---|---|---|
| id | UUID PK | |
| email | varchar(254) | **`lower(email)` 고유 색인**. 앱에서 소문자로 저장 |
| name | varchar(64) | |
| password_hash | varchar(255) | argon2id |
| role_id | UUID FK → roles (RESTRICT) | 색인 |
| is_active | bool | 끄면 바로 로그인 불가 |
| must_change_password | bool | 대표가 만든 계정은 첫 로그인 때 바꿔야 함 |
| failed_login_count, locked_until | int, timestamptz | 5번 실패 → 15분 잠금 |
| last_login_at, password_changed_at | timestamptz | |
| token_version | int | 올리면 그 사용자의 access token 이 모두 무효 |

### roles / permissions / role_permissions
- `roles`: name(고유), label, description, **all_services**(true 면 모든 서비스), rank
- `permissions`: code(고유), description
- `role_permissions`: (role_id, permission_id) 복합 PK, 둘 다 CASCADE
- 기준값은 `app/rbac.py`, `python -m app.cli init` 이 넣는다(여러 번 돌려도 같은 결과)

### user_service_access
| 칸 | 비고 |
|---|---|
| user_id FK → users (CASCADE), service_id FK → services (CASCADE) | (user_id, service_id) 고유 |
| access_level | `read` / `manage` (CHECK) |

### user_sessions
| 칸 | 비고 |
|---|---|
| user_id FK (CASCADE) | 색인 |
| token_hash | refresh token 의 sha256, 고유. 원문은 저장하지 않음 |
| expires_at, revoked_at | 7일. 갱신·로그아웃·비밀번호 변경·권한 축소 때 revoked |
| replaced_by_id | 회전 때 새 세션 id |
| ip(INET), user_agent | |

### services
| 칸 | 비고 |
|---|---|
| key | `^[a-z][a-z0-9-]{1,31}$` (CHECK). **삭제되지 않은 것 중 고유**(부분 고유 색인 `uq_services_key_alive`) |
| name, description | |
| status | active / paused / archived (CHECK) |
| is_pilot | 시범 서비스(삭제는 대표만) |
| data_sensitivity | low / medium / high / very_high — 다음 단계에서 AI 전송 범위를 정할 때 씀 |
| deleted_at | 소프트 삭제 |
| created_by_id FK → users (SET NULL) | |

### service_environments
- service_id FK (CASCADE), name(production/staging/development, CHECK), (service_id, name) 고유
- base_url, health_url(http/https 만 — API 검증), server_label, notes

### service_credentials
| 칸 | 비고 |
|---|---|
| service_id FK (CASCADE) | (service_id, name) 고유 |
| kind | ops_room_token / api_token / webhook_secret / other (CHECK) |
| secret_encrypted | **bytea, Fernet 암호문**. API 로 내보내지 않음 |
| secret_last4 | 화면 표시용 끝 4자리 |
| rotated_at | 같은 이름으로 다시 저장하면 교체 시각 |

### error_groups
| 칸 | 비고 |
|---|---|
| service_id FK (CASCADE), environment_id FK (SET NULL) | |
| fingerprint | (service_id, fingerprint) 고유 — 운영실 sig 등 |
| title, exception_type, location | |
| level | critical / error / warning |
| status | open / resolved / muted |
| first_seen_at, last_seen_at, event_count | 색인 `(service_id, last_seen_at)`, `(status)` |
| source, external_ref | 수집 출처(ops_room 등)와 바깥 id |

### error_events
| 칸 | 비고 |
|---|---|
| service_id FK (CASCADE), group_id FK (CASCADE), environment_id FK (SET NULL) | 색인 `(service_id, occurred_at)`, `(group_id, occurred_at)` |
| occurred_at, level | |
| message, stacktrace, request_path, release | **가림을 거친 값만 저장**(수집기는 PHASE 3) |
| context JSONB | 운영실 상세 조회 응답에는 내보내지 않음 |
| masked | 가림 처리 여부 |

### notifications
| 칸 | 비고 |
|---|---|
| event_id UUID | **고유** — 같은 이벤트를 두 번 보내지 않음 |
| service_id FK (SET NULL) | |
| channel, kind | kind = 계약의 type |
| payload JSONB | 계약 본문 그대로 |
| status | pending / sent / failed / skipped (CHECK), 색인 `(status, created_at)` |
| attempts, last_error, sent_at, external_ref | 재시도 최대 5번 |

### approval_requests
| 칸 | 비고 |
|---|---|
| service_id FK (CASCADE) | |
| kind, title, summary | |
| risk | low / medium / high |
| status | pending / approved / rejected / expired |
| expires_at | 기본 24시간 |
| requested_by_id FK (SET NULL), notification_id FK (SET NULL) | |
| decided_at, decided_by(운영실 사용자 이름), decision_reason, ops_ref | |

### audit_logs (append-only)
| 칸 | 비고 |
|---|---|
| actor_user_id FK (SET NULL), actor_label | 계정이 지워져도 누가 했는지 남음 |
| action, outcome | 색인 `(action)`, `(created_at)` |
| target_type, target_id, service_id | |
| ip(INET), user_agent, request_id | |
| details JSONB | 키 이름에 password·secret·token·key·cookie 가 있으면 `[가림]` 으로 바꿔 저장 |

트리거:

```sql
CREATE FUNCTION guardian_audit_logs_immutable() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION 'audit_logs is append-only'; END; $$ LANGUAGE plpgsql;
CREATE TRIGGER trg_audit_logs_immutable BEFORE UPDATE OR DELETE ON audit_logs FOR EACH ROW ...;
CREATE TRIGGER trg_audit_logs_no_truncate BEFORE TRUNCATE ON audit_logs FOR EACH STATEMENT ...;
```

- DB 소유자 계정은 트리거를 끌 수 있다 → 운영에서는 앱 접속 계정과 마이그레이션(소유자) 계정을 나누는 것을 다음 단계 과제로 남긴다.

### system_settings
- key(고유), value JSONB(`{"v": 값}`), description, updated_by_id
- 허용 키(`app/rbac.py::SETTINGS`): `emergency_stop`, `ops_room_notifications`, `error_retention_days`, `ai_analysis_enabled`(잠김), `auto_deploy_enabled`(잠김)

## 4. 관계 요약

```
roles ─< role_permissions >─ permissions
roles ─< users ─< user_sessions
users ─< user_service_access >─ services
services ─< service_environments
services ─< service_credentials
services ─< error_groups ─< error_events
services ─< notifications
services ─< approval_requests >─ notifications
users / services ─< audit_logs (SET NULL)
```

## 5. 다음 단계에서 다룰 것

- 오류 보관 일수(`error_retention_days`)에 따른 정리 작업 — 수집(PHASE 3)과 함께
- `audit_logs` 의 보관 정책·월별 파티션(양이 늘면)
- 앱 DB 계정을 소유자와 분리(트리거·DDL 권한 없는 계정)
- 서비스별 행 수준 보안(RLS)은 지금은 앱에서 거르는 방식. 외부 접근 경로가 늘면 RLS 검토
