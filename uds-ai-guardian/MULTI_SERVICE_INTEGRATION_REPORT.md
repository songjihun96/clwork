# MULTI_SERVICE_INTEGRATION_REPORT — UDJ·기록해·준비해 연결

- 2026-12-02, 이 PC 의 로컬 Guardian. 운영에는 아무것도 붙이지 않았다.

## 1. 실제 구조 조사(확인한 것만)

| 항목 | UDJ | 기록해 | 준비해 |
|---|---|---|---|
| 저장소 | clwork(git) 안 `hs-portal/backend`·`frontend` | `hs-portal/diary-backend`·`frontend-journal` | `hs-portal/readyhae-backend`·`frontend-readyhae` |
| 운영 | 서버 A `/root/hs-portal/backend`, udt-backend 8000 | diary-backend 8100 | readyhae-backend 8400 |
| 배포 방식 | zip + 수동/GUI 도구, 백업 tar | 같음 | 수동, 작업별 백업 |
| 기존 시험 | `tests/regress.py` 등 42개 파일 | 51개(개인정보 `priv`·결제 등) | 10개 |
| AI 사용 | 진로 챗봇(Anthropic SDK) | 자체 llm.py(동의 필요) | 없음 |

(SERVICE_COMPATIBILITY.md 의 1단계 조사 + 이번에 로컬 저장소 다시 확인. 운영 서버는 이번에 접속하지 않음.)

## 2. 분리(서로 침범하지 않음)

| 무엇 | 어떻게 |
|---|---|
| 데이터 | Guardian 표마다 service_id. 서비스 DB 에는 접근하지 않음(SDK 가 가린 오류·상태만 받음) |
| 인증 | 수집 키 = 서비스·환경 하나. 이번 시험: UDJ 키로 보낸 것은 UDJ 로만, 기록해 키는 기록해로만 |
| 사용자 권한 | 관리자별 서비스 보기/관리 권한, 화면·API 모두 볼 수 있는 서비스만(시험) |
| 코드 | 서비스마다 별도 저장소 사본(`.local/repos/udj·diary·readyhae`), 브랜치 `guardian/fix/{service}/…`, 작업 폴더도 서비스별 |
| 운영 환경 | 배포 대상·에이전트 키 서비스별(지금은 준비해 스테이징만) |
| AI | 서비스별 정책: 준비해 분석·수정 / UDJ 분석만 / 기록해 금지 |

## 3. 이번에 한 일

| 단계 | UDJ | 기록해 | 준비해 |
|---|---|---|---|
| 프로필 | `udj.json`(보호 경로 11·수정 끔) | `diary.json`(시험 3개 추가, AI 금지) | `readyhae.json` |
| 저장소 사본 | 252 파일(비밀 0) | 167 파일(비밀 0) | 12-01 운영본 읽기 복사 |
| 시험 환경(전용 venv) | `.local/venvs/udj` | `.local/venvs/diary` | 시험 사본 venv |
| 시험 환경 점검(기준 커밋) | PASS 6 · FAIL 0 · BLOCKED 1(회원가입 시험 없음) · N/A 5 — 회귀 110 OK | PASS 8 · FAIL 2 · BLOCKED 1 · N/A 4 — 회귀 PDF 1 실패(글꼴) | PASS 20 · FAIL 1(dormant) · BLOCKED 1 · N/A 5 |
| SDK 패치 | `pilot/udj/udj-guardian.patch` | `pilot/diary/diary-guardian.patch` | `pilot/readyhae/…` |
| 원본에 적용 가능? | `git apply --check` ✅(확인만) | ✅(확인만) | (12-01) |
| 사본 브랜치에서 SDK 붙이고 기존 시험 | 없음·있음 둘 다 110 OK(같음) | 둘 다 33 OK·1 FAIL(pdf, 같음) | 시험 사본 운영 |
| 실제 전송 | 연결 시험 202 | 연결 시험 202 + 회귀 중 503 2건 수집 | 운영 중(시범) |
| 연결 점검(화면) | — | 14항목(SDK 보고 '확인'·AI 제공자 '막힘(Mock)'·나머지 정상) | — |

## 4. 발견

1. **시험 의존성 빠짐**: UDJ·기록해 `requirements.txt` 에 시험용 `httpx` 가 없어, 깨끗한 환경에서는 기존 시험이 바로 실패(Starlette TestClient). Guardian 시험 환경에는 따로 설치. 서비스 쪽에 `requirements-dev.txt` 를 두면 좋다(원본 변경이라 제안만).
2. **기록해 PDF 시험은 글꼴 의존**: Windows·글꼴 없는 Linux 에서 실패(운영은 fonts-nanum 설치). Guardian 은 이를 '이전부터 실패'로 표시하므로 수정 판정을 막지 않는다.
3. **사본 기준**: UDJ·기록해 사본은 로컬 작업 트리(미커밋 변경 64·28개 파일 포함)에서 만듦 → 운영본과 다를 수 있음. 실제 수정에 쓰기 전 운영본 읽기 복사로 다시 만들어야 함(승인 필요).
4. 세 서비스가 한 git 저장소에 있다 → Guardian 사본은 서비스 폴더만 담아 서로의 코드가 섞이지 않게 했다.

## 5. 남은 일(승인 필요)

SDK 패치 적용·배포(서비스별) · 운영 수집 키 발급(운영 Guardian 이 생긴 뒤) · 운영본 기준 사본 · UDJ 수정 켜기(1단계 결정: 마지막) · 기록해 AI 허용 여부(방침).
