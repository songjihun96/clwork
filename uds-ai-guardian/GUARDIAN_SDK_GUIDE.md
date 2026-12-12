# GUARDIAN_SDK_GUIDE — 공통 모니터링 SDK·수집 API (PHASE 10)

- 갱신: 2026-12-02. 자세한 붙이는 법(FastAPI·React 단계별)은 [MONITORING_AGENT_GUIDE.md](MONITORING_AGENT_GUIDE.md), 수집 API 규격은 [ERROR_COLLECTION_API.md](ERROR_COLLECTION_API.md).
- 원칙: **Guardian 이 멈춰도 서비스는 그대로 동작**한다. SDK 는 예외를 밖으로 던지지 않고, 메모리·디스크(최대 5 MB)에 두었다가 나중에 보낸다.
- 규격은 프레임워크와 무관한 **HTTP + JSON + HMAC 서명**이다. 아래 SDK 가 없는 환경(Android·iOS·다른 언어)도 §5 규격대로 보내면 된다.

## 1. 무엇을 지원하나

| 환경 | 상태 | 파일 | 확인 |
|---|---|---|---|
| Python 3.10+ / FastAPI·Starlette | ✅ 구현·시험 | `sdk/python/guardian_monitor/` (표준 라이브러리만) | 단위 시험 19개 통과(이번에 연결 시험 1개 추가), 준비해 시험 사본 실제 연동 |
| 다른 Python 서버(Flask·Django·작업자) | ✅ 수동 API | `init()` + `capture_exception()` | 단위 시험 |
| 브라우저 JavaScript | ✅ 구현·시험 | `sdk/js/guardian-browser.js` (의존성 없음, gzip 3.1 KB) | 시험 3개 + 시범 C1 |
| TypeScript | ✅ 타입 선언 | `sdk/js/guardian-browser.d.ts` | 선언만(런타임은 JS 와 같음) |
| React | ✅ ErrorBoundary | `createErrorBoundary(React)` — React 버전에 묶이지 않음 | 시범 C2 |
| Android·iOS(Flutter 앱 등) | ⚠️ **규격만** | §5 HTTP 규격 | SDK 없음·미시험. 앱은 키를 가질 수 없으므로 **서비스 서버 중계(§4)** 를 써야 함 |

## 2. 서버(Python) — 3줄

```python
# 서비스 main.py 맨 끝 (sdk/python/guardian_monitor 를 app/guardian_monitor 로 복사)
from .guardian_monitor import setup_guardian
setup_guardian(app, engine=engine)
```

환경 변수(서비스 서버 `.env` 에만): `GUARDIAN_INGEST_URL`, `GUARDIAN_KEY_ID`, `GUARDIAN_KEY_SECRET` — 셋 중 하나라도 없으면 SDK 는 아무것도 붙이지 않는다(지금과 똑같이 동작). 선택: `GUARDIAN_RELEASE`, `GUARDIAN_ENVIRONMENT`, `GUARDIAN_ENABLED=0`(끄기).

자동으로 모으는 것: 처리 못 한 예외·5xx·느린 요청, DB 연결 오류·느린 쿼리(SQLAlchemy), 외부 API 실패(requests), ERROR 로그, 백그라운드 작업 예외, 1분마다 상태(요청 수·p50/p95·DB 확인·자원).

## 3. 연결 시험(새로 추가)

```powershell
# 서비스 서버에서, 서비스와 같은 환경 변수로
python -m guardian_monitor check
```

`{"ok": true, "status": 202, "detail": "받음"}` 이면 연결됨. Guardian 화면 → 서비스 → **연결 점검** 의 '시험 이벤트' 항목이 정상으로 바뀐다(오류 묶음은 만들지 않음). 실패 때 `detail`: `키가 맞지 않음(401)` · `허용되지 않은 키·주소(403)` · `연결 실패(주소·네트워크)` · `설정 없음·형식 오류`.
코드에서: `from guardian_monitor import send_test_event; send_test_event()`.

시험 결과(2026-12-02, 로컬 Guardian): UDJ·기록해 키 → 202 받음, 틀린 키 → 401, 없는 주소 → 0(연결 실패).

## 4. 화면(React) — 키 없이

```jsx
import { createErrorBoundary, init as initGuardian } from "./guardian/guardian-browser.js";
initGuardian({ enabled: import.meta.env.VITE_GUARDIAN === "1", release: import.meta.env.VITE_RELEASE || "" });
const GuardianBoundary = createErrorBoundary(React);
// <GuardianBoundary boundary="root"><App /></GuardianBoundary>
```

화면은 **같은 주소의 서비스 서버** `/api/_guardian/client-errors` 로만 보낸다. 서버 SDK 가 서명해서 Guardian 에 넘긴다(화면에 키가 없음). 다른 사이트에서 보낸 것(Origin 다름)은 403 — 시범 C1·C2 에서 확인. API 실패는 `reportApiFailure({method, path, status, ms})`.

## 5. 다른 언어·앱용 HTTP 규격(요약)

| 항목 | 값 |
|---|---|
| 주소 | `POST {GUARDIAN}/api/ingest/v1/events` (`status`·`health`·`resources` 도 같은 방식) |
| 머리글 | `X-Guardian-Key`(키 id), `X-Guardian-Timestamp`(초), `X-Guardian-Nonce`(16바이트 이상 무작위), `X-Guardian-Signature` |
| 서명 | `HMAC-SHA256(secret, ts + "\n" + nonce + "\n" + "POST" + "\n" + path + "\n" + sha256hex(body))` 의 hex |
| 본문 | `{"sdk": "이름/버전", "instance_key": "무작위 8~64자", "release": "", "events": [ {event_id(uuid), occurred_at(ISO), source(backend/frontend), kind, error_type, message, stacktrace, location, request_method, request_path, http_status, processing_ms, occurrence_count, metadata{…}} ]}` — 모르는 칸은 422 |
| 응답 | 202 받음 · 401 서명·키 · 403 키 범위 · 413 너무 큼 · 422 형식 · 429 분당 상한(Retry-After) · 503 큐 적체(Retry-After) |
| 재시도 | 0·429·5xx 만 다시 보냄(같은 event_id → 서버가 중복을 걸러 냄, 시범 C7). 401·403·422 는 버림 |
| 가림 | 보내기 전에 이메일·전화·주민번호·카드·토큰을 가린다(`sdk/privacy_vectors.json` 의 시험 벡터를 통과해야 함). 서버도 한 번 더 가린다 |

**앱(Android·iOS)**: 앱에 수집 키를 넣으면 누구나 꺼낼 수 있다 → 앱은 자기 서비스 서버의 중계 창구로 보내고, 서버가 서명한다(브라우저와 같은 구조). Flutter 용 중계 클라이언트는 아직 없음(NOT_STARTED).

## 6. 서비스별 설정(Guardian 화면 → 서비스 → AI·수집 설정)

| 설정 | 뜻 |
|---|---|
| 오류 수집 켬/끔 | 끄면 받기는 하되 저장하지 않음(통계에 '설정으로 거름') |
| 최소 심각도 | 이보다 낮은 것은 저장 안 함 |
| 무시할 오류 종류·경로 | 예: 알려진 무해한 오류 |
| 추가 가림 낱말 | 공통 가림 다음에 글자 그대로 `[가림]` (학교 이름 등). 정규식은 받지 않음(느린 정규식 공격 방지) |
| 지울 metadata 키 | 서비스가 보내는 부가 정보 중 버릴 것 |

모두 '더 엄격하게'만 된다 — 공통 가림을 끌 수는 없다.

## 7. 세 서비스 패치(원본 미적용)

| 서비스 | 패치 | 원본에 적용 가능? | 사본에서 기존 시험 |
|---|---|---|---|
| 준비해 | `pilot/readyhae/readyhae-guardian.patch` | (PHASE 3 확인) | 시험 사본에서 운영 중 |
| UDJ | `pilot/udj/udj-guardian.patch` (줄 추가만) | `git apply --check` 통과 | 회귀 110개: SDK 없음·있음 결과 같음 |
| 기록해 | `pilot/diary/diary-guardian.patch` (줄 추가만) | `git apply --check` 통과 | 회귀 33 통과·1 실패(PDF 글꼴, 환경 차이) — SDK 없음·있음 결과 같음 |

적용·배포는 서비스 원본 변경이라 **대표 승인 뒤**. SDK 폴더 복사(`app/guardian_monitor`, `src/guardian/guardian-browser.js`)도 함께.
