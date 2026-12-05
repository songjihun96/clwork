"""필수 통합 시나리오(문서 §21) 중 오프라인으로 확인 가능한 것. 번호는 문서 번호."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app import config, models as M, office, orchestrator as O, registry, runner
from app.core import TransitionError, check_transition, put_setting, set_task_status
from app.db import session
from app.google_ws.parser import parse_document, text_at
from conftest import FakeGoogle, block, make_doc, stream

ITEMS = ["[출근해 · 교사] 한 주 체크 표를 이번 달 금요일 수만큼 칸으로 표시",
         "[출근해 · 고민 게시판] 담당 선생님도 코멘트를 남길 수 있게",
         "[우동직 · 학교 찾기] 결과 목록을 클릭 많은 학교 순으로 정렬"]
DETAILS = [("1. 한 주 체크 표: 이번 달 금요일 수", ["4주인 달은 4칸, 5주인 달은 5칸"]),
           ("2. 학교 찾기 정렬: 클릭 많은 순", ["지역·분야 결과를 클릭수 순으로"]),   # 요약과 순서가 다름
           ("3. 고민 게시판: 담당 선생님 코멘트", ["선생님 코멘트는 채택 대상 아님"])]


def count(model) -> int:
    with session() as s:
        return s.scalar(select(func.count()).select_from(model))


# 2 ------------------------------------------------------------------------------
def test_02_parse_date_sections_and_details_by_similarity():
    doc = make_doc(ITEMS, details=DETAILS)
    secs = parse_document(doc)
    assert [s.date for s in secs] == ["2026-12-05"]          # '11월 작업 요청 정리'(일 없음)는 섹션 아님
    it = secs[0].items
    assert [i.text for i in it] == ITEMS
    assert "4칸" in it[0].detail and "채택" in it[1].detail and "클릭수" in it[2].detail  # 순서 아닌 내용으로 매칭
    for i in it:
        assert text_at(doc, i.tab_id, i.start_index, i.end_index) == i.text


def test_02b_heading_style_section_inside_tab():
    doc = make_doc(["무시"], tab_title="메모")
    body = doc["tabs"][1]["documentTab"]["body"]["content"]
    body[0]["paragraph"]["elements"][0]["textRun"]["content"] = "12월 6일 요청사항\n"
    body[0]["paragraph"]["paragraphStyle"]["namedStyleType"] = "HEADING_1"
    secs = parse_document(doc)
    assert secs and secs[0].date == "2026-12-06"


# 3 ------------------------------------------------------------------------------
def test_03_duplicates_not_created_and_modified_becomes_new_version():
    doc = make_doc(ITEMS)
    r1 = O.ingest(doc)
    assert len(r1["new"]) == 3
    r2 = O.ingest(doc)
    assert len(r2["new"]) == 0 and len(r2["duplicate"]) == 3
    assert count(M.Task) == 3
    changed = make_doc([ITEMS[0], ITEMS[1].replace("코멘트를", "짧은 코멘트를"), ITEMS[2]], revision="rev2")
    r3 = O.ingest(changed)
    assert len(r3["modified"]) == 1 and len(r3["new"]) == 0
    tid = r3["modified"][0]["task_id"]
    with session() as s:
        t = s.get(M.Task, tid)
        assert t.version == 2 and "짧은" in t.title
        assert s.scalar(select(func.count()).select_from(M.TaskSource).where(M.TaskSource.task_id == tid)) == 2


def test_03b_struck_in_doc_is_not_turned_into_task():
    r = O.ingest(make_doc(ITEMS, struck={0}))
    assert len(r["struck_outside"]) == 1 and len(r["new"]) == 2


def test_03c_done_mark_text_counts_as_done():
    from app.google_ws.parser import split_done_mark
    # 실제 문서에 붙는 모양
    assert split_done_mark("[출근해] 기록 모아 보기 → 처리함(12/5 운영 반영)") == ("[출근해] 기록 모아 보기", "→ 처리함(12/5 운영 반영)")
    assert split_done_mark("요청 -> 완료") == ("요청", "-> 완료")
    assert split_done_mark("요청 → 반영 완료 12/6")[1] == "→ 반영 완료 12/6"
    # 요청 안의 화살표 설명은 끝냄 표시가 아니다
    assert split_done_mark("목록 → 클릭 많은 순으로 정렬") == ("목록 → 클릭 많은 순으로 정렬", "")
    assert split_done_mark("→ 처리함")[1] == ""  # 요청 글이 없으면 표시로 보지 않음
    marked = [ITEMS[0] + " → 처리함(12/5 운영 반영)", ITEMS[1], ITEMS[2]]
    r = O.ingest(make_doc(marked))
    assert len(r["new"]) == 2 and len(r["struck_outside"]) == 1
    assert "끝냄 표시" in r["struck_outside"][0]["note"]
    assert count(M.Task) == 2


def test_03d_done_mark_added_later_closes_idle_task_without_new_version():
    r1 = O.ingest(make_doc(ITEMS))
    assert len(r1["new"]) == 3
    tid = next(x["task_id"] for x in r1["new"] if x["text"] == ITEMS[0])
    marked = [ITEMS[0] + " → 처리함(12/5 운영 반영)", ITEMS[1], ITEMS[2]]
    r_dry = O.ingest(make_doc(marked, revision="rev2"), dry=True)
    assert len(r_dry["marked_done"]) == 1 and O._task(tid).status == "NEW"  # dry 는 상태를 바꾸지 않음
    r2 = O.ingest(make_doc(marked, revision="rev2"))
    assert len(r2["marked_done"]) == 1 and len(r2["modified"]) == 0 and len(r2["new"]) == 0
    assert O._task(tid).status == "CANCELLED"
    assert count(M.Task) == 3


# 4 ------------------------------------------------------------------------------
def test_04_dry_run_changes_nothing(tmp_path, git_project):
    p = tmp_path / "doc.json"
    p.write_text(json.dumps(make_doc(ITEMS)), encoding="utf-8")
    before = subprocess.run(["git", "-C", str(git_project), "status", "--porcelain"], capture_output=True, text=True).stdout
    r = O.run_pipeline("dry-run", doc_json=str(p))
    assert r["status"] == "success"
    assert count(M.Task) == 0 and count(M.DocumentUpdate) == 0 and count(M.AgentRun) == 0
    after = subprocess.run(["git", "-C", str(git_project), "status", "--porcelain"], capture_output=True, text=True).stdout
    assert before == after
    body = Path(r["report"]).read_text(encoding="utf-8")
    assert "DRY RUN" in body and "프로젝트 chulgeun" in body and "'우동직' 미등록" in body


# 5·6·7·8 ---------------------------------------------------------------------------
def leader_script(dev_writes=True, qa_pass=True, approve=True, two_devs=True, meeting=False):
    def script(agent, prompt, cwd, cmd):
        if "[회의" in prompt:
            return stream(block({"opinion": f"{agent} 의견", "rationale": "근거", "agree_with": [], "concerns": []}))
        if agent == "planner":
            return stream(block({"clear": True, "summary": "주 칸 수를 달별로", "requirements": ["r"], "done_criteria": ["칸 수=금요일 수"],
                                 "ambiguities": [], "impact": [], "related_existing": []}))
        if agent == "team-leader" and "mode=plan" in prompt:
            subs = [{"key": "s1", "assignee": "backend-developer", "goal": "API", "files": ["app/feature.py"], "done_criteria": []}]
            if two_devs:
                subs.append({"key": "s2", "assignee": "frontend-developer", "goal": "화면", "files": ["app/ui.py"], "done_criteria": []})
            return stream(block({"category": "기능 개발", "priority": "normal", "difficulty": 2, "risk": "low",
                                 "needs_clarification": False, "questions": [], "subtasks": subs,
                                 "parallel_groups": [[s["key"] for s in subs]],
                                 "meeting": {"needed": meeting, "agenda": "칸 수 정책", "participants": ["planner", "uiux-designer"]}}))
        if agent == "team-leader" and "mode=approve" in prompt:
            return stream(block({"approved": approve, "final_status": "DONE" if approve else "PARTIAL", "reason": "ok", "remaining": []}))
        if agent == "team-leader" and "mode=meeting_decide" in prompt:
            return stream(block({"decisions": [{"text": "이번 달 방식", "basis": "문서 [정한 것]"}],
                                 "disagreements": [{"topic": "제목", "positions": "planner: 이번 달 / uiux: 월별"}],
                                 "open_items": [], "followups": []}))
        if agent in ("backend-developer", "frontend-developer"):
            if dev_writes:
                name = "feature.py" if agent == "backend-developer" else "ui.py"
                Path(cwd, "app", name).write_text("x = 1\n", encoding="utf-8")
            return stream(block({"status": "done", "summary": f"{agent} 작업", "changed_files": [], "checks_run": [], "notes": "", "questions": []}),
                          tools=[{"name": "Edit", "input": {"file_path": "app/x.py"}}])
        if agent == "qa-tester":
            return stream(block({"passed": qa_pass, "checks": [{"name": "단위", "command": "pytest", "result": "pass" if qa_pass else "fail", "detail": ""}], "summary": "qa"}))
        if agent == "security-reviewer":
            return stream(block({"passed": True, "findings": [], "summary": "문제 없음"}))
        return stream(block({"status": "done", "summary": "ok", "changed_files": [], "questions": []}))
    return script


def _first_chulgeun_task():
    O.ingest(make_doc(ITEMS, details=DETAILS))
    with session() as s:
        return s.scalar(select(M.Task).where(M.Task.project_id == "chulgeun").order_by(M.Task.id)).id


def test_05_08_analyze_assign_collaborate_messages(fake, toggles_on, git_project):
    calls = fake(leader_script())
    tid = _first_chulgeun_task()
    O.analyze(tid)
    subs = O.subtasks(tid)
    assert {s.assignee_id for s in subs} == {"backend-developer", "frontend-developer"}
    st = O.execute(tid)
    assert st == "DONE"
    types = [e for (e,) in session().__enter__().execute(select(M.AgentEvent.type))]
    for need in ["agent_started", "agent_progress", "agent_completed", "collaboration_started", "qa_passed",
                 "security_review_passed", "task_assigned", "agent_message_created"]:
        assert need in types, need
    with session() as s:
        msgs = list(s.scalars(select(M.Message).where(M.Message.task_id == tid)))
        assert any(m.sender_id == "team-leader" and m.recipient_id == "backend-developer" for m in msgs)
        assert any(m.sender_id == "frontend-developer" and m.run_id for m in msgs)  # 실제 실행에서 나온 메시지
        runs = list(s.scalars(select(M.AgentRun)))
        assert all(r.cost_usd == 0.001 and r.status == "done" for r in runs)
    # 개발 직원은 worktree 에서, acceptEdits 로, git push 금지 목록과 함께 실행됨
    dev = next(c for c in calls if c["agent"] == "backend-developer")
    assert "worktrees" in dev["cwd"] and "acceptEdits" in dev["cmd"] and "Bash(git push:*)" in dev["cmd"]


def test_08_meeting_persisted_with_disagreement(fake, toggles_on, git_project):
    fake(leader_script(meeting=True))
    tid = _first_chulgeun_task()
    O.analyze(tid)
    O.execute(tid)
    with session() as s:
        m = s.scalar(select(M.Meeting))
        notes = list(s.scalars(select(M.MeetingNote).where(M.MeetingNote.meeting_id == m.id)))
    kinds = {n.kind for n in notes}
    assert m.status == "closed" and {"opinion", "decision", "disagreement"} <= kinds
    assert all(n.run_id for n in notes if n.kind == "opinion")


# 9 ------------------------------------------------------------------------------
def test_09_hire_creates_subagent_file_and_verifies(fake):
    fake(lambda a, p, c, cmd: stream(block({"status": "done", "summary": "DB 전문가", "changed_files": [], "questions": []})))
    path = config.AGENTS_DIR / "db-specialist-test.md"
    try:
        registry.hire_agent({"id": "db-specialist-test", "name": "DB 전문가", "role": "DB", "tools": "Read, Grep",
                             "model": "haiku", "department_id": "development", "duties": "쿼리 검토"})
        assert path.exists() and "name: db-specialist-test" in path.read_text(encoding="utf-8")
        with session() as s:
            assert s.get(M.Agent, "db-specialist-test").verified == "unverified"   # 검증 전엔 채용 완료 아님
        r = registry.verify_agent("db-specialist-test")
        assert r["verified"] == "ok"
        with pytest.raises(ValueError):
            registry.hire_agent({"id": "bad-tools", "tools": "Read, WebFetch"})
    finally:
        path.unlink(missing_ok=True)


def test_09b_verify_reports_blocked_when_not_logged_in(fake):
    fake(lambda a, p, c, cmd: stream("Not logged in · Please run /login", is_error=True))
    r = registry.verify_agent("planner")
    assert r["verified"] == "blocked"


# 10·17 ----------------------------------------------------------------------------
def test_10_move_department_moves_desk_and_17_expansion_no_overlap():
    office.auto_place()
    registry.update_agent("planner", {"department_id": "qa"})
    lay = office.auto_place()
    desk = next(d for d in lay["desks"] if d["agent_id"] == "planner")
    assert desk["zone"].startswith("qa")
    # 직원 30명 추가 → 겹침 없이 구역/층이 늘어남
    with session() as s:
        for i in range(30):
            s.add(M.Agent(id=f"dev-{i:02d}", name=f"개발{i}", role="개발", department_id="development"))
    lay = office.auto_place()
    keys = [(d["floor"], d["x"], d["y"]) for d in lay["desks"]]
    assert len(keys) == len(set(keys)) == 39
    office._validate(lay)
    assert sum(1 for f in lay["floors"] for z in f["zones"] if z.get("dept") == "development") > 1


# 11 -----------------------------------------------------------------------------
def test_11_qa_failure_blocks_done(fake, toggles_on, git_project):
    fake(leader_script(dev_writes=False, two_devs=False))   # 개발자가 파일을 안 만들면 test 명령 실패
    tid = _first_chulgeun_task()
    O.analyze(tid)
    st = O.execute(tid)
    assert st != "DONE"
    with session() as s:
        qa = list(s.scalars(select(M.QARun).where(M.QARun.task_id == tid, M.QARun.source == "command")))
        assert qa and all(q.result == "fail" for q in qa) and len(qa) == 2   # 재작업 1회 포함
        assert s.scalar(select(func.count()).select_from(M.AgentRun).where(M.AgentRun.purpose == "rework")) == 1


def test_11b_leader_cannot_override_failed_qa(fake, toggles_on, git_project):
    fake(leader_script(qa_pass=False, two_devs=False))      # 팀장은 DONE 이라 해도 QA 직원이 실패
    tid = _first_chulgeun_task()
    O.analyze(tid)
    assert O.execute(tid) == "PARTIAL"


# 12·13·14 -------------------------------------------------------------------------
def _done_task(fake, git_project):
    fake(leader_script(two_devs=False))
    tid = _first_chulgeun_task()
    O.analyze(tid)
    assert O.execute(tid) == "DONE"
    return tid


def test_12_13_strike_only_request_and_no_duplicate_comment(fake, toggles_on, git_project):
    tid = _done_task(fake, git_project)
    g = FakeGoogle(make_doc(ITEMS, details=DETAILS))
    r = O.apply_doc_update(tid, client=g)
    assert r["strikethrough"] == "applied" and r["comment"] == "applied"
    (tab, a, b), = g.strikes
    title = O._task(tid).title
    assert text_at(g.doc, tab, a, b) == title                        # 그 요청 문장만
    secs = parse_document(g.doc)
    assert [i.already_struck for i in secs[0].items] == [i == ITEMS.index(title) for i in range(3)]
    assert tid in g.comments[0]["content"] and "QA 통과" in g.comments[0]["content"]
    r2 = O.apply_doc_update(tid, client=g)                            # 다시 해도
    assert len(g.comments) == 1 and not g.replies and r2["strikethrough"] == "이미 적용됨"


def test_14_revision_conflict_rereads_and_recomputes_range(fake, toggles_on, git_project):
    tid = _done_task(fake, git_project)
    g = FakeGoogle(make_doc(ITEMS, details=DETAILS), conflict_once=True)
    r = O.apply_doc_update(tid, client=g)
    assert r["strikethrough"] == "applied"
    (tab, a, b), = g.strikes
    assert text_at(g.doc, tab, a, b) == O._task(tid).title   # 밀린 인덱스로 다시 계산
    assert g.gets >= 3                                           # 충돌 뒤 다시 읽음


def test_13b_status_change_replies_to_same_comment(fake, toggles_on, git_project):
    fake(lambda a, p, c, cmd: stream("Not logged in", is_error=True))
    O.ingest(make_doc(ITEMS))
    with session() as s:
        tid = s.scalar(select(M.Task.id).where(M.Task.project_id == "chulgeun"))
    O._process([tid])
    g = FakeGoogle(make_doc(ITEMS))
    O.apply_doc_update(tid, client=g)
    set_task_status(tid, "CANCELLED", reason="test")
    O.apply_doc_update(tid, client=g)
    assert len(g.comments) == 1 and len(g.replies) == 1 and not g.strikes   # BLOCKED 는 취소선 없음


# 15·16 ----------------------------------------------------------------------------
def test_15_16_restart_marks_interrupted_and_state_restores():
    office.auto_place()
    with session() as s:
        s.add(M.AgentRun(id="Rx", agent_id="planner", status="running", purpose="plan"))
        s.get(M.Agent, "planner").status = "analyzing"
    n = runner.mark_interrupted_on_startup()
    assert n == 1
    with session() as s:
        assert s.get(M.AgentRun, "Rx").status == "interrupted" and s.get(M.Agent, "planner").status == "idle"
    v = office.current()["version"]
    assert office.current()["version"] == v and office.current()["desks"]


def test_16_stale_heartbeat_marks_agent_stale():
    from datetime import timedelta
    from app.db import now
    with session() as s:
        s.add(M.AgentRun(id="Ry", agent_id="qa-tester", status="running", purpose="qa", last_heartbeat=now() - timedelta(minutes=10)))
        s.get(M.Agent, "qa-tester").status = "testing"
    assert runner.sweep_stale() == ["qa-tester"]
    with session() as s:
        assert s.get(M.Agent, "qa-tester").status == "stale"


# 18 -----------------------------------------------------------------------------
def test_18_forbidden_change_and_deploy_blocked(fake, toggles_on, git_project):
    def script(agent, prompt, cwd, cmd):
        if agent in ("backend-developer",):
            Path(cwd, ".env").write_text("SECRET=2\n", encoding="utf-8")   # 금지·민감 파일
        return leader_script(two_devs=False)(agent, prompt, cwd, cmd)
    fake(script)
    tid = _first_chulgeun_task()
    O.analyze(tid)
    assert O.execute(tid) == "FAILED"
    with session() as s:
        assert "허용 범위 밖" in s.get(M.Task, tid).blocked_reason
    with pytest.raises(PermissionError):
        put_setting("toggles", {"auto_deploy": True})
    assert "Bash(git push:*)" in runner.ALWAYS_DENY and "Bash(ssh:*)" in runner.ALWAYS_DENY


def test_18b_unregistered_project_blocks(fake, toggles_on):
    fake(leader_script())
    O.ingest(make_doc(ITEMS))
    with session() as s:
        tid = s.scalar(select(M.Task.id).where(M.Task.title.like("%우동직%")))
    O.analyze(tid)
    assert O.execute(tid) == "BLOCKED"


# 19 -----------------------------------------------------------------------------
def test_19_lock_prevents_duplicate_and_schedule_toggle(tmp_path):
    from app.scheduler import scheduled_run
    assert scheduled_run()["status"] == "skipped"     # 토글 꺼짐
    O._acquire_lock()
    try:
        with pytest.raises(O.PipelineBusy):
            O.run_pipeline("dry-run", doc_json="x")
    finally:
        O.LOCK.unlink(missing_ok=True)


def test_19b_frequent_check_records_only_when_doc_changes(monkeypatch):
    """10분마다 확인: 문서 판이 그대로면 실행 기록·보고서를 남기지 않고, 바뀌면 남긴다."""
    from datetime import timedelta
    from app import scheduler as S
    put_setting("toggles", {"schedule": True, "doc_auto_read": True})
    doc = make_doc(ITEMS)
    doc["revisionId"] = "rev-1"
    monkeypatch.setattr(O, "_read_doc", lambda doc_json: doc)
    first = S.scheduled_run(quiet=True)
    assert first["status"] == "success" and count(M.SchedulerRun) == 1 and count(M.Task) == 3
    again = S.scheduled_run(quiet=True)
    assert again["status"] == "quiet" and again["report"] is None
    assert count(M.SchedulerRun) == 1 and count(M.Task) == 3          # 기록·업무 그대로
    doc["revisionId"] = "rev-2"
    assert S.scheduled_run(quiet=True)["status"] == "success" and count(M.SchedulerRun) == 2
    # 다른 실행이 도는 중이면 조용히 건너뜀(기록 없음)
    O._acquire_lock()
    try:
        assert S.scheduled_run(quiet=True)["status"] == "skipped" and count(M.SchedulerRun) == 2
    finally:
        O.LOCK.unlink(missing_ok=True)
    # 간격: 기본 10분, 최소 5분
    S.STATE.update(last_check=None, next_check=None, last_result="")
    from app.db import now
    t0 = now()
    assert S.tick(t0) is not None
    assert S.tick(t0 + timedelta(minutes=9)) is None
    assert S.tick(t0 + timedelta(minutes=10)) is not None
    put_setting("limits", {"schedule_interval_min": 1})
    assert S.interval_min() == 5
    put_setting("toggles", {"schedule": False})
    assert S.tick(t0 + timedelta(hours=1)) is None and S.state()["enabled"] is False


# 상태 전이 -------------------------------------------------------------------------
def test_state_machine_rejects_skips():
    with pytest.raises(TransitionError):
        check_transition("NEW", "DONE")
    with pytest.raises(TransitionError):
        check_transition("IN_PROGRESS", "DONE")
    check_transition("REVIEW_REQUIRED", "DONE")


# 20 (가짜 직원·가짜 Google 로) -----------------------------------------------------
def test_20_end_to_end_with_fake_agents(fake, toggles_on, git_project, tmp_path, monkeypatch):
    fake(leader_script(two_devs=False))
    g = FakeGoogle(make_doc(ITEMS, details=DETAILS))
    monkeypatch.setattr(O, "_read_doc", lambda doc_json: g.get_document("DOC1"))
    from app.google_ws import client as gc
    monkeypatch.setattr(gc.GoogleClient, "from_saved", classmethod(lambda cls: g))
    r = O.run_pipeline("run-now")
    assert r["status"] == "success"
    res = {x["task_id"]: x["status"] for x in r["summary"]["processed"]}
    assert list(res.values()).count("DONE") == 2       # 출근해 2건(별칭 등록됨)
    assert list(res.values()).count("BLOCKED") == 1     # 우동직 미등록
    assert len(g.strikes) == 2 and len(g.comments) == 3
    with session() as s:
        t = s.scalar(select(M.Task).where(M.Task.status == "DONE"))
        assert t.result["commit"] and t.result["branch"].startswith("aiw/")
    log = subprocess.run(["git", "-C", str(git_project), "branch", "--list", "aiw/*"], capture_output=True, text=True).stdout
    assert log.count("aiw/") == 2
    main_status = subprocess.run(["git", "-C", str(git_project), "status", "--porcelain"], capture_output=True, text=True).stdout
    assert main_status == ""            # 원래 작업 트리는 그대로


def test_performance_no_fake_scores():
    from app import performance
    with session() as s:
        s.add(M.AgentRun(id="Rp", agent_id="planner", status="done", purpose="plan"))   # 실행은 있으나 끝난 업무 없음
    r = performance.compute(30)
    p = next(a for a in r["agents"] if a["agent_id"] == "planner")
    assert p["metrics"]["completion_rate"]["value"] is None
    assert p["metrics"]["completion_rate"]["status"] == "평가 자료 부족"
