# Phase 0 — 환경 진단 (2026-12-05)

실제로 확인한 것만 적었습니다. 확인하지 못한 것은 "미확인"으로 표시합니다.

## 1. 작업 위치와 저장소

| 항목 | 확인 결과 |
|---|---|
| 작업 폴더 | `C:\Users\user\clwork` (새 시스템은 `clwork/ai-workforce/`에 따로 둠) |
| OS | Windows 11 Pro 10.0.26300 |
| git | `clwork` 자체가 저장소. 현재 브랜치 `lms-initial`, 커밋 안 된 변경 57개 |
| `main` 과의 차이 | `main` 은 `lms-initial` 보다 커밋 27개 뒤 |
| 서비스 코드 | `hs-portal/` 아래(UDJ `frontend`·`backend`, 출근해 `chulgeun-backend`·`frontend-chulgeun`, 준비해 `readyhae-*`, 기록해 `diary-*`·`frontend-journal` 등). **별도 저장소가 아니라 clwork 저장소의 하위 폴더** |

**위험(중요):** 운영에 나간 기능 중 여럿이 아직 커밋되지 않은 상태입니다(작업 트리에만 있음). AI 직원은 업무마다
`git worktree`(기본 브랜치에서 갈라짐)에서 고치므로, 지금 상태로 프로젝트를 등록하면 **운영과 다른 옛 코드**를 고치게 됩니다.
그래서 이번 작업에서는 프로젝트를 등록하지 않았습니다. 등록 전에 사람이 할 일:

1. 현재 작업 트리를 커밋해 기준 브랜치를 만든다(예: `ops-baseline`).
2. `config/projects.yaml` 의 `default_branch` 를 그 브랜치로 적는다.

## 2. 도구

| 도구 | 버전 / 상태 |
|---|---|
| Claude Code CLI | 2.1.336 (`claude --version`) |
| CLI 인증 | `claude auth status` → `loggedIn: false`, `ANTHROPIC_API_KEY` 없음 → **직원 실제 호출 불가** (12-05 17:33 claude.ai 로그인 → 9명 실제 호출 ok) |
| Python | 3.13.15 (새 venv: `ai-workforce/backend/.venv`) |
| Node / npm | 24.21.0 / 11.19.0 |
| Claude Agent SDK(Python) | 설치 안 됨 → 사용하지 않음. CLI 를 하위 프로세스로 부르는 방식 선택 |

## 3. Claude Code 기능 검증(설치 버전 기준)

`claude --help` 와 실제 호출로 확인:

- `-p --output-format stream-json --verbose`: 줄 단위 JSON(`system/init`, `assistant`, `result`) — 사용
- `--agent <이름>`: `.claude/agents/<이름>.md` 정의로 세션 실행. 실제 호출의 `init` 이벤트에서
  `document-manager` 정의의 `tools: Read`, `model: haiku` 가 적용된 것(`"tools":["Read"]`, `claude-haiku-5-5`)을 확인
- `--agents <json>`: 다른 폴더(worktree)에서도 같은 정의를 쓰기 위해 사용
- `--allowedTools` / `--disallowedTools` / `--permission-mode`: 직원별 최소 권한에 사용
- `claude auth status`: JSON 으로 로그인 여부 확인 가능 — 시스템이 실행 전에 확인
- 정의 파일 다시 읽기: `claude -p` 는 실행마다 정의 파일을 새로 읽으므로 채용 후 재시작이 필요 없음
  (단, 실제 로그인 상태에서 새 직원 호출로 확인하는 것은 **미확인** — 로그인 후 `python -m app.cli agents --verify all`)
- 실제 업무 호출 결과: **"Not logged in · Please run /login"** → 시스템은 이것을 감지해 업무를 `BLOCKED` 로 둠

## 4. 기존 스택(재사용한 것)

`clwork/ai-classroom` 이 FastAPI + SQLAlchemy 2 + React 19 + Vite + TypeScript 구조여서 같은 계열을 썼습니다.
기존 서비스 코드와 DB 는 건드리지 않았고, 새 시스템은 자기 SQLite(`ai-workforce/data/workforce.db`)만 씁니다.

## 5. Google 문서

- 이 세션의 Google Docs 커넥터로 문서를 **읽기만** 했습니다(쓰기 없음). revision `AIABs59w2-DTs4aF…`
- 구조: 탭 여러 개. 날짜별 요청은 **탭 제목** `12월5일 요청사항` 으로 존재. 그 안에
  - `한눈에 보기`(제목3) 아래 글머리표 4줄 = 요청 항목
  - `1.`~`4.` 제목2 절 = 상세 설명
  - **요약 순서와 상세 순서가 다름**(요약 2번째 '고민 게시판'이 상세 3번). 그래서 순서가 아니라 글자 유사도로 짝지음
- 시스템 자체 OAuth: 클라이언트 파일 없음 → **미설정**. 읽기·취소선·댓글 실제 시험은 **미실행**
- 문서에 이미 다른 용도의 탭이 많습니다(업무처리 확인탭, 운영 배포 기록 등). 파서는 날짜+요청 탭/제목만 섹션으로 봅니다.
  '업무처리 확인탭'의 `11월 지훈 작업 요청 정리`(일 없음)는 섹션으로 잡히지 않는 것을 확인했습니다.

## 6. DRY RUN 결과(실제 문서 JSON, 코드·문서 수정 없음)

| # | 요청 | 분류(규칙 추정) | 담당 제안 | 프로젝트 |
|---|---|---|---|---|
| 1 | [출근해 · 교사] 한 주 체크 표를 이번 달 금요일 수만큼 칸으로 | UI/UX | frontend-developer | '출근해' 미등록 |
| 2 | [출근해 · 고민 게시판] 담당 선생님 코멘트 | 기능 개발 | planner | '출근해' 미등록 |
| 3 | [출근해 · 학생] 탭마다 내가 쓴 기록 모아 보기 | 기능 개발 | planner | '출근해' 미등록 |
| 4 | [우동직 · 학교 찾기] 결과 목록 클릭 많은 순 정렬 | 데이터 | backend-developer | '우동직' 미등록 |

실제 배정은 팀장 직원 분석 뒤에 정해집니다(로그인 후). 위험: 프로젝트 미등록 → 코드 수정 단계는 `BLOCKED`.

## 7. 실행 방식 선택

- Windows → 예약 실행은 백엔드 서버 안의 반복 확인(기본 10분, 2026-12-05 변경). 서버 없이 쓸 때만 **Windows 작업 스케줄러**(`scripts/register_windows_task.ps1`, 매일 한 번). Linux 는 systemd timer 예시 제공
- Claude Code 자체 예약(클라우드 routine)은 로컬 저장소·로컬 DB 접근이 보장되지 않아 쓰지 않음
- 실시간: FastAPI WebSocket + `/api/events?after=` 로 놓친 이벤트 복구

## 8. 사용자가 해야 할 설정

1. 터미널에서 `claude auth login` (또는 `ANTHROPIC_API_KEY`)
2. Google Cloud OAuth 클라이언트(데스크톱 앱) 파일을 `ai-workforce/data/secrets/google_client_secret.json` 에 두고 `python -m app.cli auth-google`
3. 기준 브랜치 커밋 후 `config/projects.yaml` 작성
4. 화면 '시스템 설정'에서 토글을 하나씩 켬
