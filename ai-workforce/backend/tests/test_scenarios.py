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


def test_02c_plain_lines_added_under_request_label_are_items(git_project):
    """정리된 본문 아래 '출근해 요청사항' 줄 + 글머리표 없는 문단 → 각각 [출근해] 요청(2026-12-05 실제 문서 모양)."""
    extra = [("출근해 요청사항", ["현장실습 회사 이름을 현장실습 및 취업한 회사 이름으로 바꿔줘",
                                  "이력관리 탭을 만들어도 좋을 것 같아", "✔ 처리함 · 메모"])]
    doc = make_doc(ITEMS, details=DETAILS, extra=extra)
    it = parse_document(doc)[0].items
    assert [i.text for i in it[:3]] == ITEMS and "채택" in it[1].detail   # 기존 요약·상세는 그대로
    assert [i.text for i in it[3:]] == extra[0][1][:2]                     # ✔ 메모 줄은 요청 아님
    assert all(i.label == "출근해" and i.detail_match == "extra" for i in it[3:])
    for i in it:
        assert text_at(doc, i.tab_id, i.start_index, i.end_index) == i.text
    assert O.guess_project("[출근해] " + it[3].text)[0] == "chulgeun"
    out = O.ingest(doc)
    added = {x["text"]: x["project_id"] for x in out["new"]}
    assert added[extra[0][1][0]] == "chulgeun" and added[extra[0][1][1]] == "chulgeun"


def test_02d_frequent_check_keeps_record_when_new_items_even_if_analyze_off(monkeypatch):
    from app import scheduler as S
    put_setting("toggles", {"schedule": True, "doc_auto_read": True})
    doc = make_doc(ITEMS)
    doc["revisionId"] = "same"
    monkeypatch.setattr(O, "_read_doc", lambda doc_json: doc)
    assert S.scheduled_run(quiet=True)["status"] == "success"
    doc2 = make_doc(ITEMS, extra=[("추가 요청", ["새로 적은 요청"])])
    doc2["revisionId"] = "same"            # 판 번호가 같아도 새 요청이 생기면 기록을 남긴다
    monkeypatch.setattr(O, "_read_doc", lambda doc_json: doc2)
    r = S.scheduled_run(quiet=True)
    assert r["status"] == "success" and count(M.SchedulerRun) == 2 and count(M.Task) == 4


def test_02e_cli_hiccup_blocks_then_auto_retries_next_check(monkeypatch, fake):
    """서버가 막 켜진 직후 CLI 상태 확인 실패 → BLOCKED(자동 재시도) → 다음 확인 때 재시도 횟수 안 쓰고 다시 분석."""
    from app import scheduler as S
    put_setting("toggles", {"schedule": True, "doc_auto_read": True, "task_auto_analyze": True})
    doc = make_doc(ITEMS[:1])
    monkeypatch.setattr(O, "_read_doc", lambda doc_json: doc)
    bad = {"ready": False, "installed": True, "detail": "상태 확인 실패: ValueError exit 3221225786"}
    monkeypatch.setattr(runner, "cli_status", lambda force=False: bad)
    S.scheduled_run(quiet=True)
    with session() as s:
        t = s.scalars(select(M.Task)).one()
        assert t.status == "BLOCKED" and t.next_action == O.AUTO_RETRY and t.retries == 0
    calls = fake(lambda agent, prompt, cwd, cmd: stream(block({"summary": "모호함", "clear": False,
                                                                "ambiguities": ["무엇을 바꿀지"]})))
    assert S.scheduled_run(quiet=True)["status"] == "quiet"          # 아직 안 풀림 → 건드리지 않음
    assert calls == []
    monkeypatch.setattr(runner, "cli_status", lambda force=False: {"ready": True, "installed": True, "detail": "정상"})
    S.scheduled_run(quiet=True)
    assert calls and calls[0]["agent"] == "planner"                  # 풀리면 이어서 분석
    with session() as s:
        t = s.scalars(select(M.Task)).one()
        assert t.retries == 0 and t.next_action != O.AUTO_RETRY


def _planner_decides(fake, decisions):
    def script(agent, prompt, cwd, cmd):
        if "doc-change-review" in prompt:
            return stream(block({"decisions": decisions, "summary": "판단함"}))
        return stream(block({"summary": "모호함", "clear": False, "ambiguities": ["확인"]}))
    return fake(script)


def test_02f_any_change_is_reviewed_by_planner(fake, git_project, monkeypatch):
    """모양과 상관없이 달라진 줄 → 기획 담당이 판단 → 새 요청만 업무로, 설명은 그 업무에 붙임, 나머지는 기록만."""
    from app import doc_changes as D
    put_setting("toggles", {"doc_auto_read": True, "task_auto_analyze": True})
    doc = make_doc(ITEMS, details=DETAILS)
    monkeypatch.setattr(O, "_read_doc", lambda doc_json: doc)
    calls = _planner_decides(fake, [])
    r = O.run_pipeline("run-now")
    rv = lambda: [c for c in calls if "doc-change-review" in c["prompt"]]  # noqa: E731
    assert r["summary"]["doc_changes"]["baseline"] and rv() == []          # 처음엔 기준만 저장
    tail = ["현장실습 회사 이름을 현장실습 및 취업한 회사 이름으로 바꿔줘",
            "출근해 학생 화면 맨 위 칸 말하는 거야", "참고 사진"]
    doc2 = make_doc(ITEMS, details=DETAILS, tail=tail)
    monkeypatch.setattr(O, "_read_doc", lambda doc_json: doc2)
    calls = _planner_decides(fake, [
        {"lines": [1], "kind": "new_request", "project": "출근해", "request": "회사 이름 칸 문구 변경", "reason": "새 일"},
        {"lines": [2], "kind": "detail", "detail_of": 1},
        {"lines": [3], "kind": "not_request"}])
    r = O.run_pipeline("run-now")
    rv = lambda: [c for c in calls if "doc-change-review" in c["prompt"]]  # noqa: E731
    dc = r["summary"]["doc_changes"]
    assert dc["changed"] == 3 and len(rv()) == 1 and rv()[0]["agent"] == "planner"
    sent = json.loads(rv()[0]["prompt"].split("자료:\n", 1)[1].split("\n\n### 결과", 1)[0])
    lines = [x["text"] for sec in sent for x in sec["changed_lines"]]
    assert lines == tail                                                 # 이미 업무 항목인 줄은 묻지 않음
    assert len(dc["new"]) == 1 and len(dc["detail"]) == 1 and len(dc["ignored"]) == 1
    tid = dc["new"][0]["task_id"]
    with session() as s:
        t = s.get(M.Task, tid)
        assert t.project_id == "chulgeun" and t.title == "회사 이름 칸 문구 변경" and "맨 위 칸" in t.detail
        src = s.scalars(select(M.TaskSource).where(M.TaskSource.task_id == tid)).one()
    assert text_at(doc2, src.tab_id, src.start_index, src.end_index) == tail[0]   # 나중에 취소선 그을 자리
    r = O.run_pipeline("run-now")                                         # 그대로면 다시 묻지 않음
    assert r["summary"]["doc_changes"]["changed"] == 0 and len(rv()) == 1


def test_02g_update_reopens_blocked_task_and_blocked_review_retries(fake, git_project, monkeypatch):
    put_setting("toggles", {"doc_auto_read": True, "task_auto_analyze": True})
    doc = make_doc(ITEMS[:1])
    monkeypatch.setattr(O, "_read_doc", lambda doc_json: doc)
    _planner_decides(fake, [])
    O.run_pipeline("run-now")                                            # 기준 저장 + 항목 1건 분석 → 모호 → BLOCKED
    with session() as s:
        t = s.scalars(select(M.Task)).one()
        tid, st = t.id, t.status
    assert st == "BLOCKED"
    doc2 = make_doc(ITEMS[:1], tail=["금요일이 5번인 달은 5칸으로 해 줘"])
    monkeypatch.setattr(O, "_read_doc", lambda doc_json: doc2)
    bad = {"ready": False, "installed": True, "detail": "상태 확인 실패"}
    monkeypatch.setattr(runner, "cli_status", lambda force=False: bad)
    r = O.run_pipeline("run-now")
    assert "다음 확인 때 다시" in r["summary"]["doc_changes"]["error"]        # 못 물어봄 → 저장본 그대로
    monkeypatch.setattr(runner, "cli_status", lambda force=False: {"ready": True, "installed": True, "detail": "정상"})
    _planner_decides(fake, [{"lines": [1], "kind": "update_request", "task_id": tid}])
    put_setting("toggles", {"doc_auto_read": True, "task_auto_analyze": False})
    r = O.run_pipeline("run-now")
    assert r["summary"]["doc_changes"]["changed"] == 1 and "판단하지 않음" in r["summary"]["doc_changes"]["note"]
    put_setting("toggles", {"doc_auto_read": True, "task_auto_analyze": True})
    r = O.run_pipeline("run-now")
    assert r["summary"]["doc_changes"]["updated"][0]["task_id"] == tid
    with session() as s:
        t = s.get(M.Task, tid)
        assert "5칸" in t.detail
        reopened = s.scalars(select(M.AuditLog).where(M.AuditLog.target == tid, M.AuditLog.note.contains("요구가 바뀜"))).all()
    assert reopened and reopened[0].after == {"status": "NEW"}            # BLOCKED → NEW → 다시 분석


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
        if "mode=agree" in prompt:
            return stream(block({"agreement": {"endpoints": [{"method": "GET", "path": "/api/weeks", "response": {"weeks": "int"}}]},
                                 "concerns": [], "agree": True}))
        if agent == "integrator":
            return stream(block({"passed": True, "checks": [{"name": "API 호환", "result": "pass", "detail": ""}],
                                 "rework": [], "summary": "통합 이상 없음"}))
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
    dev = next(c for c in calls if c["agent"] == "backend-developer" and "작업 패킷" in c["prompt"])
    assert "worktrees" in dev["cwd"] and "acceptEdits" in dev["cmd"] and "Bash(git push:*)" in dev["cmd"]
    # 명세 20: 개발자마다 자기 작업 공간, 작업 전에 API 약속, 끝나면 통합 검토
    fe = next(c for c in calls if c["agent"] == "frontend-developer" and "작업 패킷" in c["prompt"])
    assert dev["cwd"].endswith("-s1") and fe["cwd"].endswith("-s2") and dev["cwd"] != fe["cwd"]
    order = [(c["agent"], "mode=agree" in c["prompt"]) for c in calls]
    assert order.index(("backend-developer", True)) < order.index(("backend-developer", False))
    assert '"contract"' in dev["prompt"] and "/api/weeks" in dev["prompt"]
    assert any(c["agent"] == "integrator" for c in calls)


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
    assert len(keys) == len(set(keys)) == len(registry.CORE_AGENTS) + 30
    office._validate(lay)
    assert sum(1 for f in lay["floors"] for z in f["zones"] if z.get("dept") == "development") > 1


def _parallel_script(shared_owner: str | None):
    """두 개발자가 같은 파일(app/common.py)을 고침 → 통합 때 충돌/공통 파일 위반 → 다시 맡김 → 해결."""
    base = leader_script()
    seen: dict[str, int] = {}

    def script(agent, prompt, cwd, cmd):
        if agent == "team-leader" and "mode=plan" in prompt:
            plan = {"category": "기능 개발", "priority": "normal", "difficulty": 3, "risk": "low", "needs_clarification": False,
                    "questions": [], "developers_needed": 2, "parallel_groups": [["s1", "s2"]], "meeting": {"needed": False},
                    "subtasks": [{"key": "s1", "assignee": "backend-developer", "goal": "API", "files": ["app/feature.py", "app/common.py"]},
                                 {"key": "s2", "assignee": "frontend-developer", "goal": "화면", "files": ["app/ui.py"]}]}
            if shared_owner:
                plan["shared_files"] = [{"path": "app/common.py", "owner": shared_owner}]
            return stream(block(plan))
        if agent in ("backend-developer", "frontend-developer") and "작업 패킷" in prompt:
            n = seen[agent] = seen.get(agent, 0) + 1
            p = Path(cwd, "app", "common.py")
            if agent == "backend-developer":
                Path(cwd, "app", "feature.py").write_text("x = 1\n", encoding="utf-8")
                p.write_text("API = 'v1'\n", encoding="utf-8")
            elif n == 1:
                Path(cwd, "app", "ui.py").write_text("y = 1\n", encoding="utf-8")
                p.write_text("UI = 'v1'\n", encoding="utf-8")       # 남의 담당 파일·같은 줄 → 충돌
            else:
                assert "<<<<<<<" in p.read_text(encoding="utf-8") or "되돌려라" in prompt or "합치지 못함" in prompt
                p.write_text("API = 'v1'\n", encoding="utf-8")      # 통합 내용 그대로 두고 충돌 해결
            return stream(block({"status": "done", "summary": f"{agent} {n}차", "changed_files": [], "checks_run": [],
                                 "notes": "", "questions": []}))
        return base(agent, prompt, cwd, cmd)
    return script


@pytest.mark.parametrize("owner", [None, "s1"])
def test_20b_parallel_conflict_or_shared_file_goes_back_to_developer(fake, toggles_on, git_project, owner):
    calls = fake(_parallel_script(owner))
    put_setting("limits", {"max_rework": 2})
    tid = _first_chulgeun_task()
    O.analyze(tid)
    assert O.execute(tid) == "DONE"
    with session() as s:
        t = s.get(M.Task, tid)
        rounds = t.result["integration"]["rounds"]
    first = rounds[0]
    if owner:   # 공통 파일 담당(s1)이 아닌 s2 가 고침 → 위반으로 돌려보냄
        assert first["violations"] and first["violations"][0]["key"] == "s2" and "공통 파일" in first["violations"][0]["reason"]
    else:       # 담당 지정 없음 → 합칠 때 충돌 → s2 에게 다시
        assert first["conflicts"] and first["conflicts"][0]["key"] == "s2"
    assert [m["key"] for m in rounds[-1]["merged"]] == ["s2"] and rounds[-1]["integrator"]["passed"]
    fe = [c for c in calls if c["agent"] == "frontend-developer" and "작업 패킷" in c["prompt"]]
    assert len(fe) == 2 and ("되돌려라" in fe[1]["prompt"] or "합치지 못함" in fe[1]["prompt"])
    integ = Path(t.result["worktree"]) / "app"
    assert (integ / "common.py").read_text(encoding="utf-8") == "API = 'v1'\n" and (integ / "ui.py").exists()
    assert not Path(fe[0]["cwd"]).exists()                      # 개발자 작업 폴더는 정리(브랜치는 남음)
    br = subprocess.run(["git", "-C", str(git_project), "branch", "--list", "aiw/*"], capture_output=True, text=True).stdout
    assert "-s1" in br and "-s2" in br


def test_20c_developer_count_follows_settings_and_difficulty():
    from app import devteam
    assert devteam.dev_cap({"difficulty": 2, "developers_needed": 2}) == 2
    assert devteam.dev_cap({"difficulty": 4}) == 3 and devteam.dev_cap({"developers_needed": 3}) == 3
    put_setting("limits", {"dev_parallel": 1, "dev_parallel_max": 2})
    assert devteam.dev_cap({"difficulty": 1}) == 1 and devteam.dev_cap({"difficulty": 5}) == 2
    assert {"frontend-developer", "backend-developer", "data-developer"} <= devteam.writer_ids()
    assert "integrator" not in devteam.writer_ids()


def test_20d_office_shows_running_developer_work_only():
    from app import main as A
    from app.core import emit
    with session() as s:
        s.add(M.Task(id="T-20261205-aaaaaa", title="출근해 출석 화면", status="IN_PROGRESS", project_id=None))
        s.add(M.Task(id="T-20261205-aaaaaa-s1", parent_id="T-20261205-aaaaaa", key="s1", title="화면",
                     status="IN_PROGRESS", files=["frontend/src/Att.tsx"], assignee_id="frontend-developer"))
        s.add(M.Task(id="T-20261205-aaaaaa-s2", parent_id="T-20261205-aaaaaa", key="s2", title="API",
                     status="DONE", files=["backend/att.py"], assignee_id="backend-developer"))
    with session() as s:
        s.add(M.AgentRun(id="R1", agent_id="frontend-developer", task_id="T-20261205-aaaaaa-s1", purpose="work",
                         status="running", cwd="C:/wt/T-1-s1"))
        s.add(M.AgentRun(id="R2", agent_id="backend-developer", task_id="T-20261205-aaaaaa-s2", purpose="work",
                         status="running", cwd="C:/wt/T-1-s2"))
        s.add(M.AgentRun(id="R3", agent_id="data-developer", task_id="T-20261205-aaaaaa", purpose="work",
                         status="done", cwd="C:/wt/x"))
    emit("agent_progress", agent_id="frontend-developer", task_id="T-20261205-aaaaaa-s1", run_id="R1",
         message="Edit", data={"tool": "Edit", "file": "C:\\wt\\T-1-s1\\frontend\\src\\Att.tsx"})
    emit("agent_progress", agent_id="frontend-developer", task_id="T-20261205-aaaaaa-s1", run_id="R1",
         message="Read", data={"tool": "Read"})
    with session() as s:
        fe = A._agent_view(s.get(M.Agent, "frontend-developer"), s)
        dd = A._agent_view(s.get(M.Agent, "data-developer"), s)
    w = fe["work"]
    assert w["key"] == "s1" and w["root_id"] == "T-20261205-aaaaaa" and w["purpose"] == "개발"
    assert w["files"] == ["frontend/src/Att.tsx"] and w["files_touched"] == ["frontend/src/Att.tsx"]
    assert w["progress"] == {"done": 1, "total": 2} and w["collaborators"] == ["backend-developer"]
    assert dd["work"] is None            # 끝난 실행은 '작업 중'으로 보이지 않는다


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
