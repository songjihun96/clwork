# OPS_ROOM_API_CONTRACT — 운영실 ↔ UDS AI Guardian API 계약 v1

- 작성일: 2026-12-01 (PHASE 2)
- 상태: **Guardian 쪽은 구현·시험 완료.** 운영실 쪽은 2026-12-01 대표 승인으로 **읽기 전용 오류 창구(§3.1)만** 코드에 더했다(`ops/backend/app/guardian.py`, 운영 미배포). `POST /api/event/ai` 등 나머지는 아직 없음 → 모의 운영실(Mock)로 검증.
- 코드: `backend/app/opsroom/contract.py`(계약 모델), `adapter.py`(보내기), `inbound.py`(받기 검증), `mock_server.py`(모의 운영실)
- 운영실 원본(`clwork/ops`)은 2026-12-01 운영본 기준점을 먼저 커밋(17f0023)한 뒤 §3.1 창구만 더했다. 나머지 "운영실이 할 일"(§5)은 대표 승인 뒤 별도 작업이다.

---

## 1. 원칙

| 원칙 | 내용 |
|---|---|
| 운영실 인증은 그대로 | 운영실 사람 로그인(휴대폰 인증·초대제·owner/member)은 바꾸지 않는다. 두 시스템은 **서버 대 서버 토큰**으로만 이어진다 |
| 알림은 운영실이 | Guardian 은 SENS 키·푸시 키를 갖지 않는다. 문자·푸시·묶음·야간 규칙은 운영실 것을 쓴다 |
| 승인은 운영실에서만 | 승인 버튼은 운영실 앱 화면에만 둔다. owner 만, 인증번호 재확인 뒤. Guardian 은 `reauthenticated=false` 결과를 거절한다 |
| 개인정보 최소 | 이벤트 본문에 스택·요청 본문을 싣지 않는다. 상세는 운영실이 필요할 때 Guardian 에 다시 물어본다(가림 처리된 값만) |
| 멱등 | 모든 이벤트에 `event_id`(UUID). 운영실은 같은 `event_id` 를 한 번만 처리하고 같은 `ops_ref` 를 돌려준다 |

## 2. 인증·서명 (두 방향 공통)

| 머리글 | 값 |
|---|---|
| `Authorization` | `Bearer <토큰>` — 방향마다 다른 토큰(32자 이상 무작위) |
| `X-Guardian-Timestamp` | 유닉스 초. 받는 쪽은 ±300초 밖이면 거절 |
| `X-Guardian-Nonce` | 16~64자 무작위. 받는 쪽은 10분 동안 재사용을 거절 |
| `X-Guardian-Signature` | `hex(HMAC-SHA256(secret, ts + "\n" + nonce + "\n" + METHOD + "\n" + path + "\n" + sha256hex(body)))` |
| `X-Guardian-Contract` | `1` |

- 토큰·서명 비교는 반드시 상수 시간(`hmac.compare_digest`)으로 한다(1단계 관찰 O1 대응).
- 본문은 JSON, 압축하지 않는다(O3 대응). 최대 64 KB.
- 받는 쪽은 상대 서버 IP 허용 목록을 둔다(Guardian: `GUARDIAN_OPS_ROOM_ALLOWED_IPS`).

| 방향 | 토큰 | 서명 비밀 | Guardian 설정 이름 |
|---|---|---|---|
| A. Guardian → 운영실 | 운영실이 발급 | 운영실이 발급 | `GUARDIAN_OPS_ROOM_TOKEN`, `GUARDIAN_OPS_ROOM_SIGNING_SECRET` |
| B. 운영실 → Guardian | Guardian 이 발급 | Guardian 이 발급 | `GUARDIAN_OPS_ROOM_INBOUND_TOKEN`, `GUARDIAN_OPS_ROOM_INBOUND_SECRET` |

## 3. 방향 A — Guardian → 운영실

### `POST {운영실}/api/event/ai` (운영실에 새로 만들 창구)

공통 칸: `contract`("1"), `event_id`(UUID), `occurred_at`(ISO8601), `service_key`(운영실 platform id, 예 `readyhae`), `link`(Guardian 화면 주소, 선택), `type`.

| type | 용도 | 추가 칸 | 운영실 알림 종류(제안) |
|---|---|---|---|
| `guardian.event` | 일반 알림·연동 시험 | `severity`(info/warning/critical), `title`, `message` | `ai_analysis`(앱만) |
| `error.detected` | 오류 알림 | `error_id`, `title`, `level`, `count` (+ PHASE 3 선택 칸 `severity`(critical~info), `source`, `regressed`) | `ai_analysis` |
| `ai_task.status` | AI 작업 상태 | `task_id`, `stage`(queued/analyzing/proposed/testing/failed/cancelled/done), `summary` | `ai_analysis` |
| `approval.requested` | 관리자 승인 요청 | `approval_id`, `kind`(deploy/config/other), `title`, `summary`, `risk`(low/medium/high), `expires_at` | `ai_approval`(앱 + 문자) |
| `deploy.result` | 배포 결과 | `deploy_id`, `approval_id`?, `outcome`(succeeded/failed/rolled_back), `version`, `summary` | `down`(실패·롤백) / `ai_analysis`(성공) |

예시:

```json
{"contract":"1","event_id":"0b6e…","occurred_at":"2026-12-01T03:12:00Z","service_key":"readyhae","link":"",
 "type":"approval.requested","approval_id":"8f1c…","kind":"deploy","title":"준비해 수정안 #1 배포",
 "summary":"KeyError 수정, 회귀 시험 1개 추가","risk":"medium","expires_at":"2026-12-02T03:12:00Z"}
```

응답(200): `{"ok": true, "ops_ref": "운영실 쪽 id", "duplicate": false}`

| 응답 | Guardian 처리 |
|---|---|
| 200 `ok=true` | `notifications.status=sent`, `external_ref=ops_ref` |
| 401·403·413·422 | 재시도하지 않음 → `failed` (설정·계약 문제) |
| 429·5xx·연결 실패·응답 형식 오류 | 최대 5번 재시도(10·20·40·80·160초, 최대 300초) 뒤 `failed` |

- 보내기 전에 Guardian 이 계약을 먼저 검증한다(어긋나면 보내지 않고 `failed`).
- 긴급 정지(`emergency_stop`) 또는 `ops_room_notifications=false` 면 보내지 않고 `skipped`.

### 3.1 `GET {운영실}/api/guardian/errors` — 읽기 전용 오류 가져오기 (운영실 구현 2026-12-01)

운영실 수집기가 모은 오류(`errors` 표)를 Guardian 이 가져간다. 운영실 DB 는 바꾸지 않는다(nonce 기록만).

| query | 뜻 |
|---|---|
| `platform` | 운영실 platform id(예 `readyhae`). 허용 목록 밖이면 403. 비우면 허용된 플랫폼 전부 |
| `cursor` | 앞 응답의 `next_cursor`(`last_at|sig`). 비우면 최근 14일부터 |
| `limit` | 1~200, 기본 100 |
| `sample` | `0` 이면 `sample`(가린 Traceback) 칸을 빼고 보냄 |

응답 200:

```json
{"contract":"1","items":[{"error_id":"3fa1c0d29b7e11","service_key":"readyhae","service_name":"준비해",
  "unit":"readyhae-backend","server":"A","title":"KeyError: 'school_id'","location":"app/routes_student.py:120",
  "count":3,"first_seen_at":"…","last_seen_at":"…","status":"open","sample":"Traceback …([이메일]·[전화번호] 가림, 최대 4000자)"}],
 "next_cursor":"2026-12-01T03:12:00Z|3fa1c0d29b7e11","has_more":false,"server_time":"…"}
```

- 순서는 `last_seen_at`, `error_id` 오름차순. 같은 오류가 다시 나면 `last_seen_at`·`count` 가 바뀌어 다음 요청에 다시 나온다 → Guardian 은 `error_id` 로 덮어쓴다(멱등).
- 가림: 수집기의 토큰·비밀번호 가림에 더해, 운영실이 보내기 전에 이메일·휴대폰 번호·주민번호 모양·JWT·`key=` 값을 한 번 더 가린다.

### 3.2 `GET {운영실}/api/guardian/errors/{error_id}` — 한 건 + 최근 72시간 시간별 횟수

응답 200: `{"contract":"1","error":{…위 항목 + sample},"hits_72h":[{"h":"2026-12-01T03","n":4}]}` · 없거나 허용 밖 플랫폼이면 404.

### 3.3 운영실 설정과 응답 코드

| 운영실 `.env` | 뜻 |
|---|---|
| `OPS_GUARDIAN_TOKEN`, `OPS_GUARDIAN_SECRET` | 32자 이상. Guardian 의 `GUARDIAN_OPS_ROOM_TOKEN`·`GUARDIAN_OPS_ROOM_SIGNING_SECRET` 과 짝 |
| `OPS_GUARDIAN_PLATFORMS` | 가져갈 수 있는 플랫폼(쉼표, `*` 전부). 시범은 `readyhae` |
| `OPS_GUARDIAN_IPS` | 허용 IP(쉼표). 서버 C 주소. 운영에서는 꼭 넣는다 |

| 응답 | 뜻 | Guardian 처리(`OpsErrorsClient`) |
|---|---|---|
| 404 | 설정이 없어 창구가 꺼짐(없는 것처럼 보임), 또는 없는 오류 | 재시도 안 함 |
| 401 | 토큰·서명·시각(±300초)·nonce 형식 | 재시도 안 함 |
| 403 | 허용 밖 IP·플랫폼 | 재시도 안 함 |
| 409 | nonce 재사용(10분) | 재시도 안 함 |
| 422 | query 형식(cursor 등) | 재시도 안 함 |
| 429 | IP 당 분당 120회 초과 | 재시도 |

### `GET {운영실}/api/health`
- 연동 상태 확인용. 지금 운영실에 이미 있다(인증 없음, `{"ok": true}`).

## 4. 방향 B — 운영실 → Guardian (Guardian 에 구현됨)

### `GET /api/integrations/ops-room/errors/{error_id}` — 오류 상세 조회

응답 200:

```json
{"contract":"1","error_id":"…","service_key":"readyhae","title":"KeyError: 'school_id'","exception_type":"KeyError",
 "location":"app/routes_student.py:120","level":"error","status":"open","count":3,
 "first_seen_at":"…","last_seen_at":"…",
 "sample":{"message":"…(가림 처리)","stacktrace":"…(최대 4000자)","request_path":"/api/…"}}
```

- `sample` 은 가림(`masked=true`)을 거친 이벤트만. `context`(요청 맥락)는 보내지 않는다.
- 404: 없는 오류(삭제된 서비스 포함).

### `POST /api/integrations/ops-room/approval-result` — 승인 결과 수신

```json
{"contract":"1","approval_id":"8f1c…","decision":"approved","decided_by":"대표",
 "decided_at":"2026-12-01T03:20:00Z","reason":"","ops_ref":"ops-approval-12","reauthenticated":true}
```

| 상태 | 뜻 |
|---|---|
| 200 | 반영. 같은 결과를 다시 보내도 200(멱등) |
| 401 | 토큰·서명·시각 오류 |
| 403 | 허용되지 않은 IP |
| 404 | 없는 승인 요청 |
| 409 | 이미 다른 결정이 났거나 nonce 재사용 |
| 410 | 만료(기본 24시간) — Guardian 이 `expired` 로 바꿈 |
| 422 | 계약 위반, 또는 `reauthenticated=false` |
| 429 | 횟수 초과(IP 당 분당 120) |
| 503 | Guardian 에 연동 설정이 없음 |

- 모든 결과(거절 포함)는 Guardian 감사 로그 `opsroom.approval_result` 에 남는다.
- `decided_by` 에는 전화번호가 아닌 **이름**만 보낸다.

## 5. 운영실이 할 일 (다음 단계, 대표 승인 필요)

| # | 작업 | 1단계 근거 |
|---|---|---|
| 1 | ✅ `ops/` 폴더를 운영본 기준으로 먼저 git 커밋(2026-12-01, 17f0023 — 운영 A 와 해시 일치) | O8 |
| 2 | `POST /api/event/ai` 추가: 토큰·서명·nonce·시각 검증, 64 KB 제한, `event_id` 멱등 | §3 |
| 3 | 알림 종류 `ai_analysis`(앱만)·`ai_approval`(앱 + 문자)을 `notify.CATEGORIES` 에 추가 | OPERATION_ROOM_ANALYSIS §4.3 |
| 4 | `approvals` 표와 'AI' 탭 승인 화면(owner 전용, 인증번호 재확인, diff 는 텍스트로만) | §7, O6·O7 |
| 5 | 결정 뒤 Guardian `approval-result` 호출(서명). 실패하면 재시도 | §4 |
| 6 | 오류 카드에서 Guardian `errors/{id}` 조회해 상세 표시(선택) | §4 |
| 7 | nginx: `/api/event/ai` 는 서버 C IP 만 허용 | O2 |
| 8 | ✅ 읽기 전용 오류 창구 `GET /api/guardian/errors`(§3.1~3.3) — 코드·시험 완료, **운영 배포는 서버 C 와 함께** | 1단계 계획 1-3 |

---

## 6. PHASE 7 추가 (2026-12-01) — 승인 통합

운영실 쪽 구현은 **원본이 아니라 별도 브랜치** `guardian/ops-approval`(작업 폴더 `clwork-wt/ops-approval`, `ops/backend/app/ai_guardian.py`, `ops/frontend/src/pages/Ai.jsx`)에 있다. 운영 배포·원본 병합은 하지 않았다.

### 6.1 방향 A — `POST {운영실}/api/event/ai` (구현됨, 브랜치)
- 인증: §2 그대로(Bearer `OPS_AI_IN_TOKEN` + HMAC `OPS_AI_IN_SECRET`, ±300초, nonce 10분, 64 KB, IP 허용 `OPS_AI_IPS`). 설정이 없으면 404.
- `event_id` 멱등(같은 값이면 같은 `ops_ref`, `duplicate: true`). `contract` 가 `"1"` 이 아니면 422.
- 알림은 기존 notify 를 그대로 쓴다. 종류 2개 추가: `ai_approval`(앱+문자), `ai_analysis`(앱만).

| type | 운영실 처리 |
|---|---|
| approval.requested | `ai_approvals` 표에 저장 + `ai_approval` 알림(롤백이면 [긴급]) |
| error.detected | severity critical → `errors`(문자), 그 밖 → `error_new` |
| ai_task.status | done·failed·proposed 만 `ai_analysis` |
| deploy.result | succeeded → `ai_analysis`, needs_rollback_approval → `ai_approval`, 그 밖 → `down` |

### 6.2 계약 v1 선택 칸 추가(이전과 호환)
- `approval.requested`: `kind` 에 `rollback`, `risk` 에 `special`, 선택 칸 `fix_job_id`, `commit_sha`, `branch`.
- `deploy.result.outcome`: `rollback_failed`, `needs_rollback_approval` 추가.
- 승인 결과 `decision`: `rework_requested`, `review_requested` 추가. 선택 칸 `commit_sha`.
  - **승인(approved)** 은 `reauthenticated=true` + `commit_sha` 필수, 요청의 커밋과 같아야 함. 요청 뒤 작업 커밋이 바뀌었으면 Guardian 이 요청을 `invalidated` 로 바꾸고 409.
  - 거절·재수정·추가 검토는 재확인 없이 받는다(배포로 이어지지 않음). 운영실은 거절·승인을 대표만, 재수정·추가 검토는 로그인한 사람 누구나.

### 6.3 방향 B — `GET /api/integrations/ops-room/approvals/{approval_id}` (Guardian, 구현·시험)
- 운영실 승인 화면용 상세: 승인 요청, 오류(제목·심각도·횟수·시각), AI 분석(요약·원인·근거·신뢰도·위험·모의 여부), 수정(브랜치·커밋·바뀐 파일·diff 6만 자·이유·동작 변화·특별 위험 이유·보안 발견), 시험(판정·건수·항목별 결과·수정 전 결과·회귀).
- §2 서명 필수, 관리자 JWT 로는 401. 감사 로그 `opsroom.approval_detail`.

### 6.4 알려진 한계
- Guardian 쪽에서 승인 요청이 무효가 되어도(작업 취소·코드 변경) 운영실은 사람이 결정하려 할 때(409) 비로소 알고 '무효'로 바꾼다. 무효 알림 이벤트는 계약에 아직 없다.
