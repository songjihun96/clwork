"""시험·채점(AI 제안 포함)·과제·종합 성적·출석(온라인·QR)."""

import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.db import utcnow
from app.models import ExamAttempt, User, WatchSession
from app.services import ai

from conftest import db_session


@pytest.fixture
def fake_ai():
    calls = []

    def provider(feature, system, prompt, schema):
        calls.append({"feature": feature, "prompt": prompt})
        if feature == "grade":
            return json.dumps({"score": 15, "rationale": "핵심을 대부분 언급", "criteria": [
                {"criterion": "위험 요소 파악", "met": True, "comment": "언급함"}]}), {"input_tokens": 100, "output_tokens": 50}, "test-model"
        if feature == "feedback":
            return json.dumps({"strengths": ["구체적"], "improvements": ["근거 보강"], "summary": "좋습니다",
                               "suggested_score": 80}), {"input_tokens": 100, "output_tokens": 50}, "test-model"
        if feature == "qa":
            return json.dumps({"answer": "안전모를 착용해야 합니다 [1]", "citations": [1], "grounded": True, "off_topic": False}), \
                {"input_tokens": 120, "output_tokens": 30}, "test-model"
        if feature == "quiz_gen":
            return json.dumps({"questions": [
                {"qtype": "single", "body": "작업장 출입 시 필수 보호구는?", "options": ["안전모", "모자", "두건", "없음"], "answer": ["0"],
                 "explanation": "자막 근거", "difficulty": "easy", "source_label": "1강 0:00"},
                {"qtype": "ox", "body": "비상구는 작업 전에 확인한다.", "options": [], "answer": ["true"], "explanation": "근거",
                 "difficulty": "easy", "source_label": "1강 0:30"}]}), {"input_tokens": 300, "output_tokens": 200}, "test-model"
        raise RuntimeError("unexpected feature " + feature)
    ai.set_test_provider(provider)
    yield calls
    ai.set_test_provider(None)


def _exam_setup(as_, make_course, **exam_kw):
    cid, (lid,) = make_course("평가 강의", seconds=60)
    t = as_("admin")
    q = []
    for body in [
        {"qtype": "single", "body": f"보호구는? {cid}", "options": ["안전모", "모자"], "answer": ["0"], "points": 10, "category": "보호구"},
        {"qtype": "ox", "body": f"사고 시 계속 일한다 {cid}", "answer": ["false"], "points": 10, "category": "비상"},
        {"qtype": "short", "body": f"화재 신고 번호 {cid}", "answer": ["119"], "points": 10},
        {"qtype": "multi", "body": f"보호구 고르기 {cid}", "options": ["안전모", "안전화", "슬리퍼"], "answer": ["0", "1"], "points": 10},
    ]:
        r = t.post("/api/admin/questions", json={"course_id": cid, **body})
        assert r.status_code == 200, r.text
        q.append(r.json()["id"])
    e = t.post("/api/admin/exams", json={"course_id": cid, "title": "평가", "max_attempts": 2, "pass_score": 60, **exam_kw}).json()
    t.post(f"/api/admin/exams/{e['id']}/questions", json={"question_ids": q})
    return cid, e["id"], q


def test_duplicate_question_blocked(as_, make_course):
    cid, _ = make_course("중복", seconds=10)
    t = as_("admin")
    body = {"course_id": cid, "qtype": "ox", "body": "같은 문제입니다", "answer": ["true"]}
    assert t.post("/api/admin/questions", json=body).status_code == 200
    r = t.post("/api/admin/questions", json={**body, "body": "같은  문제입니다 "})
    assert r.status_code == 409


def test_exam_flow_autograde(as_, make_course):
    cid, eid, _ = _exam_setup(as_, make_course, shuffle_questions=True, shuffle_options=True)
    t = as_("admin")
    assert t.patch(f"/api/admin/exams/{eid}", json={"status": "published"}).status_code == 200
    kim = as_("kim")
    assert kim.post(f"/api/exams/{eid}/attempts").status_code == 403  # 미수강
    kim.post(f"/api/courses/{cid}/enroll")
    a = kim.post(f"/api/exams/{eid}/attempts").json()
    assert all("answer" not in it for it in a["items"])
    answers = []
    for it in a["items"]:
        if it["qtype"] == "single":
            answers.append({"exam_question_id": it["exam_question_id"], "response": ["0"]})
        elif it["qtype"] == "ox":
            answers.append({"exam_question_id": it["exam_question_id"], "response": ["true"]})  # 오답
        elif it["qtype"] == "short":
            answers.append({"exam_question_id": it["exam_question_id"], "response": [" 119 "]})
        else:
            answers.append({"exam_question_id": it["exam_question_id"], "response": ["1", "0"]})
    assert kim.put(f"/api/attempts/{a['attempt_id']}/answers", json={"answers": answers}).status_code == 200
    kim.post(f"/api/attempts/{a['attempt_id']}/events", json={"kind": "blur"})
    res = kim.post(f"/api/attempts/{a['attempt_id']}/submit").json()
    assert res["status"] == "graded" and res["score"] == 75.0 and res["passed"] is True
    assert any("answer" in it for it in res["items"])  # 제출 후 정답 공개
    assert kim.post(f"/api/attempts/{a['attempt_id']}/submit").status_code == 409
    st = t.get(f"/api/admin/exams/{eid}/stats").json()
    assert st["attempts"] == 1 and st["average"] == 75.0
    ox = next(q for q in st["questions"] if q["qtype"] == "ox")
    assert ox["wrong_rate"] == 1.0
    atts = t.get(f"/api/admin/exams/{eid}/attempts").json()["items"]
    assert atts[0]["integrity"].get("blur") == 1 and "fast_submit" in atts[0]["integrity"]
    # 재응시 1회 더 가능, 그다음은 불가
    a2 = kim.post(f"/api/exams/{eid}/attempts").json()
    kim.post(f"/api/attempts/{a2['attempt_id']}/submit")
    assert kim.post(f"/api/exams/{eid}/attempts").status_code == 403


def test_time_limit_auto_submit(as_, make_course):
    cid, eid, _ = _exam_setup(as_, make_course, time_limit_minutes=1)
    as_("admin").patch(f"/api/admin/exams/{eid}", json={"status": "published"})
    kim = as_("kim")
    kim.post(f"/api/courses/{cid}/enroll")
    a = kim.post(f"/api/exams/{eid}/attempts").json()
    with db_session() as s:
        att = s.get(ExamAttempt, a["attempt_id"])
        att.deadline_at = utcnow() - timedelta(minutes=1)
        s.commit()
    r = kim.put(f"/api/attempts/{a['attempt_id']}/answers", json={"answers": []})
    assert r.status_code == 403
    view = kim.get(f"/api/attempts/{a['attempt_id']}").json()
    assert view["status"] == "graded" and view["score"] == 0


def test_essay_ai_suggestion_then_manual_final(as_, make_course, fake_ai):
    cid, _ = make_course("서술형", seconds=60)
    t = as_("admin")
    qid = t.post("/api/admin/questions", json={"course_id": cid, "qtype": "essay", "body": f"위험성 평가가 필요한 이유 {cid}",
                                               "rubric": "위험 파악·예방", "points": 20}).json()["id"]
    eid = t.post("/api/admin/exams", json={"course_id": cid, "title": "서술 평가"}).json()["id"]
    t.post(f"/api/admin/exams/{eid}/questions", json={"question_ids": [qid]})
    t.patch(f"/api/admin/exams/{eid}", json={"status": "published"})
    kim = as_("kim")
    kim.post(f"/api/courses/{cid}/enroll")
    a = kim.post(f"/api/exams/{eid}/attempts").json()
    eqid = a["items"][0]["exam_question_id"]
    kim.put(f"/api/attempts/{a['attempt_id']}/answers",
            json={"answers": [{"exam_question_id": eqid, "response": ["위험을 미리 찾고 보고해 사고를 막습니다. 연락처 010-1234-5678"]}]})
    res = kim.post(f"/api/attempts/{a['attempt_id']}/submit").json()
    assert res["status"] == "submitted" and res["passed"] is None  # 검토 대기
    detail = t.get(f"/api/admin/attempts/{a['attempt_id']}").json()
    ans_id = detail["items"][0]["answer_id"]
    r = t.post(f"/api/admin/answers/{ans_id}/ai-grade")
    assert r.status_code == 200 and r.json()["ai_score"] == 15
    assert "010-1234-5678" not in fake_ai[-1]["prompt"]  # 개인정보는 가려서 보냈다
    assert kim.get(f"/api/attempts/{a['attempt_id']}").json()["status"] == "submitted"  # AI 점수로 확정되지 않는다
    r = t.post(f"/api/admin/answers/{ans_id}/grade", json={"score": 18, "feedback": "좋음", "reason": "AI 15점 검토 후 상향"})
    assert r.json()["attempt_status"] == "graded" and r.json()["score"] == 90.0


def test_ai_question_generation_is_draft(as_, make_course, fake_ai):
    cid, _ = make_course("AI 출제", seconds=60, description="작업장 출입 시 안전모 착용, 비상구 확인")
    t = as_("admin")
    r = t.post("/api/admin/questions/generate", json={"course_id": cid, "count": 2})
    assert r.status_code == 200, r.text
    made = r.json()["created"]
    assert len(made) == 2 and all(q["status"] == "draft" and q["source"] == "ai" for q in made)
    eid = t.post("/api/admin/exams", json={"course_id": cid, "title": "AI 문제 시험"}).json()["id"]
    t.post(f"/api/admin/exams/{eid}/questions", json={"question_ids": [q["id"] for q in made]})
    r = t.patch(f"/api/admin/exams/{eid}", json={"status": "published"})
    assert r.status_code == 400  # 승인 전 공개 불가
    for q in made:
        t.patch(f"/api/admin/questions/{q['id']}", json={"status": "approved"})
    assert t.patch(f"/api/admin/exams/{eid}", json={"status": "published"}).status_code == 200
    r = t.post("/api/admin/questions/generate", json={"course_id": cid, "count": 2})
    assert len(r.json()["created"]) == 0 and len(r.json()["skipped"]) == 2  # 중복 검사


def test_assignment_flow(as_, make_course, fake_ai):
    cid, _ = make_course("과제 강의", seconds=60)
    t = as_("admin")
    a = t.post("/api/admin/assignments", json={"course_id": cid, "title": "보고서", "allowed_ext": ["pdf", "txt"],
                                               "due_at": (utcnow() + timedelta(days=1)).isoformat(), "max_score": 100}).json()
    t.patch(f"/api/admin/assignments/{a['id']}", json={"status": "published"})
    kim, lee = as_("kim"), as_("lee")
    kim.post(f"/api/courses/{cid}/enroll")
    lee.post(f"/api/courses/{cid}/enroll")
    r = kim.post(f"/api/assignments/{a['id']}/submit", data={"text": "위험 요소 세 가지"},
                 files=[("files", ("bad.exe", b"MZ....", "application/octet-stream"))])
    assert r.status_code == 400
    r = kim.post(f"/api/assignments/{a['id']}/submit", data={"text": "위험 요소: 바닥 기름, 낙하물, 소화기 위치"},
                 files=[("files", ("note.txt", "첨부 메모입니다".encode(), "text/plain"))])
    assert r.status_code == 200, r.text
    sub = r.json()
    assert sub["late"] is False and len(sub["files"]) == 1
    # 수정 제출: 파일은 남기고 글만 바꾼다
    r = kim.post(f"/api/assignments/{a['id']}/submit", data={"text": "수정본", "keep_file_ids": str(sub["files"][0]["id"])})
    assert r.json()["version"] == 2 and len(r.json()["files"]) == 1
    listing = t.get(f"/api/admin/assignments/{a['id']}/submissions").json()
    assert len(listing["items"]) == 1 and any(m["login_id"] == "lee" for m in listing["missing"])
    sid = listing["items"][0]["id"]
    r = t.post(f"/api/admin/submissions/{sid}/ai-feedback")
    assert r.status_code == 200
    assert kim.get(f"/api/assignments/{a['id']}").json()["submission"]["ai_feedback"] is None  # 검토 전 비공개
    r = t.post(f"/api/admin/submissions/{sid}/review", json={"score": 85, "feedback": "잘했습니다", "release_ai_feedback": True})
    assert r.json()["status"] == "graded"
    mine = kim.get(f"/api/assignments/{a['id']}").json()["submission"]
    assert mine["score"] == 85 and mine["ai_feedback"]
    assert kim.post(f"/api/assignments/{a['id']}/submit", data={"text": "또"}).status_code == 409
    t.post(f"/api/admin/submissions/{sid}/review", json={"action": "resubmit", "feedback": "보완"})
    st = t.get(f"/api/admin/assignments/{a['id']}/stats").json()
    assert st["submitted"] == 1 and st["missing"] >= 1


def test_grades_weighting(as_, make_course):
    cid, (lid,) = make_course("성적 강의", seconds=100)
    t = as_("admin")
    cur = t.post("/api/admin/curricula", json={"title": "성적 과정"}).json()
    t.post(f"/api/admin/curricula/{cur['id']}/items", json={"course_id": cid})
    t.patch(f"/api/admin/curricula/{cur['id']}", json={"status": "published"})
    with db_session() as s:
        uid = s.scalar(select(User).where(User.login_id == "park")).id
    t.post("/api/admin/enrollments", json={"curriculum_id": cur["id"], "user_ids": [uid]})
    assert t.put(f"/api/admin/curricula/{cur['id']}/grading",
                 json={"weight_video": 50, "weight_exam": 30, "weight_assignment": 30}).status_code == 400
    t.put(f"/api/admin/curricula/{cur['id']}/grading", json={"weight_video": 40, "weight_exam": 40, "weight_assignment": 20})
    park = as_("park")
    sid = park.post(f"/api/learn/lessons/{lid}/watch/start", json={}).json()["session_id"]
    with db_session() as s:
        ws = s.scalar(select(WatchSession).where(WatchSession.sid == sid))
        ws.started_at -= timedelta(seconds=200)
        s.commit()
    park.post(f"/api/learn/lessons/{lid}/watch/beat", json={"session_id": sid, "seq": 1, "position": 100, "segments": [[0, 100, 1]]})
    gb = t.get(f"/api/admin/curricula/{cur['id']}/gradebook").json()
    row = next(i for i in gb["items"] if i["user"]["login_id"] == "park")
    # 시험·과제가 없는 과정 → 영상 점수만으로 100
    assert row["video"] == 100 and row["exam"] is None and row["total"] == 100 and row["passed"] is True
    r = t.post(f"/api/admin/grade-results/{row['result_id']}/override", json={"total": 55, "reason": "부정행위 확인"})
    assert r.json()["passed"] is False
    hist = t.get(f"/api/admin/grade-history?user_id={uid}").json()["items"]
    assert any(h["reason"] == "부정행위 확인" for h in hist)
    x = t.get(f"/api/admin/curricula/{cur['id']}/gradebook/export?fmt=xlsx")
    assert x.status_code == 200 and x.content[:2] == b"PK"


def test_attendance_online_and_qr(as_, make_course):
    cid, (lid,) = make_course("출석 강의", seconds=1200)
    t = as_("admin")
    cur = t.post("/api/admin/curricula", json={"title": "출석 과정"}).json()
    t.post(f"/api/admin/curricula/{cur['id']}/items", json={"course_id": cid})
    with db_session() as s:
        ids = {u.login_id: u.id for u in s.scalars(select(User).where(User.login_id.in_(["kim", "lee"])))}
    t.post("/api/admin/enrollments", json={"curriculum_id": cur["id"], "user_ids": list(ids.values())})
    t.put(f"/api/admin/curricula/{cur['id']}/attendance-policy", json={"min_watch_minutes": 5})
    today = utcnow().astimezone().date().isoformat()
    sess = t.post(f"/api/admin/curricula/{cur['id']}/attendance-sessions", json={"day": today, "kind": "online"}).json()
    # 로그인만 한 lee 는 출석이 아니다. kim 은 6분 시청
    as_("lee")
    kim = as_("kim")
    sid = kim.post(f"/api/learn/lessons/{lid}/watch/start", json={}).json()["session_id"]
    with db_session() as s:
        ws = s.scalar(select(WatchSession).where(WatchSession.sid == sid))
        ws.started_at -= timedelta(minutes=7)
        s.commit()
    kim.post(f"/api/learn/lessons/{lid}/watch/beat", json={"session_id": sid, "seq": 1, "position": 360, "segments": [[0, 360, 1]]})
    t.post(f"/api/admin/attendance-sessions/{sess['id']}/evaluate")
    recs = {r["user"]["login_id"]: r for r in t.get(f"/api/admin/attendance-sessions/{sess['id']}/records").json()["items"]}
    assert recs["kim"]["status"] == "present" and recs["lee"]["status"] in ("pending", "absent")
    # 수동 수정은 이력이 남는다
    r = t.patch(f"/api/admin/attendance-records/{recs['lee']['id']}", json={"status": "excused", "reason": "출장"})
    assert r.status_code == 200
    assert t.get(f"/api/admin/attendance-records/{recs['lee']['id']}/history").json()["items"][0]["reason"] == "출장"
    # 오프라인 QR
    now = utcnow()
    off = t.post(f"/api/admin/curricula/{cur['id']}/attendance-sessions",
                 json={"day": today, "kind": "offline", "title": "집합 교육", "opens_at": (now - timedelta(minutes=5)).isoformat(),
                       "closes_at": (now + timedelta(hours=1)).isoformat()}).json()
    qr = t.get(f"/api/admin/attendance-sessions/{off['id']}/qr").json()
    assert kim.post("/api/attendance/checkin", json={"session_id": off["id"], "code": "deadbeef00"}).status_code == 403
    r = kim.post("/api/attendance/checkin", json={"session_id": off["id"], "code": qr["code"]})
    assert r.status_code == 200 and r.json()["status"] == "present"
    assert kim.post("/api/attendance/checkin", json={"session_id": off["id"], "code": qr["code"]}).status_code == 409
    assert as_("park").post("/api/attendance/checkin", json={"session_id": off["id"], "code": qr["code"]}).status_code == 403
    st = t.get(f"/api/admin/curricula/{cur['id']}/attendance-stats").json()
    assert st["per_day"] and any(u["present"] >= 1 for u in st["per_user"])
    x = t.get(f"/api/admin/curricula/{cur['id']}/attendance-export?fmt=csv")
    assert x.status_code == 200 and "출석" in x.text
