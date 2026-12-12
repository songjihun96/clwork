# OPERATION_ROOM_ANALYSIS — 운영실(ops.ggm.kr) 분석

- 조사일: 2026-11-30
- 대상: 로컬 코드 `clwork/ops`, 운영 서버 A 의 `/srv/ops`·`/var/lib/ops-hub`·`/etc/ops-agent/config.json`
- 방법: 코드와 설정은 **읽기만** 했다. 서버 설정은 항목 이름과 개수만 보고 토큰 값은 출력하지 않았다.
- 표기: **[확인]** 직접 봄 · **[메모]** 예전 작업 기록 · **[확인 필요]** 아직 모름

---

## 1. 한 줄 요약

운영실에는 **수집(에이전트) → 판정(장애·오류) → 알림(문자·푸시) → 사람 처리(버튼) → 기록** 흐름이 이미 갖춰져 있다. 그래서 AI Guardian 이 바닥부터 다시 만들 것은 거의 없다. Guardian 은 **"분석과 수정 제안을 하는 두뇌"** 로 따로 두고, 운영실은 **"눈(수집)·입(알림)·손(승인 버튼)"** 으로 그대로 쓰는 구성이 가장 자연스럽다.

---

## 2. 구성·기술 스택 [확인]

| 부분 | 내용 | 위치 |
|---|---|---|
| 허브(백엔드) | FastAPI + SQLite(WAL). `fastapi>=0.110`, `uvicorn`, `pywebpush`, `httpx` | `ops/backend/app/` (main.py 770줄) |
| 화면 | React 18 + Vite 5, PWA(홈 화면 설치), 직접 만든 라우터 | `ops/frontend/src/` (페이지 13개) |
| 수집기 | `ops_agent.py` 958줄, **표준 라이브러리만** 씀, VERSION 1.2 | `ops/agent/` |
| 배포 | `deploy/setup-server-a.sh` (app → app.old 로 바꿔 끼워 되돌릴 수 있음, `.env`·DB 유지) | `ops/deploy/` |
| 운영 실행 | `ops-hub`: 사용자 `ops`, 127.0.0.1:8600, worker 1개, MemoryMax 400M, NoNewPrivileges, ProtectSystem=full | 서버 A |
| | `ops-agent`: **root**, MemoryMax 300M, Nice 10, 60초 주기(느린 항목 600초) | 서버 A·B |
| DB | `/var/lib/ops-hub/ops.db` 약 2.9 MB(+WAL 4.2 MB) | 서버 A |

- SQLite 를 쓴 이유: 감시 대상(PostgreSQL)이 죽어도 운영실은 살아 있어야 하기 때문이다(core.py 설계 주석).
- worker 가 1개로 고정돼 있다. 주기 작업과 알림 발송이 같은 프로세스 안의 스레드로 돌기 때문이다(main.py:30-40).

---

## 3. 인증과 관리자 권한 체계 [확인]

### 3.1 로그인

- **비밀번호 없이 휴대폰 인증번호 6자리**로 로그인한다(auth.py).
  - 인증번호는 5분간 유효하고, 5번 틀리면 끝난다. DB 에는 sha256 해시만 저장한다.
  - 시도 제한: 번호당 1시간 5회, IP 당 1시간 20회, 확인 단계는 30분에 10회.
- 가입은 **초대 링크로만** 한다(72시간, 1회용, 해시 저장). 초대된 번호만 인증번호를 받을 수 있다.
- 세션은 불투명 토큰을 DB 에 저장하는 방식이다(JWT 아님). 90일 유지되고, 쓸 때마다 다시 90일로 늘어난다.
  - 쿠키 `ops_session`: HttpOnly, Secure, SameSite=Lax.
- CSRF: 쿠키로 들어온 쓰기 요청은 `x-ops: 1` 머리글이 있어야 받는다.

### 3.2 역할

| 역할 | 할 수 있는 일 |
|---|---|
| `owner`(대표) | 모든 기능 + 초대 만들기·지우기, 사람 수정·삭제, 전화번호 전체 보기 |
| `member` | 대시보드·장애·오류·할 일·문의 보기, **오류 상태 바꾸기·장애 확인(ack)·문의 답변/처리** |

- 운영 사용자 2명: 대표와 강승구 선생님 [메모].
- 검사 함수는 `auth.current_user`(로그인 필수)와 `auth.require_owner`(대표 전용)이다.

### 3.3 AI Guardian 에 주는 시사점

- 세분화된 "승인자" 역할이 없다. **AI 수정안 배포 승인은 `owner` 만** 할 수 있게(`require_owner`) 시작하고, 나중에 필요하면 `users.role` 에 `approver` 를 더하는 것이 안전하다.
- 휴대폰 인증 + 초대제라 바깥 사람이 승인 화면에 들어오기는 어렵다. 다만 **배포 승인처럼 위험이 큰 행동에는 다시 인증하는 단계(인증번호 재확인)** 를 더하기를 권한다.

---

## 4. 알림 체계 [확인]

### 4.1 채널

| 채널 | 구현 | 비고 |
|---|---|---|
| 문자 | 네이버 클라우드 SENS v2(HMAC 서명), 90바이트가 넘으면 LMS | `sms.py`. 키는 `SENS_*` 환경변수(값은 보지 않음) |
| 앱 푸시 | Web Push(VAPID), urgent 는 장애·오류일 때만 | `push.py`, `frontend/public/sw.js` |
| 비상 문자 | 허브에 3번 연속 보고하지 못하면 수집기가 직접 SENS 로 보냄(watchdog) | `ops_agent.py:820-847` |

### 4.2 알림 종류 10개 (사람별 문자·앱 켜기/끄기)

| id | 이름 | 문자 기본 | 앱 기본 |
|---|---|---|---|
| down | 사이트·서버 멈춤 | O | O |
| errors | 오류 급증 | O | O |
| infra | 디스크·인증서·백업 | O | O |
| request | 새 문의·신청 | O | O |
| error_new | 처음 보는 오류 | X | O |
| resource | CPU·메모리 높음 | X | O |
| mail | 받은 메일 | X | O |
| signup | 새 회원 가입 | X | X |
| school_qna | 학교 몫 문의 | X | X |
| daily | 아침 요약(08:30) | X | O |

- 문자는 사람별로 묶어 한 통으로 보낸다(최대 8줄 + "외 N건").
- 조용한 시간(23~07시)에는 `down` 을 빼고 문자를 건너뛴다. 하루 문자 한도는 사람별로 기본 40통이다.
- 중복을 막는 장치: 장애는 키 단위로 한 번 열고 한 번 닫는다. 오류는 서명(sig) 단위로 묶는다. 할 일은 `(platform, kind, ext_id)` 단위로 한 번만 알린다.

### 4.3 AI Guardian 에 주는 시사점

- 문자·푸시·묶음·한도·야간 규칙이 이미 있으므로 **Guardian 이 SMS 키를 따로 가질 필요가 없다.** 운영실에 이벤트를 보내기만 하면 된다.
  - 이렇게 하면 SENS 키가 퍼지지 않는다. 지금도 이 키는 세 곳에 복사돼 있다.
- 새 알림 종류 2개를 `notify.CATEGORIES` 에 더하면 설정 화면 토글이 자동으로 생긴다.
  - `ai_analysis`(AI 분석 결과): 앱만, 문자는 끔
  - `ai_approval`(수정안 승인 요청): 앱 + 문자

---

## 5. 수집 범위 — Guardian 이 바로 쓸 수 있는 원자료 [확인]

서버 A 수집기 설정(`/etc/ops-agent/config.json`)에서 본 항목:

| 항목 | 내용 | 주기 |
|---|---|---|
| units 12 | udt-backend, diary-backend, readyhae-backend, nginx, postgresql, redis, 메일 5종, fail2ban | 60초 |
| probes 3 | UDJ `127.0.0.1:8000/api/meta`, 기록해 `:8100/api/health`, 준비해 `:8400/api/health` | 60초 |
| logs 4 | nginx access 로그(udt·diary·readyhae·webmail) → 요청 수·4xx·5xx·경로 | 60초 |
| errors | systemd 저널의 **Python Traceback 을 서명(sha1)으로 묶음**, 샘플 최대 8000자, **토큰·비밀번호·JWT·Authorization 마스킹** | 60초 |
| backups 5 | UDJ·기록해·준비해 DB 백업, 메일함, 강사잇다 서버 밖 사본 (26시간 넘으면 경고) | 600초 |
| stats/tasks/accounts/sales | `psql` **읽기 전용 트랜잭션 + 8초 제한**으로 집계 | 600초 |

- 허브 DB 의 `errors` 표: `sig, platform, unit, title, where_, sample, count, first_at, last_at, status(open/resolved/muted)`.
  → **AI 분석의 입력으로 딱 맞다.** 이미 묶이고 마스킹된 오류다.
- `error_hits`(31일), `incidents`(장애 열림·닫힘·ack), 서버 스냅샷도 있다.
- 지금은 이 자료를 **사람 세션(쿠키)으로만** 읽을 수 있다. Guardian 이 읽으려면 토큰으로 인증하는 **읽기 전용 API** 를 새로 열어야 한다.

### 마스킹의 한계 [확인 필요]

- 마스킹은 토큰·비밀번호류만 가린다. Traceback 안에 **학생 이름·전화번호·이메일·일지 내용** 같은 이용자 데이터가 찍히는 경우는 가리지 않는다.
- 따라서 Claude 로 보내기 전에 Guardian 쪽에서 **2차 개인정보 가림(전화·이메일·주민번호 형식·한글 이름 후보)** 을 한 번 더 해야 한다(SECURITY_ASSESSMENT.md).

---

## 6. 외부 연동 API [확인]

| 엔드포인트 | 방향 | 인증 | 지금 용도 | Guardian 에 쓸 수 있나 |
|---|---|---|---|---|
| `POST /api/agent/report` | 수집기 → 허브 | Bearer(`OPS_AGENT_TOKENS`, 서버별) | 60초 보고(gzip JSON) | 쓰지 않음(수집기 전용) |
| `POST /api/event/task` | 서비스 → 허브 | Bearer(`OPS_EVENT_TOKENS`, 플랫폼별) | '문의하기' 즉시 알림. `kind` 는 `contact` 만 받음, 알림 종류는 `request` 로 고정 | **본떠서 새로 만들기** 권장 |
| `bridge.py` → 각 서비스 `/api/ops-bridge/...` | 허브 → 서비스 | Bearer(`OPS_BRIDGE_TOKEN`), **127.0.0.1 에서 바로 온 요청만**, `hmac.compare_digest` | 문의 답변·처리 | **승인 결과 콜백의 본보기** |

- `/api/event/task` 를 그대로 재사용하기는 어렵다. kind 별 알림 종류 대응을 새로 넣어야 한다. 그래서 `POST /api/event/ai` 를 따로 만드는 편이 깔끔하다.
- `bridge` 방식은 "토큰 + 루프백 전용 + nginx 경유 차단"을 겹쳐 쓴다. 서비스 쪽 창구의 보안 모범으로 쓸 만하다.

---

## 7. 사람 승인 흐름을 붙일 수 있는가 — **붙이기 쉽다** [확인]

비슷한 흐름이 이미 세 개 있다.

1. **문의 처리**: 알림을 누르면 `/inquiry/{pid}/{id}` 가 열린다 → 버튼을 누르면 bridge 로 서비스를 부르고, `inquiry_log` 에 누가·무엇을 했는지 남기고, 할 일을 닫는다.
2. **장애 확인(ack)**: 한 번만 할 수 있고, 누가·언제 했는지 남긴다.
3. **오류 상태 바꾸기**: open / resolved / muted 상태와 바꾼 사람·시각을 남긴다.

### 제안하는 승인 구성 (다음 단계에서 구현)

- 운영실 새 표 `approvals`: `id, guardian_id, platform, kind, title, summary, diff_url, risk, status(pending/approved/rejected/expired), requested_at, expires_at, decided_by, decided_at, reason`
- 새 API
  - `POST /api/event/ai`: Guardian 이 승인 요청을 만든다(Bearer, 새 토큰 `OPS_AI_TOKEN`, `hmac.compare_digest` 로 비교)
  - `GET /api/approvals`, `GET /api/approvals/{id}`
  - `POST /api/approvals/{id}/decide`: `require_owner` + 인증번호 재확인
  - Guardian 콜백: bridge 방식을 본떠 서버 사이 Bearer 로 보낸다. 또는 Guardian 이 결과를 물어 가게(폴링) 한다.
- 화면: 새 탭 'AI'. 분석 요약, 바뀔 파일과 diff, 시험 결과, 위험도, [승인]·[거부]·[보류] 버튼.
- 푸시 알림 안에 직접 승인 버튼을 다는 기능은 없다. **앱 화면에서만 승인**하게 하는 편이 실수도 막아 준다.

---

## 8. 보안 관찰 [확인]

**좋은 점**
- 127.0.0.1 바인딩, 문서 화면(/docs) 끔, nosniff·X-Frame-Options·no-store 머리글
- CORS 를 열지 않음(같은 출처만), 세션·초대·인증번호는 해시로 저장
- 전용 사용자 `ops` 로 실행하고 systemd 보호 설정을 씀

**보완할 점** (이번 단계에서는 고치지 않음)

| # | 내용 | Guardian 과의 관계 |
|---|---|---|
| O1 | 수집기·이벤트 토큰을 dict 조회로 비교한다(상수 시간 비교가 아님) | 새 AI 엔드포인트는 `hmac.compare_digest` 를 쓸 것 |
| O2 | `/api/agent/report`·`/api/event/task` 가 공개 nginx 로 열려 있고, 토큰이 틀린 요청에 횟수 제한이 없다 | 새 엔드포인트는 서버 IP 허용 목록 + 횟수 제한을 둘 것 |
| O3 | gzip 을 먼저 풀고 나서 크기를 본다(압축 폭탄 가능성. 인증 뒤라 위험은 낮음) | 새 엔드포인트는 압축을 받지 않거나 스트림으로 제한할 것 |
| O4 | `ops-agent` 가 root 로 돌고 `/root/hs-portal/backend/.env` 의 SENS 키를 읽는다 | 수집기 기능을 넓힐 때 권한 범위를 넓히지 말 것 |
| O5 | `ops.db` 파일 권한이 644 다(서버 안 다른 계정이 읽을 수 있음) | 승인 기록이 들어가면 600 권장 |
| O6 | member 도 업무성 쓰기를 모두 할 수 있다 | 배포 승인은 owner 전용 |
| O7 | CSP 머리글 없음 | diff 를 화면에 보여 줄 때 XSS 가 나지 않도록 텍스트로만 그릴 것 |
| O8 | **`ops/` 폴더 전체가 git 에 한 번도 커밋되지 않았다**(`?? ops/`) | 운영실을 고치기 전에 지금 운영본 기준으로 먼저 커밋해야 한다 |

---

## 9. 결론

| 질문 | 답 |
|---|---|
| 운영실 인증을 Guardian 승인에 쓸 수 있나 | **예.** 휴대폰 인증 + 초대제 + owner 역할. 승인 때 다시 인증하는 단계만 더하면 된다 |
| 알림을 Guardian 이 쓸 수 있나 | **예.** 알림 종류 2개 + 수신 엔드포인트 1개만 더하면 된다 |
| 오류 원자료를 Guardian 이 받을 수 있나 | **예.** `errors` 표가 이미 묶이고 마스킹돼 있다. 읽기 전용 토큰 API 를 새로 열어야 한다 |
| 운영실이 Guardian 역할까지 해야 하나 | **아니오.** worker 1개·SQLite·400MB 제한 구조다. Claude 호출, 저장소 복제, 테스트 실행은 운영실 밖(중앙 서버)에서 하는 것이 맞다 |

## 10. 확인이 필요한 사항

| # | 내용 |
|---|---|
| R1 | 운영실 시험 19개가 지금 운영본 기준으로 통과하는지 (마지막 캐시상 통과, 직접 실행은 안 함) |
| R2 | 대표 외 승인자가 필요한지 (강승구 선생님에게 승인 권한을 줄지) — **대표 결정** |
| R3 | Guardian 이 오류 샘플을 Claude 로 보내도 되는 범위 — **대표 결정**(SECURITY_ASSESSMENT.md §4) |
| R4 | 운영 `ops.db` 의 errors 표에 실제로 이용자 개인정보가 섞여 있는지 (이번엔 DB 를 열지 않음) |
