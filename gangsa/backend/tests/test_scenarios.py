"""명세서 10장 '검수 시나리오(최소)' 8개를 실제 API 로 확인한다.

실행: cd backend && .venv/Scripts/python -m pytest -q
"""
import os
import tempfile
from datetime import date, timedelta

_tmp = tempfile.mkdtemp()
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/t.db"
os.environ["STORAGE_DIR"] = f"{_tmp}/storage"
os.environ["SMTP_HOST"] = ""

import pyotp  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import MailLog, Posting, RateEvent, Settlement, Teacher  # noqa: E402
from app.seed import ADMIN_OTP, seed  # noqa: E402
from app.services import ensure_fields  # noqa: E402

PW = "demo1234"


@pytest.fixture(scope="module", autouse=True)
def data():
    Base.metadata.create_all(engine)
    db = SessionLocal()
    ensure_fields(db)
    seed(db)
    db.close()
    yield


def client(role=None, email=None):
    # 시험은 한 IP 에서 수십 번 로그인하므로 로그인 횟수 제한 기록을 비운다(제한 자체는 test_rate_limit 에서 확인)
    db = SessionLocal()
    db.query(RateEvent).delete()
    db.commit()
    db.close()
    c = TestClient(app)
    if role == "admin":
        r = c.post("/api/auth/admin-login", json={"email": "admin@example.com", "password": PW, "otp": pyotp.TOTP(ADMIN_OTP).now()})
    elif role:
        r = c.post("/api/auth/login", json={"role": role, "email": email, "password": PW})
    if role:
        assert r.status_code == 200, r.text
    return c


T1 = ("teacher", "jh.park@goe.go.kr")      # 직업계고 인증 교사
T2 = ("teacher", "sm.lee@sen.go.kr")       # 중학교 인증 교사
T3 = ("teacher", "yh.choi@gmail.com")      # 인증 대기
I1 = ("instructor", "i1@example.com")      # 프로
I3 = ("instructor", "i3@example.com")      # 무료(예시 데이터에서 이번 달 1건 이미 지원)
I5 = ("instructor", "i5@example.com")      # 무료, 이번 달 지원 없음


def fields(c):
    return {f["id"]: f for f in c.get("/api/boot").json()["fields"]}


# 1) 학교급 구분
def test_track_separation():
    for who, tr in ((T1, "voc"), (T2, "mid")):
        c = client(*who)
        fm = fields(c)
        items = c.get("/api/teacher/instructors").json()["items"]
        assert items
        for p in items:
            assert all(f["tr"] == tr for f in p["fields"]), p
        # 다른 학교급 분야로 찾으면 무시되고, 다른 학교급 강사 프로필은 404
        other = next(fid for fid, f in fm.items() if f["tr"] != tr)
        assert all(all(f["tr"] == tr for f in p["fields"]) for p in c.get(f"/api/teacher/instructors?field={other}").json()["items"])
    # i1(김도윤)은 직업계고만 → 중학교 선생님은 못 본다
    c2 = client(*T2)
    i1 = client(*I1).get("/api/instructor/profile").json()["id"]
    assert c2.get(f"/api/teacher/instructors/{i1}").status_code == 404


# 2) 공고 · 무료 월 1회 · 프로 파일 첨부
def test_posting_and_free_limit():
    t = client(*T1)
    fm = fields(t)
    voc = next(fid for fid, f in fm.items() if f["tr"] == "voc")
    today = date.today()
    body = {"title": "시험 공고", "fieldId": voc, "target": "고2 30명", "hours": 2, "date": str(today + timedelta(days=10)),
            "region": "경기", "budget": "총 30만원", "deadline": str(today + timedelta(days=5)), "headcount": 1, "desc": "설명"}
    # 마감이 강의일보다 늦으면 거부
    bad = dict(body, deadline=str(today + timedelta(days=11)))
    assert t.post("/api/teacher/postings", json=bad).status_code == 400
    pid1 = t.post("/api/teacher/postings", json=body).json()["id"]
    pid2 = t.post("/api/teacher/postings", json=dict(body, title="시험 공고 2")).json()["id"]
    # 인증 대기 선생님은 공고 못 올림
    assert client(*T3).post("/api/teacher/postings", json=body).status_code == 403

    assert client(*I3).post("/api/instructor/apply", data={"postingId": pid1, "title": "계획", "plan": "1교시"}).status_code == 402
    free = client(*I5)
    ok = free.post("/api/instructor/apply", data={"postingId": pid1, "title": "계획", "plan": "1교시"})
    assert ok.status_code == 200, ok.text
    # 같은 달 두 번째 지원은 막힘
    second = free.post("/api/instructor/apply", data={"postingId": pid2, "title": "계획", "plan": "1교시"})
    assert second.status_code == 402
    # 무료는 파일 첨부 불가(한도 전이라도) — 새 무료 강사로 확인
    pro = client(*I1)
    r = pro.post("/api/instructor/apply", data={"postingId": pid1, "title": "계획", "plan": "1교시"},
                 files={"file": ("plan.pdf", b"%PDF-1.4 test", "application/pdf")})
    assert r.status_code == 200, r.text
    r = pro.post("/api/instructor/apply", data={"postingId": pid2, "title": "계획", "plan": "1교시"})
    assert r.status_code == 200
    # 중복 지원 차단
    assert pro.post("/api/instructor/apply", data={"postingId": pid1, "title": "x", "plan": "y"}).status_code == 400


# 3) 선정 → 연락처 공개 · 정산 · 강의 다음 날 후기 요청 메일
def test_select_contacts_settle_review_mail():
    t = client(*T1)
    posts = t.get("/api/teacher/postings").json()["items"]
    p = next(x for x in posts if x["title"] == "시험 공고")
    d = t.get(f"/api/teacher/postings/{p['id']}").json()
    app_pro = next(a for a in d["apps"] if a["instructor"]["name"] == "김도윤")
    assert "contact" not in app_pro
    # 동의 없이 선정 불가
    assert t.post(f"/api/teacher/applications/{app_pro['id']}/decide", json={"status": "selected"}).status_code == 400
    assert t.post(f"/api/teacher/applications/{app_pro['id']}/decide", json={"status": "selected", "consent": True}).status_code == 200
    d = t.get(f"/api/teacher/postings/{p['id']}").json()
    sel = next(a for a in d["apps"] if a["id"] == app_pro["id"])
    assert sel["contact"]["email"]
    # 강사 쪽에도 선생님 연락처
    apps = client(*I1).get("/api/instructor/apps").json()["items"]
    mine = next(a for a in apps if a["id"] == app_pro["id"])
    assert mine["contact"]["phone"] and mine["contact"]["email"] == "jh.park@goe.go.kr"
    db = SessionLocal()
    assert db.query(Settlement).filter_by(kind="posting", ref_id=app_pro["id"]).count() == 1
    # 강의일을 어제로 당기고 매일 작업 → 후기 요청 메일
    x = db.get(Posting, p["id"])
    x.date = date.today() - timedelta(days=1)
    x.deadline = date.today() - timedelta(days=3)
    db.commit()
    from app.jobs import run_daily
    run_daily(db)
    assert db.query(MailLog).filter(MailLog.kind == "review_request", MailLog.to == "jh.park@goe.go.kr").count() >= 1
    assert db.get(Posting, p["id"]).status == "closed"  # 마감일 지난 공고 자동 마감
    db.close()
    assert any(a["appId"] == app_pro["id"] for a in t.get("/api/teacher/reviews").json()["pending"])


# 4) 시강 20명 추천 → 후보 · 대표만 승인 · 강사는 점수 못 봄
def _new_cert(fname="커뮤니케이션·팀빌딩"):
    pro = client(*I1)
    prof = pro.get("/api/instructor/profile").json()
    fm = fields(pro)
    fid = next(i for i, f in fm.items() if f["name"] == fname)
    body = {**prof, "fields": prof["fields"] + [fid]}
    assert pro.put("/api/instructor/profile", json=body).status_code == 200
    r = pro.post("/api/instructor/certs", json={"fieldId": fid, "title": "시험 시강", "url": "https://youtu.be/abc", "checked": True})
    assert r.status_code == 200, r.text
    cid = max(c["id"] for c in pro.get("/api/instructor/certs").json()["items"])
    return pro, cid


def test_cert_flow():
    pro, cid = _new_cert()
    a = client("admin")
    assert a.post(f"/api/admin/certs/{cid}/screen", json={"action": "pass"}).status_code == 200
    # 중학교 선생님은 직업계고 시강 추천 불가
    mid = client(*T2)
    r = mid.post(f"/api/teacher/certs/{cid}/recommend", json={"score": 10, "opinion": "가" * 30, "watched": True, "conflict": "none"})
    assert r.status_code == 403
    # 직업계고 추천 선생님 20명(학교당 3명 제한 때문에 22명 중 반영되는 만큼)
    n_ok = 0
    db = SessionLocal()
    from app.models import User
    users = [u.email for u in db.query(User).filter(User.email.like("evvoc%")).all()]
    db.close()
    full = False
    for em in users:
        c = client("teacher", em)
        r = c.post(f"/api/teacher/certs/{cid}/recommend", json={"score": 10, "opinion": "도입부터 학생 시선을 잡아요. 꼭 모시고 싶어요.", "watched": True, "conflict": "none"})
        if r.status_code == 200:
            n_ok += 1
            full = r.json()["full"]
            if full:
                break
        else:
            assert "마감" in r.text or "추천" in r.text, r.text
    assert full, n_ok
    # 강사 응답에는 점수·의견 없음
    mine = pro.get("/api/instructor/certs").json()
    txt = str(mine)
    assert "opinion" not in txt and "score" not in txt
    item = next(c for c in mine["items"] if c["id"] == cid)
    assert item["status"] == "ready"
    # 대표가 아닌 관리자는 승인 불가
    from app.models import User
    db = SessionLocal()
    sub = User(role="admin", email="sub@example.com", pw_hash=__import__("app.security", fromlist=["hash_pw"]).hash_pw(PW),
               email_verified=True, admin_name="부관리자", is_ceo=False, otp_secret=pyotp.random_base32())
    db.add(sub)
    db.commit()
    sec = sub.otp_secret
    db.close()
    c2 = TestClient(app)
    assert c2.post("/api/auth/admin-login", json={"email": "sub@example.com", "password": PW, "otp": pyotp.TOTP(sec).now()}).status_code == 200
    assert c2.post(f"/api/admin/certs/{cid}/decide", json={"status": "certified"}).status_code == 403
    certs = c2.get("/api/admin/certs?tab=ready").json()
    assert certs["isCeo"] is False
    assert a.post(f"/api/admin/certs/{cid}/decide", json={"status": "certified"}).status_code == 200


# 5) 같은 학교 4번째 추천은 점수에 반영되지 않는다
def test_school_cap():
    from app.models import Cert, CertRecommendation
    from app.services import cert_calc
    db = SessionLocal()
    c = db.query(Cert).filter(Cert.status == "certified").first()
    recs = db.query(CertRecommendation).filter_by(cert_id=c.id).all()
    k = cert_calc(db, c)
    by_school = {}
    for e in k["counted"]:
        by_school[e.school] = by_school.get(e.school, 0) + 1
    assert max(by_school.values()) <= 3
    # 같은 학교 4명을 만들어 계산해 보기
    from app.models import CertRecommendation as CR
    fake = [CR(id=10000 + i, cert_id=c.id, teacher_id=1, school="같은학교", score=1, opinion="x") for i in range(4)]
    k2 = cert_calc(db, c, recs=fake)
    assert len(k2["counted"]) == 3 and len(k2["capped"]) == 1
    db.close()


# 6) 프로가 끝나면 인증 표시·전화·영상·계획서 숨김, 다시 프로면 복구
def test_pro_expiry_hides_and_restores():
    a = client("admin")
    t = client(*T1)
    i4 = next(p for p in t.get("/api/teacher/instructors").json()["items"] if p["name"] == "최하은")
    before = t.get(f"/api/teacher/instructors/{i4['id']}").json()
    assert before["pro"] and before["phone"]
    assert a.post(f"/api/admin/instructors/{i4['id']}/pro", json={"off": True}).status_code == 200
    off = t.get(f"/api/teacher/instructors/{i4['id']}").json()
    assert not off["pro"] and off["phone"] is None and off["videos"] == [] and off["plans"] == [] and off["certFields"] == []
    assert a.post(f"/api/admin/instructors/{i4['id']}/pro", json={"months": 3}).status_code == 200
    on = t.get(f"/api/teacher/instructors/{i4['id']}").json()
    assert on["pro"] and on["phone"]


# 7) 중학교 강의는 기사 신청 불가, 직업계고 강의는 보도자료와 함께 도착
def test_article_rules():
    pro = client(*I1)
    d = pro.get("/api/instructor/articles").json()
    base = {"school": "서울○○중학교", "instName": "김도윤", "date": str(date.today() - timedelta(days=1)), "topic": "진로",
            "target": "중학교 2학년 30명", "hours": 2, "acts": ["강의"], "captions": ["학생들이 발표하는 모습"]}
    import json as _j
    img = _png()
    r = pro.post("/api/instructor/articles", data={"data": _j.dumps(base)}, files=[("photos", ("a.png", img, "image/png"))])
    assert r.status_code == 400 and "직업계고" in r.text
    pick = next(x for x in d["picks"] if x["done"])
    ok = dict(base, appId=pick["appId"], school=pick["school"], target="고등학교 1학년 80명", topic=pick["topic"])
    r = pro.post("/api/instructor/articles", data={"data": _j.dumps(ok)}, files=[("photos", ("a.png", img, "image/png"))])
    assert r.status_code == 200, r.text
    arts = client("admin").get("/api/admin/articles").json()["items"]
    new = next(x for x in arts if x["status"] == "요청")
    assert "[보도자료]" in new["press"]
    # 섭외한 선생님께도 도착
    assert client(*T1).get("/api/teacher/postings").json()["press"]


def _png():
    import io
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (40, 30), (20, 107, 84)).save(b, "PNG")
    return b.getvalue()


# 8) 다른 사람 계정으로 API 를 불러도 연락처·추천 점수·서류를 받을 수 없다
def test_no_leaks():
    anon = TestClient(app)
    assert anon.get("/api/teacher/instructors/2").status_code == 401
    assert anon.get("/api/admin/certs").status_code == 401
    # 미인증 선생님: 이메일·전화·평점 없음
    t3 = client(*T3)
    p = t3.get("/api/teacher/instructors").json()["items"][0]
    assert p["score"] is None
    prof = t3.get(f"/api/teacher/instructors/{p['id']}").json()
    assert prof["email"] is None and prof["phone"] is None and prof["reviews"] is None
    # 강사는 다른 강사 프로필·관리자 API·서류를 못 본다
    i3 = client(*I3)
    assert i3.get("/api/admin/certs").status_code == 403
    assert i3.get("/api/teacher/instructors/2").status_code == 403
    db = SessionLocal()
    t = db.query(Teacher).filter(Teacher.verify == "pending").first()
    tid = t.user_id
    db.close()
    assert i3.get(f"/api/files/link/doc/{tid}").status_code == 403
    assert client(*T1).get(f"/api/files/link/doc/{tid}").status_code == 403
    # 강사 본인 프로필 미리보기에도 평점·후기 없음
    me = client(*I1).get("/api/instructor/preview").json()
    assert me["reviews"] is None and me["canScore"] is False
    # 다른 선생님 공고·지원서는 못 본다
    t2 = client(*T2)
    pid = client(*T1).get("/api/teacher/postings").json()["items"][0]["id"]
    assert t2.get(f"/api/teacher/postings/{pid}").status_code == 404


def test_rate_limit_and_lock():
    db = SessionLocal()
    db.query(RateEvent).delete()
    db.commit()
    db.close()
    c = TestClient(app)
    for i in range(5):
        r = c.post("/api/auth/login", json={"role": "teacher", "email": "sm.lee@sen.go.kr", "password": "wrong-pw1"})
    assert r.status_code == 401
    r = c.post("/api/auth/login", json={"role": "teacher", "email": "sm.lee@sen.go.kr", "password": PW})
    assert r.status_code == 423  # 5번 틀리면 잠깐 잠김
    codes = [c.post("/api/auth/login", json={"role": "teacher", "email": "x@x.kr", "password": "a"}).status_code for _ in range(30)]
    assert 429 in codes


def test_signup_flows():
    import re
    from app.models import User
    db = SessionLocal()
    db.query(RateEvent).delete()
    db.commit()
    db.close()
    c = TestClient(app)
    # 교육청 메일 코드·서류 첨부 가입은 없어졌다(교사인증코드 흐름은 test_teacher_code_flow)
    assert c.post("/api/auth/teacher/send-code", json={"email": "new.t@cne.go.kr"}).status_code == 404
    # 강사 가입 → 메일 확인 전에는 로그인 불가 → 링크 누르면 로그인
    c2 = TestClient(app)
    assert c2.post("/api/auth/signup/instructor", json={"name": "새강사", "email": "new.i@example.com", "password": "abcd1234",
                                                         "agreeTerms": True, "agreePrivacy": True}).status_code == 200
    r = c2.post("/api/auth/login", json={"role": "instructor", "email": "new.i@example.com", "password": "abcd1234"})
    assert r.status_code == 403 and "need_email" in r.text
    db = SessionLocal()
    body = db.query(MailLog).filter(MailLog.to == "new.i@example.com").order_by(MailLog.id.desc()).first().body
    db.close()
    tok = re.search(r"token=([\w\.\-]+)", body).group(1)
    assert c2.post("/api/auth/verify-email", json={"token": tok}).json()["role"] == "instructor"
    assert c2.get("/api/instructor/profile").status_code == 200
    # 같은 이메일로 두 번 가입 불가
    assert TestClient(app).post("/api/auth/signup/instructor", json={"name": "x", "email": "new.i@example.com", "password": "abcd1234",
                                                                     "agreeTerms": True, "agreePrivacy": True}).status_code == 409


def test_ops_pageview_errors_mail():
    from app.models import ErrorLog
    from app.ops import record_error
    c = TestClient(app)
    for p in ("/", "/t/post/12", "/t/post/13"):
        assert c.post("/api/pv", json={"path": p, "vid": "abc"}).status_code == 200
    assert c.post("/api/client-error", json={"message": "TypeError: x is undefined", "path": "/t/home"}).status_code == 200
    try:
        raise ValueError("시험 오류")
    except ValueError as e:
        import traceback
        record_error("server", f"ValueError: {e}", "".join(traceback.format_exception(e)), "GET", "/api/x")
        record_error("server", f"ValueError: {e}", "".join(traceback.format_exception(e)), "GET", "/api/x")
    db = SessionLocal()
    row = db.query(ErrorLog).filter(ErrorLog.kind == "server").first()
    assert row.count == 2  # 같은 오류는 한 줄로 묶임
    from app.models import User
    admins = db.query(User).filter(User.role == "admin", User.pw_hash != "").count()
    # 같은 오류를 두 번 기록해도 관리자마다 메일은 한 번만
    assert db.query(MailLog).filter(MailLog.kind == "error_alert", MailLog.subject.like("%시험 오류%")).count() == admins
    db.close()
    a = client("admin")
    d = a.get("/api/admin/ops").json()
    paths = [x["path"] for x in d["traffic"]["top"]]
    assert "/t/post/:id" in paths and d["traffic"]["days"][-1]["visitors"] >= 1
    assert any(e["kind"] == "client" for e in d["errors"])
    assert client(*T1).get("/api/admin/ops").status_code == 403
    # 메일 서버 없는 시험 환경에서는 시험 발송이 막힌다
    assert a.post("/api/admin/mail-test", json={"to": "x@goe.go.kr"}).status_code == 400


def test_chulgeun_bridge():
    """출근해 강사 로그인 확인 창구(2026-12-03): 비밀값 없으면 닫힘, 강사만, 틀린 비밀번호 거절, 이름·인증 여부만."""
    import app.config as cfg
    c = TestClient(app)
    body = {"email": "i1@example.com", "password": PW}
    os.environ.pop("CHULGEUN_BRIDGE_SECRET", None)
    assert c.post("/api/bridge/chulgeun/login", json=body, headers={"X-Bridge-Secret": "x"}).status_code == 403
    os.environ["CHULGEUN_BRIDGE_SECRET"] = "bridge-secret"
    assert cfg.env("CHULGEUN_BRIDGE_SECRET") == "bridge-secret"
    h = {"X-Bridge-Secret": "bridge-secret"}
    assert c.post("/api/bridge/chulgeun/login", json=body, headers={"X-Bridge-Secret": "nope"}).status_code == 403
    r = c.post("/api/bridge/chulgeun/login", json=body, headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert set(d) == {"gangsa_user_id", "name", "email", "certified", "active"} and d["name"] and d["active"]
    assert c.post("/api/bridge/chulgeun/login", json={**body, "password": "wrong"}, headers=h).status_code == 401
    assert c.post("/api/bridge/chulgeun/login", json={"email": "t1@example.com", "password": PW}, headers=h).status_code == 401
    assert c.get(f"/api/bridge/chulgeun/instructors/{d['gangsa_user_id']}", headers=h).json()["email"] == "i1@example.com"
    os.environ.pop("CHULGEUN_BRIDGE_SECRET", None)


# ---------------- 교사인증코드 발급 신청 → 관리자 확인 → 코드 메일 → 코드로 가입(2026-12-06) ----------------
def _clear_rate():
    db = SessionLocal()
    db.query(RateEvent).delete()
    db.commit()
    db.close()


def _req_body(email, **kw):
    return {"name": "새선생", "school": "충남○○공업고등학교", "track": "voc", "level": "특성화고", "region": "충남",
            "email": email, "phone": "010-0000-1111", "memo": "취업부", "agreePrivacy": True, **kw}


def _last_mail(to, kind):
    db = SessionLocal()
    m = db.query(MailLog).filter(MailLog.to == to, MailLog.kind == kind).order_by(MailLog.id.desc()).first()
    db.close()
    return m


def _req_id(a, email, status="pending"):
    return next(x["id"] for x in a.get(f"/api/admin/teacher-code-requests?status={status}").json()["items"] if x["email"] == email)


def _approve(a, email):
    import re
    rid = _req_id(a, email)
    r = a.post(f"/api/admin/teacher-code-requests/{rid}/approve", json={})
    assert r.status_code == 200, r.text
    body = _last_mail(email, "teacher_code_issued").body
    code = re.search(r"교사인증코드: ([A-Z0-9]{8})", body).group(1)
    assert r.json()["devCode"] == code
    return rid, code


def _signup(c, email, code, **kw):
    return c.post("/api/auth/signup/teacher", json={"email": email, "code": code, "password": "abcd1234", "jobYears": 5,
                                                     "agreeTerms": True, "agreePrivacy": True, **kw})


def test_teacher_code_flow():
    from app.models import TeacherCodeRequest, User
    _clear_rate()
    pub = TestClient(app)
    a = client("admin")
    em = "new.code@gmail.com"
    # 신청: 동의 없음·학교급·지역 틀림은 400, 이미 가입한 이메일은 409 registered
    assert pub.post("/api/auth/teacher/code-request", json=_req_body(em, agreePrivacy=False)).status_code == 400
    assert pub.post("/api/auth/teacher/code-request", json=_req_body(em, level="중학교")).status_code == 400
    assert pub.post("/api/auth/teacher/code-request", json=_req_body(em, region="화성")).status_code == 400
    assert pub.post("/api/auth/teacher/code-request", json=_req_body(em, school="○○중학교")).status_code == 400
    r = pub.post("/api/auth/teacher/code-request", json=_req_body("jh.park@goe.go.kr"))
    assert r.status_code == 409 and r.json()["detail"].endswith("|registered")
    assert pub.post("/api/auth/teacher/code-request", json=_req_body(em)).status_code == 200
    r = pub.post("/api/auth/teacher/code-request", json=_req_body(em))
    assert r.status_code == 409 and r.json()["detail"].endswith("|pending")
    # 관리자 목록에 보이고, 활성 관리자에게 알림 메일
    assert _last_mail("admin@example.com", "teacher_code_request") is not None
    item = next(x for x in a.get("/api/admin/teacher-code-requests").json()["items"] if x["email"] == em)
    assert item["status"] == "pending" and item["level"] == "특성화고" and item["memo"] == "취업부"
    assert client(*T1).get("/api/admin/teacher-code-requests").status_code == 403
    assert TestClient(app).get("/api/admin/teacher-code-requests").status_code == 401
    # 대시보드 할 일·배지에 신청 대기 건수
    home = a.get("/api/admin/home").json()
    todo = next(x for x in home["todo"] if x["t"] == "교사 인증 심사")
    assert todo["n"] >= home["codeRequests"] >= 1 and "교사인증코드 발급 신청" in todo["d"]
    assert a.get("/api/boot").json()["me"]["badges"]["a-teachers"] == todo["n"]

    # 승인 → 8자리 코드 메일, 표에는 해시만
    rid, code = _approve(a, em)
    assert len(code) == 8 and not set(code) & set("0O1I")
    db = SessionLocal()
    row = db.get(TeacherCodeRequest, rid)
    assert row.status == "approved" and len(row.code_hash) == 64 and row.attempts == 0
    assert code not in " ".join(str(getattr(row, k.name)) for k in TeacherCodeRequest.__table__.columns)
    assert (row.code_expires_at - row.decided_at).days == 7
    db.close()
    assert a.post(f"/api/admin/teacher-code-requests/{rid}/approve", json={}).status_code == 400  # 이미 처리함
    r = pub.post("/api/auth/teacher/code-request", json=_req_body(em))
    assert r.status_code == 409 and r.json()["detail"].endswith("|approved")

    # 코드 확인: 다른 이메일·틀린 코드는 invalid, 소문자·공백은 맞게 처리
    _clear_rate()
    r = pub.post("/api/auth/teacher/code-check", json={"email": "other@gmail.com", "code": code})
    assert r.status_code == 400 and r.json()["detail"].endswith("|invalid")
    ok = pub.post("/api/auth/teacher/code-check", json={"email": em.upper(), "code": " " + code.lower()[:4] + " " + code.lower()[4:]})
    assert ok.status_code == 200 and ok.json()["school"] == "충남○○공업고등학교" and ok.json()["expiresAt"]
    assert _signup(TestClient(app), "other@gmail.com", code).status_code == 400  # 다른 이메일로는 가입 불가

    # 예전 방식(교육청 메일·서류 첨부) 가입은 거부
    form = {"name": "x", "school": "y", "track": "voc", "level": "특성화고", "region": "충남", "email": em,
            "password": "abcd1234", "method": "doc", "agree_terms": "1", "agree_privacy": "1"}
    assert pub.post("/api/auth/signup/teacher", data=form,
                    files={"doc": ("d.pdf", b"%PDF-1.4", "application/pdf")}).status_code == 400
    assert pub.post("/api/auth/signup/teacher", data={**form, "method": "email", "code": "123456"}).status_code == 400
    assert _signup(TestClient(app), em, code, method="email").status_code == 400
    assert _signup(TestClient(app), em, code, agreeTerms=False).status_code == 400
    assert _signup(TestClient(app), em, code, password="abcdefgh").status_code == 400

    # 코드로 가입 → 바로 인증 교사 + 로그인
    c = TestClient(app)
    r = _signup(c, em, code)
    assert r.status_code == 200, r.text
    me = r.json()["me"]
    assert r.json()["verified"] is True and me["teacher"]["verify"] == "approved" and me["teacher"]["method"] == "code"
    assert me["teacher"]["name"] == "새선생" and me["teacher"]["phone"] == "010-0000-1111" and me["teacher"]["jobYears"] == 5
    assert c.get("/api/boot").json()["me"]["emailVerified"] is True
    db = SessionLocal()
    u = db.query(User).filter(User.email == em).one()
    row = db.get(TeacherCodeRequest, rid)
    assert u.email_verified and u.teacher.verify_method == "code" and u.teacher.verified_at
    assert row.status == "used" and row.user_id == u.id and row.used_at
    db.close()
    # 이미 쓴 코드
    r = _signup(TestClient(app), em, code)
    assert r.status_code == 400 and r.json()["detail"].endswith("|used")

    # 7일 지난 코드
    em2 = "old.code@gmail.com"
    assert pub.post("/api/auth/teacher/code-request", json=_req_body(em2)).status_code == 200
    rid2, code2 = _approve(a, em2)
    db = SessionLocal()
    from datetime import datetime
    db.get(TeacherCodeRequest, rid2).code_expires_at = datetime.now() - timedelta(days=8)
    db.commit()
    db.close()
    r = _signup(TestClient(app), em2, code2)
    assert r.status_code == 400 and r.json()["detail"].endswith("|expired")
    # 기간이 지나면 다시 신청할 수 있다
    _clear_rate()
    assert pub.post("/api/auth/teacher/code-request", json=_req_body(em2)).status_code == 200

    # 5번 틀린 뒤에는 맞는 코드도 거부 → 관리자 재발급하면 옛 코드는 못 쓰고 새 코드로 가입
    em3 = "lock.code@gmail.com"
    assert pub.post("/api/auth/teacher/code-request", json=_req_body(em3)).status_code == 200
    rid3, code3 = _approve(a, em3)
    for i in range(5):
        r = _signup(TestClient(app), em3, "WRONGXXX")
        assert r.status_code == 400 and f"({i + 1}/5)" in r.json()["detail"]
    _clear_rate()
    r = _signup(TestClient(app), em3, code3)
    assert r.status_code == 400 and r.json()["detail"].endswith("|locked")
    import re
    rr = a.post(f"/api/admin/teacher-code-requests/{rid3}/reissue", json={})
    assert rr.status_code == 200
    new3 = re.search(r"교사인증코드: ([A-Z0-9]{8})", _last_mail(em3, "teacher_code_issued").body).group(1)
    assert new3 == rr.json()["devCode"]
    if new3 != code3:
        assert _signup(TestClient(app), em3, code3).json()["detail"].endswith("|invalid")
    assert _signup(TestClient(app), em3, new3).status_code == 200
    assert a.post(f"/api/admin/teacher-code-requests/{rid3}/reissue", json={}).status_code == 400  # used 는 불가

    # 거절: 사유 없으면 400, 있으면 사유 메일 · 같은 이메일로 다시 신청 가능
    _clear_rate()
    em4 = "rej.code@gmail.com"
    assert pub.post("/api/auth/teacher/code-request", json=_req_body(em4)).status_code == 200
    rid4 = _req_id(a, em4)
    assert a.post(f"/api/admin/teacher-code-requests/{rid4}/reject", json={}).status_code == 400
    assert a.post(f"/api/admin/teacher-code-requests/{rid4}/reject", json={"reason": "학교에 재직 확인이 안 돼요"}).status_code == 200
    m = _last_mail(em4, "teacher_code_rejected")
    assert m and "학교에 재직 확인이 안 돼요" in m.body
    assert a.post(f"/api/admin/teacher-code-requests/{rid4}/approve", json={}).status_code == 400
    assert a.post("/api/admin/teacher-code-requests/999999/approve", json={}).status_code == 404
    r = _signup(TestClient(app), em4, "ABCDEFGH")
    assert r.status_code == 400 and r.json()["detail"].endswith("|invalid")
    assert pub.post("/api/auth/teacher/code-request", json=_req_body(em4)).status_code == 200
    assert len(a.get("/api/admin/teacher-code-requests?status=all").json()["items"]) >= 5


def test_legacy_pending_teacher_and_doc_cleanup():
    """기존 서류 대기 선생님 승인·반려는 그대로, 반려 메일은 새 신청 안내. 재직증명서 다시 올리기는 없음."""
    from app.models import StoredFile, User
    from app.security import hash_pw
    from app.util import now
    _clear_rate()
    db = SessionLocal()
    made = []
    for em in ("legacy.a@gmail.com", "legacy.b@gmail.com"):
        u = User(role="teacher", email=em, pw_hash=hash_pw(PW), email_verified=True)
        db.add(u)
        db.flush()
        db.add(Teacher(user_id=u.id, name="예전선생", school="경북○○공업고등학교", school_type="특성화고", track="voc",
                       region="경북", verify="pending", verify_method="doc", doc_name="재직증명서.pdf"))
        made.append(u.id)
    db.commit()
    db.close()
    a = client("admin")
    t = client("teacher", "legacy.a@gmail.com")
    assert t.post("/api/teacher/me/doc", files={"doc": ("d.pdf", b"%PDF-1.4", "application/pdf")}).status_code == 404
    assert a.post("/api/admin/teachers/verify", json={"ids": [made[0]], "verify": "rejected"}).status_code == 400
    assert a.post("/api/admin/teachers/verify", json={"ids": [made[0]], "verify": "rejected", "reason": "서류가 흐려요"}).json()["n"] == 1
    m = _last_mail("legacy.a@gmail.com", "teacher_rejected")
    assert "/teacher-code" in m.body and "교사인증코드 발급을 신청" in m.body and "서류를 다시 올려" not in m.body
    assert a.post("/api/admin/teachers/verify", json={"ids": [made[1]], "verify": "approved"}).json()["n"] == 1
    assert client("teacher", "legacy.b@gmail.com").get("/api/boot").json()["me"]["teacher"]["verify"] == "approved"
    # 반려된 계정은 같은 이메일로 코드를 신청해 같은 계정을 이어 쓴다
    pub = TestClient(app)
    assert pub.post("/api/auth/teacher/code-request", json=_req_body("legacy.a@gmail.com")).status_code == 200
    rid, code = _approve(a, "legacy.a@gmail.com")
    r = _signup(TestClient(app), "legacy.a@gmail.com", code)
    assert r.status_code == 200, r.text
    assert r.json()["me"]["id"] == made[0] and r.json()["me"]["teacher"]["method"] == "code"
    # 승인 서류 자동 삭제(매일 작업)는 그대로
    db = SessionLocal()
    f = StoredFile(owner_id=made[1], kind="teacher_doc", orig_name="재직증명서.pdf", path="teacher_doc/x.pdf")
    db.add(f)
    db.flush()
    tb = db.get(Teacher, made[1])
    tb.doc_file_id, tb.verified_at = f.id, now() - timedelta(days=200)
    db.commit()
    fid = f.id
    from app.jobs import run_daily
    out = run_daily(db)
    assert out["docsDeleted"] >= 1 and db.get(Teacher, made[1]).doc_file_id is None and db.get(StoredFile, fid) is None
    db.close()
    # 교육청 도메인 설정은 관리자 설정에서 빠짐
    assert "edu_domains" not in a.get("/api/admin/settings").json()["values"]


# 생년월일 앞 6자리(birth6): 본인 내 프로필에서만 저장·조회, 잘못된 값 거절, 설정값으로 필수 시작
def _profile_body(c):
    d = c.get("/api/instructor/profile").json()
    return {"name": d["name"], "fields": d["fields"], "etc": d["etc"], "startYear": d["startYear"], "regionsAll": d["regionsAll"],
            "regions": d["regions"], "biz": d["biz"], "appeal": d["appeal"], "strengths": d["strengths"],
            "careers": d["careers"], "email": d["email"], "phone": d["phone"], "videos": d["videos"]}


def test_birth6_save_and_validate(monkeypatch):
    from app import config
    monkeypatch.setattr(config, "BIRTH6_REQUIRED_FROM", "")
    c = client(*I5)
    d = c.get("/api/instructor/profile").json()
    assert d["birth6"] is None and "birth6" in d["requiredMissing"]
    assert d["profileSaved"] is True and d["requiredMissing"] == ["birth6"]  # 예시 데이터는 저장된 프로필
    body = _profile_body(c)
    bad_msg = "생년월일 앞 6자리를 확인해주세요 (예: 850314)"
    future = (date.today() + timedelta(days=1)).strftime("%y%m%d")
    for v in ("85031", "85031a", "abcdef", "８５０３１２", "851312", "850332", "850230", "850012", "850300",
              future, "8503121", "85-0312", "850312-1", 850312):
        r = c.put("/api/instructor/profile", json=dict(body, birth6=v))
        assert r.status_code == 400, v
        assert r.json() == {"detail": bad_msg}, v
    # 설정값이 비어 있으면 생년월일 없이도 저장된다(빈 값·null·키 없음)
    for b in (dict(body, birth6=""), dict(body, birth6=None), body):
        assert c.put("/api/instructor/profile", json=b).status_code == 200
    # 맞는 값(앞뒤 공백만 지움, 2000-02-29 윤년, 앞자리 0 유지)은 저장·조회
    for v, want in ((" 850314 ", "850314"), ("000229", "000229")):
        r = c.put("/api/instructor/profile", json=dict(body, birth6=v))
        assert r.status_code == 200 and r.json() == {"ok": True}, r.text
        d = c.get("/api/instructor/profile").json()
        assert d["birth6"] == want and d["requiredMissing"] == []
    # 키를 안 보낸 예전 화면은 저장된 값을 지우지 않는다
    assert c.put("/api/instructor/profile", json=body).status_code == 200
    assert c.get("/api/instructor/profile").json()["birth6"] == "000229"
    # 기존 검사 문구·순서 그대로(시작 연도·이메일이 생년월일보다 먼저)
    r = c.put("/api/instructor/profile", json=dict(body, startYear=None, birth6="x"))
    assert r.json()["detail"] == "강의 시작 연도를 확인해주세요"
    r = c.put("/api/instructor/profile", json=dict(body, email="nope", birth6="x"))
    assert r.json()["detail"] == "이메일을 확인해주세요"
    r = c.put("/api/instructor/profile", json=dict(body, fields=[], etc={"mid": [], "voc": []}, birth6="x"))
    assert r.json()["detail"].startswith("전문분야를 하나 이상")
    # 빈 값으로 보내면 지워진다(NULL)
    assert c.put("/api/instructor/profile", json=dict(body, birth6="")).status_code == 200
    assert c.get("/api/instructor/profile").json()["birth6"] is None
    # 비로그인·선생님은 못 씀
    assert TestClient(app).get("/api/instructor/profile").status_code == 401
    assert client(*T1).put("/api/instructor/profile", json=dict(body, birth6="850314")).status_code == 403


def test_birth6_required_from(monkeypatch):
    from app import config
    c = client(*I5)
    body = _profile_body(c)
    # 정한 날이 아직 안 왔으면 필수 아님
    monkeypatch.setattr(config, "BIRTH6_REQUIRED_FROM", str(date.today() + timedelta(days=1)))
    assert c.put("/api/instructor/profile", json=dict(body, birth6="")).status_code == 200
    assert c.get("/api/instructor/profile").json()["birth6Open"] is False   # 방침 시행 전: 화면에 칸 없음
    # 그날부터는 칸이 보이고 빈 값·키 없음 모두 거절
    monkeypatch.setattr(config, "BIRTH6_REQUIRED_FROM", str(date.today()))
    assert c.get("/api/instructor/profile").json()["birth6Open"] is True
    for b in (dict(body, birth6=""), body):
        r = c.put("/api/instructor/profile", json=b)
        assert r.status_code == 400 and r.json()["detail"] == "생년월일 앞 6자리를 입력해주세요"
    assert c.put("/api/instructor/profile", json=dict(body, birth6="900101")).status_code == 200
    assert c.put("/api/instructor/profile", json=body).status_code == 200  # 저장된 값이 있으면 키 없어도 됨
    assert c.put("/api/instructor/profile", json=dict(body, birth6="")).status_code == 400
    # 형식이 틀린 설정값은 필수 아님으로 본다
    monkeypatch.setattr(config, "BIRTH6_REQUIRED_FROM", "언젠가")
    assert c.put("/api/instructor/profile", json=dict(body, birth6="")).status_code == 200


def test_birth6_required_from_trimmed(monkeypatch):
    """설정값 앞뒤 공백은 지우고 판정한다(/api/boot 에는 계약에 없으므로 내보내지 않는다)."""
    from app import config
    c = client(*I5)
    body = _profile_body(c)
    monkeypatch.setattr(config, "BIRTH6_REQUIRED_FROM", f" {date.today()} ")
    assert c.put("/api/instructor/profile", json=dict(body, birth6="")).status_code == 400
    monkeypatch.setattr(config, "BIRTH6_REQUIRED_FROM", "2027-13-01")
    assert c.put("/api/instructor/profile", json=dict(body, birth6="")).status_code == 200
    for cl in (TestClient(app), c, client(*T1)):
        assert "birth6" not in cl.get("/api/boot").text


def test_birth6_no_leaks(monkeypatch):
    from app import config
    monkeypatch.setattr(config, "BIRTH6_REQUIRED_FROM", "")
    secret = "771113"
    for who in (I1, I5):  # 프로(직업계고)·무료 강사 모두 넣는다
        c = client(*who)
        assert c.put("/api/instructor/profile", json=dict(_profile_body(c), birth6=secret)).status_code == 200
    mine = [client(*w).get("/api/instructor/profile").json() for w in (I1, I5)]
    assert all(d["birth6"] == secret for d in mine)  # 본인 응답에는 실제로 들어 있다(아래 '없음' 확인이 헛돌지 않게)
    ids = [d["id"] for d in mine]

    def clean_of(resp):
        assert resp.status_code == 200, (resp.request.url, resp.text)
        assert "birth6" not in resp.text and secret not in resp.text, resp.request.url

    from app.models import User
    db = SessionLocal()  # T2 는 test_rate_limit_and_lock 에서 잠겼으므로 풀고 쓴다
    db.query(User).filter(User.email == T2[1]).update({"locked_until": None, "failed_logins": 0})
    db.commit()
    db.close()
    seen_detail = set()  # 선생님 상세가 실제로 열린(200) 강사 — 404 만 받고 넘어가지 않게 확인
    for who in (T1, T2, T3):
        t = client(*who)
        lst = t.get("/api/teacher/instructors")
        clean_of(lst)
        clean_of(t.get("/api/teacher/best"))
        clean_of(t.get("/api/teacher/home"))
        clean_of(t.get("/api/teacher/certs"))
        for k in ("t-inst", "t-apps"):
            clean_of(t.get(f"/api/teacher/statlist/{k}"))
        posts = t.get("/api/teacher/postings")
        clean_of(posts)
        for x in posts.json()["items"]:  # 공고 상세의 지원 강사 정보
            clean_of(t.get(f"/api/teacher/postings/{x['id']}"))
        for iid in ids + [c["id"] for c in lst.json()["items"]]:
            r = t.get(f"/api/teacher/instructors/{iid}")
            if r.status_code == 404:  # 다른 학교급 강사는 404
                continue
            clean_of(r)
            seen_detail.add(iid)
    assert set(ids) <= seen_detail, seen_detail  # 생년월일을 넣은 두 강사 상세를 선생님이 실제로 열어 봄
    clean_of(client(*I1).get("/api/instructor/preview"))
    a = client("admin")
    clean_of(a.get("/api/admin/instructors"))
    clean_of(a.get("/api/admin/instructors.csv"))
    clean_of(a.get("/api/admin/search?q=i1"))
    clean_of(a.get("/api/admin/best"))
    clean_of(a.get("/api/admin/top9"))
    clean_of(a.get("/api/admin/statlist/a-inst"))
    clean_of(a.get("/api/admin/statlist/a-pro"))
    for iid in ids:
        clean_of(a.get(f"/api/admin/instructors/{iid}"))
    # 출근해 연결 창구
    os.environ["CHULGEUN_BRIDGE_SECRET"] = "bridge-secret"
    try:
        for iid in ids:
            clean_of(TestClient(app).get(f"/api/bridge/chulgeun/instructors/{iid}", headers={"X-Bridge-Secret": "bridge-secret"}))
    finally:
        os.environ.pop("CHULGEUN_BRIDGE_SECRET", None)
    clean_of(client(*I1).get("/api/boot"))
    # 강사에타(글·댓글·배지)와 1:1 대화(정보 공개 포함), 관리자 에타 신고함
    _clear_rate()
    i1, i5 = client(*I1), client(*I5)
    clean_of(i1.get("/api/eta/me"))
    r = i1.post("/api/eta/posts", json={"scope": "nat", "cat": "qna", "title": "생년월일 노출 시험 글",
                                         "body": "강사 질문 본문", "showBadge": True})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    assert i5.post(f"/api/eta/posts/{pid}/comments", json={"body": "댓글 남겨요", "showBadge": True}).status_code == 200
    for x in (i1, i5):
        clean_of(x.get("/api/eta/posts"))
        clean_of(x.get("/api/eta/posts?tab=mine"))
        clean_of(x.get(f"/api/eta/posts/{pid}"))
    r = i5.post("/api/eta/dm", json={"postId": pid, "body": "글 보고 연락드려요"})
    clean_of(r)
    tid = r.json()["threadId"]
    clean_of(i1.post(f"/api/eta/dm/{tid}/messages", json={"body": "네 반가워요"}))
    for x in (i1, i5):  # 이름·이메일을 공개해도 생년월일은 나가지 않는다
        clean_of(x.post(f"/api/eta/dm/{tid}/reveal", json={"email": True}))
    for x in (i1, i5):
        clean_of(x.get("/api/eta/dm"))
        clean_of(x.get(f"/api/eta/dm/{tid}"))
    clean_of(i5.post(f"/api/eta/dm/{tid}/report", json={"why": "광고·영업"}))
    assert i5.post("/api/eta/reports", json={"kind": "post", "id": pid, "why": "기타"}).status_code == 200
    for st in ("open", "all"):
        rep = a.get(f"/api/admin/eta/reports?status={st}")
        clean_of(rep)
    dms = [x for x in a.get("/api/admin/eta/reports").json()["dms"] if x["why"] == "광고·영업"]
    assert dms
    for x in dms:
        clean_of(a.get(f"/api/admin/eta/dm-reports/{x['id']}"))
    # 교사인증코드 신청 → 관리자 목록·승인 → 코드 확인 → 가입 → 새 선생님이 보는 강사 목록
    _clear_rate()
    email = "leakcheck.code@example.com"
    clean_of(TestClient(app).post("/api/auth/teacher/code-request", json=_req_body(email)))
    clean_of(a.get("/api/admin/teacher-code-requests?status=all"))
    rid, code = _approve(a, email)
    assert _last_mail(email, "teacher_code_issued").body.find(secret) == -1
    pub = TestClient(app)
    clean_of(pub.post("/api/auth/teacher/code-check", json={"email": email, "code": code}))
    clean_of(_signup(pub, email, code))
    clean_of(pub.get("/api/teacher/instructors"))
    clean_of(a.get("/api/admin/teacher-code-requests?status=used"))
    # 비우기
    for who in (I1, I5):
        c = client(*who)
        assert c.put("/api/instructor/profile", json=dict(_profile_body(c), birth6="")).status_code == 200
