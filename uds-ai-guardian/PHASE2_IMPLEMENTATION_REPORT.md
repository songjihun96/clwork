# PHASE2_IMPLEMENTATION_REPORT — 중앙 관리 시스템 기반 구축

- 작업일: 2026-12-01
- 범위: UDS AI Guardian 의 독립 중앙 관리 서버(백엔드·DB·작업 처리기·관리자 화면)와 운영실 연동 기반
- **하지 않은 것**: 운영 서버 배포, 운영 DB·운영실·기존 서비스 코드 수정, AI 자동 코드 수정, 배포 기능, nginx·방화벽 변경
- 코드: `clwork/uds-ai-guardian/{backend,frontend,deploy}` 약 5,600줄(문서 제외). 기존 폴더와 겹치지 않는다. **커밋하지 않았다.**

## 1. 한눈에

| 영역 | 상태 | 한 줄 |
|---|---|---|
| 백엔드 API | ✅ 완료 | FastAPI · SQLAlchemy 2 Async · Pydantic 2, 요청된 14개 + 화면용 보조 API |
| DB | ✅ 완료 | 독립 PostgreSQL DB, 표 15개(요청 11 + 보조 4), Alembic 마이그레이션 왕복 확인 |
| 보안 | ✅ 완료 | JWT + 회전 refresh, RBAC + 서비스별 권한, argon2id, 횟수 제한, CSRF·XSS·SQLi·CORS, 암호화, append-only 감사 로그 |
| 작업 처리 | ✅ 완료 | Celery + Redis, 운영실 전송·재시도·대기분 다시 보내기, worker 하트비트 |
| 관리자 화면 | ✅ 완료 | React 19 · TS · Vite 8 · Tailwind 4, 운영실 디자인 그대로, 8개 화면, 실제 API 연결 |
| 운영실 연동 | ✅ 계약·Adapter·Mock 완료 / ⏳ 실제 연결 대기 | 운영실에 Guardian 창구가 없어 Mock 으로 검증 |
| 배포 구성 | ✅ 작성 / ⏳ 미실행 | Docker Compose 6개 서비스. 이 PC 에 Docker 가 없어 실행 못 함 |
| 시험 | ✅ 34/34 통과 | 실제 PostgreSQL 18 + fakeredis + 실제 Celery worker 프로세스 |
| 문서 | ✅ 7개 | 요청 6개 + 운영실 API 계약 |

## 2. 사전 문서와 실제 환경의 차이 (실제 환경 우선)

| # | 1단계 문서 / 요구 | 실제 확인 | 처리 |
|---|---|---|---|
| G1 | 요구: Python 3.12+ | 서버 A·B 는 3.10.12 [1단계 확인] | 서버 Python 은 그대로 두고 **컨테이너(3.12)** 로만 실행. 로컬 시험은 3.13 |
| G2 | 요구: Docker 배포 | 서버 A·B 모두 **Docker 없음** [1단계 확인] | 1단계 권고대로 **새 서버 C** 를 기준으로 작성. A 에 Docker 를 까는 것도 운영 변경이라 하지 않음 |
| G3 | 요구: PostgreSQL·Redis | 이 PC(Windows)에 PostgreSQL·Redis·Docker·WSL 배포판 없음 | PostgreSQL 은 pip 로 받은 실제 바이너리(18.6), Redis 는 fakeredis TCP 서버로 시험. 운영 구성은 postgres:16·redis:7 |
| G4 | 운영실 알림 API 연동 | 운영실에는 `/api/event/task`(kind=contact 만) 뿐, Guardian 용 창구 없음 [1단계 확인, 이번에 코드 다시 확인] | 요구대로 **계약 먼저 작성 → Adapter + Mock** 으로 검증. 운영실 원본 미수정 |
| G5 | 운영실 인증 체계 연동 | 운영실은 휴대폰 인증 + 서버 세션(JWT 아님) | 운영실 인증은 건드리지 않고, 사람 승인은 운영실에서만 하도록 계약에 넣음. Guardian 관리자 로그인은 요구대로 별도 JWT |
| G6 | 운영실 디자인 | React 18 + 직접 쓴 CSS, 모바일 우선 720px, 아래 탭, 카드·칩·상태 배지, 라이트/다크 | 색·글꼴·카드·탭·상태 배지를 **같은 값으로 옮김**(Tailwind 테마에 운영실 CSS 변수를 연결). 새 디자인을 정하지 않음 |
| G7 | Celery 상태 확인 | fakeredis 는 pub/sub 을 다른 연결로 전달하지 않음 → `control.ping` 이 로컬에서 동작 안 함 | worker 하트비트 키 방식으로 바꿈(실제 Redis 에서도 유효) |
| G8 | 포트 충돌 | A: 8000~8600·5432·6379 등 사용, B: 8300·8400·8401·5432 사용 | 호스트에 여는 포트는 `127.0.0.1:8700` 하나. DB·Redis 는 호스트 포트 없음 |

## 3. 완료한 기능

### 3.1 백엔드 (`backend/app`)
- 인증: 로그인·refresh·logout·me (+ 비밀번호 변경). 첫 로그인 비밀번호 변경 강제.
- 서비스: 목록(상태·검색·페이지)·등록·상세·수정·소프트 삭제, 환경 3종, 암호화된 자격 증명 저장·교체·삭제.
- 시스템: 공개 헬스체크(최소 정보), 상태(DB·Redis·worker·운영실·긴급 정지·건수·기능 단계).
- 오류: 목록(서비스·상태·등급·검색·기간)·상세(최근 기록 20건)·통계(상태·등급·서비스별·일별 KST).
- 화면용: 관리자 계정·역할, 시스템 설정(허용 키 5개, 준비 중 기능 잠금), 감사 로그.
- 운영실 연동: 시험 이벤트, 상태, 서명 창구 2개(오류 상세 조회·승인 결과 수신).
- 공통: 요청 ID, 보안 머리글, 크기 제한, 입력값을 되돌리지 않는 오류 응답, 운영 모드 안전 검사(위험 설정이면 시작 거부).
- 운영 명령 `python -m app.cli`: `init`(역할·권한·설정), `create-owner`(안전한 초기 관리자), `gen-keys`.

### 3.2 운영실 연동 기반 (`backend/app/opsroom`)
| 요구 기능 | 구현 |
|---|---|
| UDS AI Guardian 이벤트 전달 | `guardian.event`, `error.detected` → notifications → Celery → Adapter |
| 오류 상세 정보 조회 | 운영실 → `GET /api/integrations/ops-room/errors/{id}`(서명, 가림된 값만) |
| AI 작업 상태 전달 | `ai_task.status` 이벤트(계약·전송 구현, AI 작업 자체는 PHASE 4) |
| 관리자 승인 요청 전달 | `approval.requested` + `approval_requests` 표(`request_approval()`) |
| 승인 결과 수신 | `POST /api/integrations/ops-room/approval-result`(서명·nonce·만료·재확인 필수·멱등) |
| 배포 결과 알림 | `deploy.result` 이벤트(계약·전송 구현, 배포 자체는 범위 밖) |
| Adapter | `DisabledAdapter` / `MockOpsRoomAdapter` / `HttpOpsRoomAdapter`, 설정 `GUARDIAN_OPS_ROOM_MODE` |
| Mock 환경 | `mock_server.py` — 운영실이 만들 창구를 계약대로 흉내(토큰·서명·nonce·멱등·계약 검증) |

### 3.3 관리자 화면 (`frontend/src`)
| 화면 | 주소 | 내용 |
|---|---|---|
| 로그인 | — | 이메일·비밀번호, 첫 로그인 비밀번호 변경 화면 |
| 대시보드(현황) | `/` | 전체 상태, 타일 4개, 구성 요소 5개, 14일 오류 그래프, 서비스, **다음 단계 기능 '준비 중'** |
| 서비스 목록 | `/services` | 검색·상태 칩·페이지, 등록 폼(권한 있을 때만) |
| 서비스 상세 | `/services/{id}` | 정보·수정, 환경 3종, 자격 증명(끝 4자리), 운영실 시험 이벤트, 삭제 |
| 오류 목록 | `/errors` | 서비스·상태·등급·검색, 통계 타일, 수집 전 안내 |
| 오류 상세 | `/errors/{id}` | 정보, 최근 기록(텍스트로만), 상태 변경·AI 분석 '준비 중' 안내 |
| 관리자 계정 | `/admins` | 계정 목록·만들기·역할·사용·잠금 풀기·서비스별 권한, 역할 설명 |
| 시스템 설정 | `/settings` | 내 계정·비밀번호·로그아웃, 시스템 설정 스위치, 운영실 연동 상태·최근 전송, 감사 로그 |

- 권한에 따라 메뉴·버튼이 숨거나 꺼진다(예: viewer 에게 '관리자' 탭 없음). 서버도 같은 검사를 한다.
- 더미 데이터 없음. 수집 전 오류 화면은 "아직 수집된 오류가 없습니다 — 3단계에서 연결" 로 표시.

## 4. 미완성·범위 밖 기능

| 항목 | 상태 | 다음 |
|---|---|---|
| 오류 수집(운영실 errors 가져오기·가림·저장) | 표·조회 API·화면만 있음 | **PHASE 3** |
| 오류 상태 바꾸기(해결·무시) | 화면에 '준비 중' | PHASE 3 |
| AI 분석(Claude) | 설정 잠금 '준비 중' | PHASE 4 |
| 수정안·배포·자동 배포 | 계약(승인·배포 결과)만 | PHASE 5 이후 |
| 운영실 쪽 창구·승인 화면 | 계약 문서만(운영실 미수정) | 대표 승인 뒤 운영실 작업 |
| 관리자 2단계 인증 | 없음 | 결정 필요(SECURITY_IMPLEMENTATION §5) |
| 서버 C 생성·Docker 실행·외부 공개 | 안 함 | 대표 승인·비용 결정 |
| Celery beat 실제 실행 | 코드만(로컬 미실행) | 배포 때 |

## 5. 파일 구성

```
uds-ai-guardian/
├─ backend/
│  ├─ app/  config·db·models·rbac·security·infra·audit·deps·schemas·main·cli·tasks
│  │  ├─ routers/  auth·services·errors·system·admin·integrations·common
│  │  └─ opsroom/  contract·adapter·service·inbound·mock_server
│  ├─ alembic/  env.py · versions/20261201_0001_initial_schema.py
│  ├─ tests/  conftest + 5개 파일(34개 시험)
│  ├─ scripts/local_stack.py   (Windows 로컬 PostgreSQL·fakeredis)
│  ├─ requirements.txt · requirements-dev.txt · Dockerfile · alembic.ini · pytest.ini
├─ frontend/  src/(App·lib·types·index.css·pages 6개) · Dockerfile · nginx.conf · nginx-security.conf
├─ deploy/  docker-compose.yml · .env.example · nginx/guardian.host.conf.example
└─ 문서: 1단계 8개 + 2단계 7개
```

- 개발용 추가: `clwork/.claude/launch.json` 에 `guardian-api`(8710), `guardian-web`(5181) 두 항목을 더했다(기존 항목은 그대로).
- 로컬 시험 데이터는 `uds-ai-guardian/.local/`(git 제외): PostgreSQL 데이터, 로컬 DB 비밀번호, 시험용 대표 계정(owner@example.com) 비밀번호 파일.

## 6. PHASE 3(오류 수집 시스템) 준비 상태

| 준비물 | 상태 |
|---|---|
| 저장 구조 | ✅ `error_groups`(서비스·fingerprint 고유, 운영실 sig 를 `external_ref` 로), `error_events`(가림 여부 `masked`, context JSONB), 색인 |
| 조회·통계·화면 | ✅ 데이터가 들어오면 바로 보임(시험으로 확인) |
| 서비스별 분리·권한 | ✅ |
| 운영실 알림 경로 | ✅ `error.detected` 이벤트·Celery 재시도·긴급 정지 |
| 보관 일수 설정 | ✅ `error_retention_days`(정리 작업은 PHASE 3) |
| 작업 처리기 | ✅ Celery + beat 주기 작업 틀(수집 주기 작업을 같은 방식으로 더하면 됨) |
| **운영실 errors 읽기 API** | ✅ 2026-12-01 대표 승인 → 운영실 기준점 커밋 뒤 `ops/backend/app/guardian.py` 추가(설정 없으면 404, 토큰·서명·nonce·IP·플랫폼 제한·PII 2차 가림, 운영실 시험 26 통과). Guardian `opsroom/errors_client.py` 로 실제 운영실 앱과 상호 운용 확인. **운영 배포는 아직** — 서버 C 와 함께 켬 |
| 개인정보 2차 가림 모듈 | ❌ PHASE 3 에서(기록해 `privacy.py` 참고, 저장 전 가림, 실패 시 저장 보류) |
| 중앙 서버 | ❌ 서버 C 미생성 — 로컬에서 먼저 개발·시험 가능 |

**PHASE 3 를 시작하기 전 대표 결정**
1. ~~운영실에 읽기 전용 오류 API 를 더하는 것 승인~~ → 2026-12-01 승인·구현(운영 미배포)
2. 서버 C 신설과 예산(1단계 K2) — 늦어도 실제 수집을 켜기 전
3. 오류 원문을 Guardian 에 저장하는 범위·보관 기간(1단계 K4 의 앞 단계)
4. Guardian 관리자 계정과 운영실 계정을 따로 둘지(S-3)
