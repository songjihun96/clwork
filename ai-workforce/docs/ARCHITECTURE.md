# 구조

```
Google Docs ──(OAuth, documents.get)──▶ parser ──▶ ingest ──▶ tasks/task_sources (SQLite)
                                                       │
                       ┌───────────────────────────────┘
                       ▼
               orchestrator.analyze  ── planner → team-leader(mode=plan) ──▶ 하위 작업·배정
               orchestrator.execute  ── git worktree ─▶ 개발 직원들(병렬, 파일 겹치면 순차)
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
| `orchestrator.py` | 수집·분석·배정·회의·작업·QA·보안·승인·문서 반영·전체 실행·잠금 |
| `office.py` | 사무실 배치(버전 보존), 자동 배치(구역·층 확장) |
| `performance.py` | 지표·산식·표본 수(3건 미만이면 점수 없음) |
| `report.py` | 일일 보고서(`data/reports/*.md`) |
| `scheduler.py` / `cli.py` | 예약 실행 진입점 / 명령줄 |
| `frontend/src/office/*` | 픽셀아트 사무실(캔버스 + HTML 말풍선·명찰) |

## 진행률

업무 진행률 = 하위 작업 중 REVIEW_REQUIRED/DONE 비율. 하위 작업이 없으면 `null` → 화면은 "진행 상황 수집 중".
상단 진행률 = 완료 업무 / 전체 업무(업무가 없으면 "—").

## 직원 상태가 화면에 보이는 근거

| 화면 상태 | 근거 |
|---|---|
| 작업 중/분석 중/테스트 중… | 그 직원의 `agent_runs.status = running` 실행의 목적(purpose) |
| 협업 연결선 | 같은 상위 업무에서 **동시에 실행 중인** 직원들 |
| 회의실 배치 | 회의 의견 실행 중(`purpose=meeting`) |
| 연결 끊김/상태 확인 중 | heartbeat(프로세스 생존 15초 간격)가 `stale_after_s` 넘게 없음 |
| 완료·오류 표시 | `agent_completed` / `agent_error` 이벤트 뒤 6초 |
