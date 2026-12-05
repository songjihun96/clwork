# 구조

```
Google Docs ──(OAuth, documents.get)──▶ parser ──▶ ingest ──▶ tasks/task_sources (SQLite)
                                                       │
                       ┌───────────────────────────────┘
                       ▼
               orchestrator.analyze  ── planner → team-leader(mode=plan) ──▶ 하위 작업·배정
               orchestrator.execute  ── 개발 작업 1개: git worktree 하나에서 개발
                                      ── 개발 작업 2개+: devteam(아래 '다중 개발자 병렬 개발')
                                      ── 경로 검사 ─▶ QA(등록 명령 + qa-tester) ─▶ 재작업(한도)
                                      ── security-reviewer ─▶ team-leader(mode=approve)
                                      ── 시스템 규칙: QA·보안 통과 + 실제 변경 없으면 DONE 불가
               apply_doc_update      ── DONE: 그 요청 문장에만 취소선 / 모든 결과: 댓글(중복 방지·답글)
                       │
runner.run_agent ──────┴─ `claude -p --agent <id> --output-format stream-json`
   (agent_runs·agent_events 저장, heartbeat=프로세스 생존, 비용=CLI 보고값만)
                       │
core.emit ─▶ agent_events(DB, event_id 로 중복 무시) ─▶ EventBus ─▶ WebSocket /ws ─▶ 사무실 화면
```

## 모듈

| 파일 | 역할 |
|---|---|
| `backend/app/models.py` | 19개 테이블(agents, departments, agent_skills, projects, tasks, task_sources, task_assignments, agent_runs, agent_events, messages, meetings, meeting_notes, qa_runs, security_reviews, document_updates, performance_metrics, office_layouts, audit_logs, scheduler_runs) + settings |
| `core.py` | 상태 전이 표(허용되지 않는 전이는 예외), 운영 토글, 감사 로그, 이벤트 버스 |
| `google_ws/parser.py` | 문서 JSON → 날짜 섹션·요청 항목(UTF-16 인덱스, 유사도 상세 매칭) |
| `google_ws/client.py` | OAuth, 문서 읽기, `updateTextStyle(strikethrough)` + `requiredRevisionId`, Drive 댓글·답글 |
| `runner.py` | 실제 직원 실행, 한도(동시 실행·하루 호출·직원 예산), 끊김 감지 |
| `registry.py` | 직원 정의 동기화·채용·호출 검증, 부서, 프로젝트 등록부 |
| `workspace.py` | worktree·브랜치, 허용/금지/민감 경로 검사, diff, 등록 명령 실행, 작업 브랜치 커밋(push 없음) |
| `devteam.py` | 다중 개발자: API 약속·DB 협의, 개발자별 작업 공간 병렬 실행, 통합 브랜치 병합·검사·통합 담당 검토, 되돌려 보내기 |
| `orchestrator.py` | 수집·분석·배정·회의·작업·QA·보안·승인·문서 반영·전체 실행·잠금 |
| `office.py` | 사무실 배치(버전 보존), 자동 배치(구역·층 확장) |
| `performance.py` | 지표·산식·표본 수(3건 미만이면 점수 없음) |
| `report.py` | 일일 보고서(`data/reports/*.md`) |
| `scheduler.py` / `cli.py` | 예약 실행 진입점 / 명령줄 |
| `frontend/src/office/*` | 픽셀아트 사무실(캔버스 + HTML 말풍선·명찰) |

## 다중 개발자 병렬 개발

| 직원 | 맡는 일 |
|---|---|
| 개발자 A · 프론트엔드(`frontend-developer`) | 화면·컴포넌트 |
| 개발자 B · 백엔드/API(`backend-developer`) | API·서버 로직 |
| 개발자 C · DB/인프라(`data-developer`) | DB 구조·마이그레이션 코드·설정 파일(운영 DB·서버에는 손대지 않음) |
| 통합 담당(`integrator`) | 합친 결과 검토(읽기·검사만) |

1. 팀장이 업무를 나누고 개발 작업마다 담당·파일 범위를 정한다. 작은 업무 1명, 보통 2명, 복잡한 업무 3명 이상(`developers_needed`).
   여러 개발자가 같이 고쳐야 하는 파일은 `shared_files` 에 담당 작업 하나만 정한다. 더 필요하면 직원 채용으로 개발자를 늘린다.
2. 개발 작업이 2개 이상이면 시작 전에 협의(읽기 전용 실행, 메시지 종류 `agreement`):
   프론트+백엔드 → API 약속(엔드포인트·요청/응답·인증·오류 규칙·데이터 타입), 백엔드+DB → DB 협의. 초안 → 상대 검토 → 한 번 고침.
   결과는 업무 계획(`contract`, `db_agreement`)에 저장되고 각 개발자 작업 패킷에 들어간다.
3. 통합 브랜치 `aiw/<task>` 에서 개발자마다 브랜치 `aiw/<task>-s1`… 와 worktree `data/worktrees/<프로젝트>/<task>-s1` 을 만든다.
   동시에 일하는 개발자 = 설정 `dev_parallel`(기본 2), 팀장이 어렵다고 본 업무(난이도 4 이상 또는 3명 이상)는 `dev_parallel_max`(기본 3).
   파일 범위가 겹치는 작업은 동시에 돌리지 않고 차례로 돌린다.
4. 시스템이 개발자 브랜치를 차례로 `--no-ff` 병합. 충돌·충돌 표시 남음·공통 파일을 담당 아닌 작업이 고침 → 그 개발자에게 되돌려 보냄
   (돌려받은 개발자는 통합 브랜치를 먼저 받아 충돌을 풀고 다시 커밋). 범위 밖 파일은 경고로 기록.
5. 병합이 깨끗하면 통합 담당이 코드 충돌·API 호환·데이터 구조·기존 기능·테스트를 검사하고, 실패한 항목은 맡은 작업에 되돌려 보낸다
   (`max_rework` 만큼). 검사 결과는 `qa_runs`(source=integration)에 남는다.
6. 그 다음에 기존 흐름대로 QA → 보안 → 팀장 승인. QA 실패도 해당 개발자 작업 공간으로 돌아간다. QA 통과 전에는 완료가 되지 않는다.
7. 끝나면 개발자 worktree 는 지우고 브랜치는 남긴다(되돌리기 때 함께 지움).

## 진행률

업무 진행률 = 하위 작업 중 REVIEW_REQUIRED/DONE 비율. 하위 작업이 없으면 `null` → 화면은 "진행 상황 수집 중".
상단 진행률 = 완료 업무 / 전체 업무(업무가 없으면 "—").

## 직원 상태가 화면에 보이는 근거

| 화면 상태 | 근거 |
|---|---|
| 작업 중/분석 중/테스트 중… | 그 직원의 `agent_runs.status = running` 실행의 목적(purpose) |
| 협업 연결선 | 같은 상위 업무에서 **동시에 실행 중인** 직원들 |
| 직원 정보 '지금 맡은 작업' | 실행 중일 때만: 프로젝트·업무(하위 작업 키)·맡은 파일(계획)·고치는 중인 파일(그 실행의 Edit/Write 이벤트)·하위 작업 진행률·같이 실행 중인 직원·업무 상태 |
| 회의실 배치 | 회의 의견 실행 중(`purpose=meeting`) |
| 연결 끊김/상태 확인 중 | heartbeat(프로세스 생존 15초 간격)가 `stale_after_s` 넘게 없음 |
| 완료·오류 표시 | `agent_completed` / `agent_error` 이벤트 뒤 6초 |
