# 운영 안내

## 앱처럼 쓰기(2026-12-05 설정함)

- 바탕화면·시작 메뉴 **AI Company** 바로가기 → Edge 앱 창으로 http://127.0.0.1:8710 이 열립니다.
  Edge·Chrome 주소창의 '앱 설치' 로 설치해도 됩니다(`manifest.webmanifest`, 아이콘 `scripts/make_icons.py`).
- 백엔드는 Windows **로그인 때 창 없이 자동 시작**(작업 스케줄러 `AIWorkforce-Server`, `scripts/run_server.py`).
  꺼지면 1분 뒤 다시 켬(최대 3번). 로그 `data/logs/server.log`·`server.out.log`.
- 등록/지우기: `powershell -ExecutionPolicy Bypass -File scripts
egister_autostart.ps1 [-Remove]`
- 코드를 고친 뒤: 화면은 `cd frontend; npm run build`, 백엔드는 `Stop-ScheduledTask AIWorkforce-Server; Start-ScheduledTask AIWorkforce-Server`
- 이 작업이 8710 을 쓰고 있으면 개발용 `aiw-backend`(launch.json)는 포트가 겹쳐 뜨지 않습니다 — 개발 땐 작업을 멈추세요.
- Claude CLI 는 PATH 에 없으면 Claude 데스크톱 앱 안의 `claude.exe` 를 찾아 씁니다(`AIW_CLAUDE_BIN` 으로 지정 가능).

## 실행

```powershell
# 백엔드(127.0.0.1:8710)
cd ai-workforce/backend; .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8710
# 화면(개발 서버 5210, /api·/ws 는 8710 으로 프록시)
cd ai-workforce/frontend; npm run dev
# 또는 빌드해서 백엔드 한 포트로: npm run build → http://127.0.0.1:8710
```

DEMO 화면(분리된 `data/demo.db`, 실제 실행 없음, 화면에 'DEMO 데이터' 표시):
`backend/.venv/Scripts/python.exe scripts/run_demo_server.py` + `npm --prefix frontend run dev:demo` → http://localhost:5212

## 명령(`cd backend; .venv\Scripts\python.exe -m app.cli <명령>`)

| 명령 | 하는 일 |
|---|---|
| `dry-run [--doc-json 파일] [--with-agents]` | 문서 읽기·요청 목록·분류·배정 제안·위험만. 업무·코드·문서 안 바뀜 |
| `run-now` | 문서 읽기 → 업무 등록 → **켜진 토글 단계까지** 처리 |
| `retry` | 재시도 횟수 남은 FAILED/BLOCKED 다시 처리 |
| `status` / `report` | 업무·직원 상태 / 오늘 보고서 |
| `auth-google` | OAuth 승인·문서 읽기 확인 |
| `agents [--verify <id\|all>]` | 직원 목록, 실제 호출 검증 |
| `projects` | 프로젝트 연결 상태 |
| `scheduled` | 예약 실행 진입점('예약 실행' 토글 꺼져 있으면 skipped) |

같은 실행이 겹치지 않도록 `data/pipeline.lock`(pid) 잠금을 씁니다. 죽은 프로세스의 잠금은 자동으로 풉니다.

## 문서에 요청 쓰는 법(시스템이 읽는 모양)
- 날짜 탭(예 `12월5일 요청사항`) 또는 탭 안 제목 `12월 6일 요청사항`이 하나의 날짜 묶음.
- 그 안에서 요청으로 읽는 것: '한눈에 보기' 아래 글머리표 → 없으면 제목2(HEADING_2) → 없으면 글머리표 → 없으면 본문 문단.
- **덧붙이기**: 정리된 본문 아래에 `출근해 요청사항`·`[우동직] 추가 요청:`·`추가 요청사항` 같은 줄을 쓰고 그 아래 한 줄에 요청 하나씩
  (글머리표 없어도 됨). 이름 줄의 서비스 이름이 그 요청의 프로젝트가 된다. `✔`·`※`로 시작하는 줄은 메모로 본다.
- 끝난 요청: 취소선, 또는 끝에 `→ 처리함(…)`.
- **모양과 상관없이 달라진 줄**(2026-12-05): 요청 탭이 지난번 읽은 때와 달라지면 달라진 줄만 뽑아 기획 담당이 판단한다 —
  새 요청(업무 등록) · 요구 변경(그 업무 상세에 덧붙이고, 쉬던 업무면 다시 분석) · 설명 보충 · 처리 메모 · 요청 아님.
  이미 업무 항목인 줄·취소선 줄·`✔` 메모 줄은 묻지 않는다. 처음 읽을 때는 비교 기준만 저장한다.
  '업무 자동 분석'이 꺼져 있거나 직원을 못 부르면 판단을 미루고 다음 확인 때 다시 한다(그동안 기준은 그대로).
  결과는 실행 보고서 '[문서에서 달라진 줄]'에 남는다.
- 서버가 띄우는 git·claude 는 창 없이 돈다(`app/winproc.py`) — cmd 창이 떴다 사라지지 않는다.

## 처음 켜는 순서(권장)

1. `claude auth login` → `agents --verify all` 로 9명 실제 호출 확인 (2026-12-05 완료, 9명 ok)
   - Claude 데스크톱 앱 안에서 띄운 백엔드는 앱 쪽 `claude` 를 씁니다. 앱 밖 PowerShell 에서는 `claude` 가 PATH 에 없을 수 있으니
     `$env:AIW_CLAUDE_BIN` 에 `claude.cmd` 전체 경로를 넣고 백엔드를 띄우세요(로그인 정보는 `~/.claude` 라 둘이 같이 씁니다).
2. `auth-google` → `dry-run` 으로 요청 목록 확인
3. 기준 브랜치 커밋 → `config/projects.yaml` → `projects` 로 연결 확인
4. 토글: 문서 자동 읽기 → 업무 자동 분석 → 자동 배정 → (시험 프로젝트로) 코드 자동 수정 → QA → 보안 → 마지막에 Google Docs 자동 업데이트
5. 예약 실행: '예약 실행' 토글만 켜면 된다. 백엔드 서버(로그인 때 자동 시작)가 `schedule_interval_min`(기본 10분, 최소 5분, 설정 화면 '실행 한도'에서 바꿈)마다 문서를 확인한다.
   문서 판(revision)이 그대로고 처리 중 업무 상태도 그대로면 '최근 실행'·보고서를 남기지 않는다. 설정 화면 '문서 자동 확인'에 마지막·다음 확인 시각이 보인다.
   서버 없이 돌릴 때만 `scripts/register_windows_task.ps1`(매일 한 번) — 서버와 함께 쓰면 같은 일을 두 번 하므로 등록하지 않는다.

## 결과물 확인·되돌리기

- 코드는 `data/worktrees/<프로젝트>/<Task ID>` 의 `aiw/<task id>` 브랜치에만 커밋됩니다(push 없음).
- 개발 작업이 둘 이상이면 개발자마다 `aiw/<task id>-s1`… 브랜치에서 따로 일하고, 시스템이 `aiw/<task id>`(통합 브랜치)로 합칩니다. 개발자 worktree 는 끝나면 지우고 브랜치는 남깁니다. 자세한 흐름은 ARCHITECTURE.md '다중 개발자 병렬 개발'.
- 동시에 일하는 개발자 수는 설정 화면 '실행 한도'의 '동시에 일하는 개발자(보통 업무)'(기본 2)·'복잡한 업무 때 최대 개발자'(기본 3)에서 바꿉니다.
- 업무 상세 화면 '되돌리기'에 `git worktree remove …` / `git branch -D …` 명령이 나옵니다.
- 운영 배포는 이 시스템이 하지 않습니다. 사람이 브랜치를 검토·병합·배포합니다.

## 백업·복구

- `python scripts/backup_db.py` → `data/backups/workforce-*.db`
- 복구: 서버를 끄고 백업 파일을 `data/workforce.db` 로 복사
- DB 는 시작할 때 없는 테이블만 만듭니다(기존 데이터를 지우거나 바꾸지 않음).
