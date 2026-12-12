# MONITORING_AGENT_GUIDE — 서비스 모니터링 SDK 붙이는 법

- 작성일: 2026-12-01 · SDK 0.3.0
- Python SDK: `sdk/python/guardian_monitor/` (FastAPI·Starlette, Python 3.10+, **표준 라이브러리만** — requirements 를 바꾸지 않음)
- 브라우저 SDK: `sdk/js/guardian-browser.js` (ES 모듈, 의존성 없음, gzip 3.1 KB)
- 시범 연동 예: `pilot/readyhae/readyhae-guardian.patch` (준비해 원본에는 **아직 적용하지 않음**)

## 1. 무엇을 모으나

| 구분 | 잡는 것 | 어떻게 |
|---|---|---|
| 서버 | 처리 안 된 예외, HTTP 5xx, 처리 시간 초과(기본 10초), 백그라운드 작업 예외 | ASGI 미들웨어(예외는 기록 후 **그대로 다시 던짐** → 응답 그대로) |
| 서버 | DB 연결 실패, 느린 쿼리(2초+, SQL 본문은 안 보냄), 1분마다 DB 확인(`SELECT 1`, 5초 제한) | SQLAlchemy 이벤트 |
| 서버 | 외부 API 실패(연결 실패·시간 초과·5xx) | `requests.Session.send` 를 감싸 보기만(예외 그대로) |
| 서버 | ERROR 로그, 스레드 예외 | logging 핸들러, `threading.excepthook` |
| 서버 | 요청 수·4xx·5xx·p50/p95/max 응답 시간·느린 경로 | 미들웨어, 1분마다 보고 |
| 서버 | CPU·메모리·디스크·프로세스 RSS·load | Linux `/proc` 만. 그 밖 OS 는 디스크만 읽고 나머지는 "수집 불가 + 이유" |
| 화면 | JS 오류, 처리 안 된 Promise, React 렌더링 오류(ErrorBoundary), 화면 파일(script·css) 로딩 실패, 로딩 8초 뒤 빈 화면, API 요청 실패(0·4xx·5xx) | 브라우저 SDK |

## 2. 서버에 붙이기 (FastAPI)

1. SDK 폴더를 서비스 앱 안에 복사: `readyhae-backend/app/guardian_monitor/` (배포 zip 의 `app/` 에 같이 들어감)
2. `app/main.py` 맨 끝에:

```python
from .guardian_monitor import setup_guardian  # noqa: E402

setup_guardian(app, engine=engine)
```

3. 서버 `.env` 에(값은 Guardian 관리자 화면 → 서비스 → 수집 키 발급):

| 이름 | 필수 | 뜻 |
|---|---|---|
| `GUARDIAN_INGEST_URL` | ✔ | 예 `https://guardian.○○.kr` |
| `GUARDIAN_KEY_ID` | ✔ | 수집 키 id |
| `GUARDIAN_KEY_SECRET` | ✔ | 수집 키 비밀값(32자 이상). **서버 환경 변수에만** |
| `GUARDIAN_RELEASE` | | 배포 버전(예 `readyhae-2026.12.01`) |
| `GUARDIAN_SERVICE`, `GUARDIAN_ENVIRONMENT` | | 표시용(실제 서비스·환경은 키가 정함) |
| `GUARDIAN_HOST_LABEL` | | 화면에 보일 서버 이름(호스트명을 보내지 않음) |
| `GUARDIAN_ENABLED=0` | | 끄기(값을 지우는 것과 같음) |
| `GUARDIAN_FLUSH_SECONDS` | | 기본 5 — 모았다가 보내는 간격 |
| `GUARDIAN_STATUS_SECONDS` | | 기본 60 — 상태 보고 간격 |
| `GUARDIAN_TIMEOUT_SECONDS` | | 기본 3 — 한 번 보낼 때 기다리는 시간(요청 흐름과 무관) |
| `GUARDIAN_MAX_EVENTS_PER_MINUTE` | | 기본 300 — 프로세스당 서로 다른 새 오류 상한(같은 오류는 합쳐서 횟수만) |
| `GUARDIAN_SLOW_REQUEST_MS` | | 기본 10000 — 처리 시간 초과로 볼 시간 |
| `GUARDIAN_BUFFER_DIR` | | 임시 저장 폴더(기본 시스템 임시 폴더/guardian-buffer-<서비스>). 권한 700, 파일 600 |
| `GUARDIAN_BUFFER_MAX_MB` | | 기본 5 — 넘으면 오래된 것부터 지움 |
| `GUARDIAN_CLIENT_ERRORS=0` | | 브라우저 오류 창구 끄기 |
| `GUARDIAN_CLIENT_ERRORS_PER_IP_MINUTE` | | 기본 30 |
| `GUARDIAN_ALLOWED_ORIGINS` | | 브라우저 창구에서 Host 말고 더 허용할 출처(쉼표) |

- **필수 세 값이 없으면 SDK 는 아무것도 붙이지 않는다**(미들웨어·스레드 없음, 지금과 똑같이 동작). 붙이는 중 무슨 일이 생겨도 예외를 밖으로 던지지 않는다(서비스 시작을 막지 않음).
- gunicorn worker 마다 SDK 스레드 1개(`guardian-monitor`)와, DB 확인 때 잠깐 쓰는 스레드 1개가 생긴다. fork 뒤에는 그 worker 에서 새로 시작한다.
- 같은 서버의 여러 worker 가 같은 임시 저장 폴더를 쓴다. 다시 보낼 때 파일 이름을 바꿔 '가져감' 표시를 해 겹치지 않는다.

## 3. 화면에 붙이기 (React)

1. `sdk/js/guardian-browser.js` 를 `src/guardian/guardian-browser.js` 로 복사
2. `src/main.jsx`:

```jsx
import { createErrorBoundary, init as initGuardian } from "./guardian/guardian-browser.js";
initGuardian({ enabled: import.meta.env.VITE_GUARDIAN === "1", release: import.meta.env.VITE_RELEASE || "" });
const GuardianBoundary = createErrorBoundary(React);
// <GuardianBoundary boundary="root"><App /></GuardianBoundary>
```

3. `src/api.js` 의 fetch 실패·`!res.ok` 자리에 `reportApiFailure({ method, path: url.pathname, status, ms })`
4. 빌드: `VITE_GUARDIAN=1 VITE_RELEASE=web-2026.12.01 npm run build` (이 값이 없으면 SDK 는 꺼짐)

- 화면에는 **키가 없다.** 같은 주소의 서버 창구(`/api/_guardian/client-errors`)로만 보낸다.
- ErrorBoundary 는 기본으로 **아무것도 그리지 않는다**(= 경계가 없을 때 React 가 화면을 비우는 지금 동작과 같음). 안내 문구를 띄우려면 `fallback` 을 준다(대표 결정 사항).
- 같은 오류는 합쳐서 `count`, 분당 10건·페이지당 50건 상한, 3초마다 묶어 보냄, 페이지를 떠날 때 `sendBeacon`. 서버가 429·5xx 면 `localStorage`(`guardian_pending`)에 20건·30 KB 까지 두었다가 다음에 보냄.
- 입력값·쿠키·localStorage 값은 모으지 않는다. 화면 경로는 숫자·UUID 를 `{id}` 로 바꾼다.

## 4. 중앙이 멈췄을 때 (시험으로 확인)

```
요청 흐름 ──capture()──► 메모리(같은 오류는 합침, 최대 500종)    ← 여기까지만 요청 안에서(예외 1건 약 0.1 ms)
                              │ 5초마다(별도 스레드)
                              ▼
                        가림·스택 정리 → 서명 → POST(3초 제한)
                              │ 429·5xx·연결 실패
                              ▼
                        디스크 임시 저장(5 MB 상한) + 쉬기(5→10→…→최대 300초, 그동안 네트워크 안 씀)
                              │ 성공하면
                              ▼
                        임시 저장분을 5개씩 다시 보냄(같은 event_id → 서버가 중복을 걸러 냄), 2일 지난 것은 버림
```

## 5. 최소 권한

| 항목 | 내용 |
|---|---|
| 키 | 서비스·환경마다 따로 발급. 한 키로는 그 서비스·그 환경에만 쓸 수 있고, 조회는 못 함(수집 API 는 쓰기만) |
| 서버 접근 | SDK 는 Guardian 의 수집 API 하나로만 나간다(시스템 프록시 설정을 타지 않음). 들어오는 포트를 열지 않는다 |
| 파일 | 임시 저장 폴더 하나만 씀(700/600) |
| 권한 | 서비스 프로세스 권한 그대로(지금 준비해는 root 로 돎 — SDK 가 권한을 더 요구하지는 않음. 서비스 전용 계정은 SECURITY_ASSESSMENT E4) |
| Guardian 쪽 nginx | `/api/ingest/` 는 서비스 서버 IP 만 허용(`deploy/nginx/guardian.host.conf.example`) |

## 6. 끄기·되돌리기

- 바로 끄기: `.env` 에서 `GUARDIAN_ENABLED=0` 또는 세 값 삭제 → 서비스 재시작. 코드 변경 없이 원래 동작.
- Guardian 쪽에서 끄기: 설정 `ingest_enabled=false`(503 → SDK 는 임시 저장), 또는 그 서비스 수집 키 삭제(401 → SDK 는 버림).
- 완전히 되돌리기: 패치를 되돌리고(`git apply -R`) `app/guardian_monitor/`·`src/guardian/` 삭제.

## 7. 시험 사본에서 직접 확인하는 법(로컬)

```powershell
cd uds-ai-guardian
backend\.venv\Scripts\python pilot\testbed.py pg-start     # 시험 사본 전용 PostgreSQL 56432
backend\.venv\Scripts\python pilot\testbed.py register     # 로컬 Guardian 에 readyhae·수집 키 → .local/testbed/testbed.env
backend\.venv\Scripts\python pilot\testbed.py run-udj      # 다른 창
backend\.venv\Scripts\python pilot\testbed.py run-api      # 다른 창(SDK 켬, 8401)
# 화면: .local/testbed/frontend-readyhae 에서 VITE_GUARDIAN=1 VITE_GUARDIAN_TESTBED=1 npx vite build → launch.json 'readyhae-testbed-web'(5190)
backend\.venv\Scripts\python pilot\scenarios.py groups     # Guardian 에 들어온 묶음
```
- `run-api` 가 Windows 에서 가끔 바로 끝나면(os.execve) TEST_REPORT §3.4 의 직접 실행 명령을 쓴다.
