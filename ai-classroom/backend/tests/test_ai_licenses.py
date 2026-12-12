"""Claude Code 이용권: 정책 확인 전 잠금, 좌석 배정·회수, 비용(실제/예상) 구분, 학교 격리, 교사·학생 보기."""
from datetime import date, timedelta

from helpers import live_session, ready_student


def _lic_body(mode="org_seat", seats=2):
    return {"billing_mode": mode, "name": "Claude 팀 좌석", "seats": seats, "starts_on": str(date.today() - timedelta(days=1)), "ends_on": str(date.today() + timedelta(days=90)), "monthly_budget_usd": 50, "est_monthly_cost_usd": 60}


def test_policy_gate_then_assign_and_costs(as_user):
    sup = as_user("super")
    admin = as_user("demo-admin")
    # 1) 정책 확인 전: 어떤 방식도 만들 수 없다
    pol = sup.get("/api/super/ai-licenses/policy").json()
    assert all(not m["allowed"] for m in pol["state"]["modes"].values()) and len(pol["findings"]) >= 4
    assert "18" in pol["findings"][0]["finding"]
    r = admin.post("/api/school/ai-licenses", json=_lic_body())
    assert r.status_code == 403 and "정책 확인" in r.json()["detail"]
    # 2) 확인 없이 허용하거나 근거 없이 허용할 수 없다
    assert sup.put("/api/super/ai-licenses/policy", json={"modes": {"org_seat": {"verified": False, "allowed": True, "note": "x"}}}).status_code == 400
    assert sup.put("/api/super/ai-licenses/policy", json={"modes": {"org_seat": {"verified": True, "allowed": True, "note": ""}}}).status_code == 400
    ok = sup.put("/api/super/ai-licenses/policy", json={"modes": {"org_seat": {"verified": True, "allowed": True, "note": "Anthropic 영업 담당 서면 답변(시험용)"}, "personal": {"verified": True, "allowed": False, "note": "소비자 약관 18세 이상"}}})
    assert ok.status_code == 200 and ok.json()["modes"]["org_seat"]["allowed"] is True
    assert admin.post("/api/school/ai-licenses", json=_lic_body("personal")).status_code == 403  # 확인했지만 허용 안 함
    lic = admin.post("/api/school/ai-licenses", json=_lic_body()).json()
    assert lic["seats"] == 2 and lic["active"]
    students = admin.get("/api/school/users", params={"role": "student"}).json()
    ids = [s["id"] for s in students[:3]]
    # 3) 좌석 2개: 셋째는 거절, 같은 사람 중복 배정은 건너뜀
    r = admin.post(f"/api/school/ai-licenses/{lic['id']}/assignments", json={"user_ids": ids})
    assert r.status_code == 409 and "좌석" in r.json()["detail"]
    assert admin.post(f"/api/school/ai-licenses/{lic['id']}/assignments", json={"user_ids": ids[:2]}).json()["added"] == 2
    assert admin.post(f"/api/school/ai-licenses/{lic['id']}/assignments", json={"user_ids": ids[:1]}).json()["added"] == 0
    asg = admin.get(f"/api/school/ai-licenses/{lic['id']}/assignments").json()
    assert len(asg) == 2
    # 4) 학생·교사 보기(계정 정보는 묻지 않음)
    t = as_user("demo-teacher")
    sess = live_session(t)
    s1 = next(s for s in students if s["id"] == ids[0])
    st = as_user(s1["username"])
    ready_student(st, sess)
    mine = st.get("/api/student/ai-license").json()
    assert mine["license"]["billing_mode"] == "org_seat" and "비밀번호" in mine["never"]
    view = t.get(f"/api/teacher/sessions/{sess['id']}/ai-licenses").json()
    row = next(x for x in view["students"] if x["student_id"] == ids[0])
    assert row["license"]["license_name"] == "Claude 팀 좌석"
    # 5) 회수
    admin.delete(f"/api/school/ai-licenses/{lic['id']}/assignments/{asg[0]['id']}")
    assert admin.post(f"/api/school/ai-licenses/{lic['id']}/assignments", json={"user_ids": [ids[2]]}).json()["added"] == 1
    # 6) 비용: 실제·예상 구분, 예산 초과 표시
    month = date.today().strftime("%Y-%m")
    admin.post("/api/school/ai-cost-records", json={"license_id": lic["id"], "month": month, "amount_usd": 70, "kind": "actual", "note": "청구서"})
    admin.post("/api/school/ai-cost-records", json={"license_id": lic["id"], "month": month, "amount_usd": 60, "kind": "estimate"})
    summary = admin.get("/api/school/ai-licenses").json()["cost_summary"]
    cur = next(c for c in summary if c["month"] == month)
    assert cur["actual_usd"] == 70 and cur["estimate_usd"] == 60
    allc = sup.get("/api/super/ai-licenses").json()
    c = next(x for x in allc["costs"] if x["month"] == month and x["school_name"] == "데모고등학교")
    assert c["over_budget"] is True  # 실제 70 > 예산 50
    # 7) 다른 학교 접근 차단
    other = as_user("other-admin")
    assert other.get(f"/api/school/ai-licenses/{lic['id']}/assignments").status_code == 404
    assert other.post(f"/api/school/ai-licenses/{lic['id']}/assignments", json={"user_ids": [ids[0]]}).status_code == 404
    assert admin.post(f"/api/school/ai-licenses/{lic['id']}/assignments", json={"user_ids": [other.me["id"]]}).status_code == 400
    # 8) 이용권 종료 → 배정 회수
    admin.patch(f"/api/school/ai-licenses/{lic['id']}", json={"status": "ended"})
    assert st.get("/api/student/ai-license").json()["license"] is None
    # 학생은 관리 API 를 못 쓴다
    assert st.get("/api/school/ai-licenses").status_code == 403 and st.get("/api/super/ai-licenses").status_code == 403
    # 정책 원상 복구
    sup.put("/api/super/ai-licenses/policy", json={"modes": {}})
    t.post(f"/api/teacher/sessions/{sess['id']}/end")
