"""DEMO 서버: 화면 확인용. 운영 DB 와 완전히 분리된 data/demo.db 를 쓰고 포트도 다르다(8711).

- 모든 업무·이벤트·메시지는 is_demo=True, 화면 위에는 'DEMO 데이터' 표시가 뜬다.
- 실제 직원 실행은 하지 않는다. 데모 실행 행은 이 스크립트가 만든 가짜이며 demo.db 밖으로 나가지 않는다.
실행: backend/.venv/Scripts/python.exe scripts/run_demo_server.py
"""
from __future__ import annotations

import os
import random
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["AIW_DB_URL"] = f"sqlite:///{(ROOT / 'data' / 'demo.db').as_posix()}"
os.environ.setdefault("AIW_PROJECTS_FILE", str(ROOT / "config" / "__demo_none__.yaml"))
sys.path.insert(0, str(ROOT / "backend"))

from app import db, models as M  # noqa: E402
from app.core import emit  # noqa: E402
from app.db import now, session  # noqa: E402

TASKS = [
    ("T-DEMO-0001", "[DEMO] 메인 화면 UI 개선", "IN_PROGRESS"),
    ("T-DEMO-0002", "[DEMO] 로그인 오류 수정", "COLLABORATING"),
    ("T-DEMO-0003", "[DEMO] 결제 API 연동 검증", "QA_IN_PROGRESS"),
    ("T-DEMO-0004", "[DEMO] 요구사항 정리", "ANALYZING"),
    ("T-DEMO-0005", "[DEMO] 모바일 반응형 개선", "DONE"),
]
STATES = {  # 직원: (상태, 업무, 활동)
    "uiux-designer": ("working", "T-DEMO-0001", "[DEMO] UI 개선 작업 중"),
    "backend-developer": ("collaborating", "T-DEMO-0002-s1", "[DEMO] API 수정 중"),
    "frontend-developer": ("collaborating", "T-DEMO-0002-s2", "[DEMO] 디자인 시안 반영"),
    "qa-tester": ("testing", "T-DEMO-0003", "[DEMO] 테스트 중"),
    "planner": ("analyzing", "T-DEMO-0004", "[DEMO] 기획안 작성 중"),
    "security-reviewer": ("reviewing", "T-DEMO-0003", "[DEMO] 보안 점검 중"),
    "document-manager": ("idle", None, ""),
    "infrastructure-operator": ("stale", None, "연결 끊김/상태 확인 중"),
    "team-leader": ("meeting", None, "[DEMO] 회의 중"),
}


def seed() -> None:
    with session() as s:
        for tid, title, st in TASKS:
            s.add(M.Task(id=tid, title=title, request_date=now().date().isoformat(), status=st, is_demo=True,
                         category="DEMO", finished_at=now() if st == "DONE" else None))
        s.flush()
        for k in ("s1", "s2"):
            s.add(M.Task(id=f"T-DEMO-0002-{k}", parent_id="T-DEMO-0002", key=k, title=f"[DEMO] {k}", status="IN_PROGRESS",
                         assignee_id="backend-developer" if k == "s1" else "frontend-developer", is_demo=True))
        s.flush()
        for aid, (st, tid, act) in STATES.items():
            a = s.get(M.Agent, aid)
            a.status, a.current_task_id, a.current_activity, a.last_heartbeat = st, tid, act, now()
            if st not in ("idle", "stale"):
                s.add(M.AgentRun(id=f"RDEMO-{aid}", agent_id=aid, task_id=tid, purpose="work", status="running",
                                 last_heartbeat=now(), tool_calls=random.randint(1, 9)))
        s.add(M.Meeting(id="MTG-DEMO", purpose="[DEMO] 진행 방식 회의", participants=["team-leader"], is_demo=True))
        s.add(M.MeetingNote(meeting_id="MTG-DEMO", kind="opinion", agent_id="team-leader", content="[DEMO] 예시 의견"))
        s.add(M.Message(channel="task:T-DEMO-0002", task_id="T-DEMO-0002", sender_id="team-leader",
                        recipient_id="backend-developer", kind="packet", content="[DEMO] 예시 작업 패킷", is_demo=True))
    for msg in ["[DEMO] 기획 담당이 요구사항을 분석했습니다", "[DEMO] AI 팀장이 새 업무를 배정했습니다",
                "[DEMO] UI/UX 디자이너가 디자인을 개선했습니다", "[DEMO] 백엔드 개발자가 API 수정을 완료했습니다"]:
        emit("agent_progress", message=msg, is_demo=True)


def ticker() -> None:
    lines = {"uiux-designer": ["[DEMO] UI 개선 작업 중", "[DEMO] 버튼 간격 조정"],
             "backend-developer": ["[DEMO] API 수정 중", "[DEMO] 응답 형식 확인"],
             "qa-tester": ["[DEMO] 테스트 중", "[DEMO] 회귀 테스트"],
             "planner": ["[DEMO] 기획안 작성 중", "[DEMO] 완료 조건 정리"]}
    i = 0
    while True:
        time.sleep(6)
        i += 1
        with session() as s:
            for run in s.query(M.AgentRun).filter(M.AgentRun.status == "running"):
                run.last_heartbeat = now()
        aid = list(lines)[i % len(lines)]
        emit("agent_progress", agent_id=aid, message=lines[aid][i % 2], is_demo=True)
        if i % 5 == 0:
            emit("agent_completed", agent_id="frontend-developer", message="[DEMO] 디자인 시안 반영 완료", is_demo=True)


if __name__ == "__main__":
    import app.main as main_mod
    _orig = main_mod.bootstrap

    def demo_bootstrap() -> None:
        # 서버 시작 정리(끊긴 실행 정리) 뒤에 데모 상태를 넣어야 지워지지 않는다
        db.Base.metadata.drop_all(db.engine)   # demo.db 만 비운다
        _orig()
        seed()

    main_mod.bootstrap = demo_bootstrap
    threading.Thread(target=ticker, daemon=True).start()
    import uvicorn
    uvicorn.run("app.main:app", host="127.0.0.1", port=8711, log_level="warning")
