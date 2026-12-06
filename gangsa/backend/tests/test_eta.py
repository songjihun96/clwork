"""교사에타·강사에타·1:1 대화·관리자 에타 신고함 시험.

실행: cd backend && .venv/Scripts/python -m pytest -q tests/test_eta.py
"""
import json
import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_tmp}/t.db")
os.environ.setdefault("STORAGE_DIR", f"{_tmp}/storage")
os.environ["SMTP_HOST"] = ""

from datetime import datetime  # noqa: E402

import pyotp  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, select  # noqa: E402
from sqlalchemy.orm import Mapped, mapped_column  # noqa: E402

from app import models  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.util import now  # noqa: E402

# ---- s1(models.py)의 에타 표가 아직 없으면 DB 협의(db_agreement) 그대로 시험용으로만 만든다 ----
if not hasattr(models, "EtaPost"):
    class EtaPost(Base):
        __tablename__ = "eta_posts"
        id: Mapped[int] = mapped_column(primary_key=True)
        board: Mapped[str] = mapped_column(String(10), index=True)
        user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
        track: Mapped[str] = mapped_column(String(3), default="")
        category: Mapped[str] = mapped_column(String(20), default="free")
        region: Mapped[str] = mapped_column(String(10), default="")
        title: Mapped[str] = mapped_column(String(120))
        body: Mapped[str] = mapped_column(Text)
        nick: Mapped[str] = mapped_column(String(20), default="")  # s1 에 요청한 칸
        badge: Mapped[str] = mapped_column(String(20), default="")
        like_count: Mapped[int] = mapped_column(Integer, default=0)
        comment_count: Mapped[int] = mapped_column(Integer, default=0)
        report_count: Mapped[int] = mapped_column(Integer, default=0)
        blinded: Mapped[bool] = mapped_column(Boolean, default=False)
        deleted: Mapped[bool] = mapped_column(Boolean, default=False)
        deleted_by: Mapped[str] = mapped_column(String(6), default="")
        deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
        updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
        created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)

    class EtaComment(Base):
        __tablename__ = "eta_comments"
        id: Mapped[int] = mapped_column(primary_key=True)
        post_id: Mapped[int] = mapped_column(ForeignKey("eta_posts.id", ondelete="CASCADE"), index=True)
        user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
        anon_no: Mapped[int] = mapped_column(Integer, default=0)
        body: Mapped[str] = mapped_column(Text)
        badge: Mapped[str] = mapped_column(String(20), default="")
        report_count: Mapped[int] = mapped_column(Integer, default=0)
        blinded: Mapped[bool] = mapped_column(Boolean, default=False)
        deleted: Mapped[bool] = mapped_column(Boolean, default=False)
        deleted_by: Mapped[str] = mapped_column(String(6), default="")
        deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
        created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    class EtaLike(Base):
        __tablename__ = "eta_likes"
        id: Mapped[int] = mapped_column(primary_key=True)
        post_id: Mapped[int] = mapped_column(ForeignKey("eta_posts.id", ondelete="CASCADE"), index=True)
        user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
        created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
        __table_args__ = (UniqueConstraint("post_id", "user_id"),)

    class EtaReport(Base):
        __tablename__ = "eta_reports"
        id: Mapped[int] = mapped_column(primary_key=True)
        board: Mapped[str] = mapped_column(String(10))
        target_type: Mapped[str] = mapped_column(String(8))
        target_id: Mapped[int] = mapped_column(Integer)
        post_id: Mapped[int | None] = mapped_column(ForeignKey("eta_posts.id", ondelete="SET NULL"), nullable=True)
        reporter_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
        author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
        reason: Mapped[str] = mapped_column(String(20))
        detail: Mapped[str] = mapped_column(String(300), default="")
        snapshot: Mapped[str] = mapped_column(Text, default="")
        status: Mapped[str] = mapped_column(String(8), default="open", index=True)
        handled_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
        handled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
        memo: Mapped[str] = mapped_column(String(300), default="")
        created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
        __table_args__ = (UniqueConstraint("target_type", "target_id", "reporter_id"),)

    class EtaChat(Base):
        __tablename__ = "eta_chats"
        id: Mapped[int] = mapped_column(primary_key=True)
        board: Mapped[str] = mapped_column(String(10))
        user_a: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
        user_b: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
        origin_post_id: Mapped[int | None] = mapped_column(ForeignKey("eta_posts.id", ondelete="SET NULL"), nullable=True)
        a_left: Mapped[bool] = mapped_column(Boolean, default=False)
        b_left: Mapped[bool] = mapped_column(Boolean, default=False)
        a_blocked: Mapped[bool] = mapped_column(Boolean, default=False)
        b_blocked: Mapped[bool] = mapped_column(Boolean, default=False)
        a_read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
        b_read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
        last_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
        created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
        __table_args__ = (UniqueConstraint("board", "user_a", "user_b"),)

    class EtaMessage(Base):
        __tablename__ = "eta_messages"
        id: Mapped[int] = mapped_column(primary_key=True)
        chat_id: Mapped[int] = mapped_column(ForeignKey("eta_chats.id", ondelete="CASCADE"), index=True)
        sender_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
        body: Mapped[str] = mapped_column(String(1000))
        deleted: Mapped[bool] = mapped_column(Boolean, default=False)
        created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)

    class EtaSanction(Base):
        __tablename__ = "eta_sanctions"
        user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
        until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
        reason: Mapped[str] = mapped_column(String(300), default="")
        created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
        created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    for _c in (EtaPost, EtaComment, EtaLike, EtaReport, EtaChat, EtaMessage, EtaSanction):
        setattr(models, _c.__name__, _c)

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.models import AuditLog, RateEvent, Teacher, User  # noqa: E402
from app.security import hash_pw  # noqa: E402
from app.seed import ADMIN_OTP, seed  # noqa: E402
from app.services import ensure_fields  # noqa: E402

PW = "demo1234"
FORBIDDEN_KEYS = {"user_id", "userId", "email", "name", "school", "reporterId", "authorId", "senderId"}


def _mk(db, role, email, name, **t):
    u = User(role=role, email=email, pw_hash=hash_pw(PW), email_verified=True, agreed_at=now())
    db.add(u)
    db.flush()
    if role == "teacher":
        db.add(Teacher(user_id=u.id, name=name, school=t.get("school", "에타고등학교"), school_type="특성화고",
                       track=t.get("track", "voc"), region=t.get("region", "경기"), verify=t.get("verify", "approved")))
    else:
        db.add(models.Instructor(user_id=u.id, name=name, contact_email=email, careers=[""] * 10, regions=[],
                                 alert={"on": True, "fields": []}))
    return u


@pytest.fixture(scope="module", autouse=True)
def data():
    Base.metadata.create_all(engine)
    db = SessionLocal()
    ensure_fields(db)
    seed(db)  # 관리자 계정(이미 있으면 건너뜀)
    if not db.scalar(select(User.id).where(User.email == "eta-t1@example.com")):
        _mk(db, "teacher", "eta-t1@example.com", "에타교사하나", school="하나공업고", region="경기")
        _mk(db, "teacher", "eta-t2@example.com", "에타교사둘", school="둘상업고", region="경기")
        _mk(db, "teacher", "eta-t3@example.com", "에타교사셋", school="셋마이스터고", region="서울")
        _mk(db, "teacher", "eta-t4@example.com", "에타교사넷", school="넷고", region="경기")
        _mk(db, "teacher", "eta-tp@example.com", "에타대기교사", school="대기고", region="경기", verify="pending")
        _mk(db, "teacher", "eta-tw@example.com", "에타탈퇴교사", school="탈퇴고", region="경기")
        _mk(db, "instructor", "eta-i1@example.com", "에타강사하나")
        _mk(db, "instructor", "eta-i2@example.com", "에타강사둘")
        db.commit()
    db.close()
    yield


def client(email=None, role=None):
    db = SessionLocal()
    db.query(RateEvent).delete()
    db.commit()
    db.close()
    c = TestClient(app)
    if role == "admin":
        r = c.post("/api/auth/admin-login", json={"email": "admin@example.com", "password": PW,
                                                   "otp": pyotp.TOTP(ADMIN_OTP).now()})
        assert r.status_code == 200, r.text
    elif email:
        role = "instructor" if email.startswith("eta-i") else "teacher"
        r = c.post("/api/auth/login", json={"role": role, "email": email, "password": PW})
        assert r.status_code == 200, r.text
    return c


T1, T2, T3, T4, TP, TW = (f"eta-{x}@example.com" for x in ("t1", "t2", "t3", "t4", "tp", "tw"))
I1, I2 = "eta-i1@example.com", "eta-i2@example.com"
NAMES = ["에타교사하나", "에타교사둘", "에타교사셋", "에타교사넷", "에타탈퇴교사", "에타강사하나", "에타강사둘",
         "하나공업고", "둘상업고", "셋마이스터고", "탈퇴고", "@example.com"]


def code(r):
    return r.json().get("detail", "").split("|")[-1]


def post(c, **kw):
    body = {"scope": "nat", "cat": "free", "title": "제목입니다", "body": "본문 내용입니다", "anon": True, "showBadge": True}
    body.update(kw)
    r = c.post("/api/eta/posts", json=body)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def no_identity(obj):
    """응답 어디에도 작성자 식별 키·이름·이메일·학교가 없는지."""
    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                assert k not in FORBIDDEN_KEYS, k
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(obj)
    s = json.dumps(obj, ensure_ascii=False)
    for n in NAMES:
        assert n not in s, n


def uid(email):
    db = SessionLocal()
    try:
        return db.scalar(select(User.id).where(User.email == email))
    finally:
        db.close()


def audits(action):
    db = SessionLocal()
    try:
        return db.query(AuditLog).filter(AuditLog.action == action).count()
    finally:
        db.close()


# 1) 로그인·직군
def test_access_and_board_separation():
    anon = client()
    assert anon.get("/api/eta/me").status_code == 401
    assert anon.get("/api/eta/posts").status_code == 401
    adm = client(role="admin")
    r = adm.get("/api/eta/me")
    assert r.status_code == 403 and code(r) == "role"
    assert adm.get("/api/eta/posts").status_code == 403
    t, i = client(T1), client(I1)
    assert t.get("/api/eta/me").json()["board"] == "teach"
    me = i.get("/api/eta/me").json()
    assert me["board"] == "inst" and me["name"] == "강사에타" and me["limits"] == {"hot": 5, "blind": 3}
    pid = post(i, cat="tip")
    # 다른 직군 글은 상세·댓글·공감·신고·대화 모두 404
    assert t.get(f"/api/eta/posts/{pid}").status_code == 404
    assert t.post(f"/api/eta/posts/{pid}/comments", json={"body": "댓글입니다"}).status_code == 404
    assert t.post(f"/api/eta/posts/{pid}/like").status_code == 404
    assert t.post("/api/eta/reports", json={"kind": "post", "id": pid, "why": "기타"}).status_code == 404
    assert t.post("/api/eta/dm", json={"postId": pid, "body": "안녕하세요"}).status_code == 404  # 강사↔선생님 대화 막음
    assert all(p["id"] != pid for p in t.get("/api/eta/posts").json()["items"])
    # 선생님 분류에 강사 분류를 쓰면 400
    r = t.post("/api/eta/posts", json={"scope": "nat", "cat": "tip", "title": "제목입니다", "body": "본문 내용입니다"})
    assert r.status_code == 400 and code(r) == "bad_param"
    # 일반 이용자는 관리자 API 403, 선생님은 지역 설정 403
    assert t.get("/api/admin/eta/reports").status_code == 403
    assert t.put("/api/eta/region", json={"region": "경기"}).status_code == 403


# 2) 인증 전 선생님
def test_unverified_teacher_read_only():
    pid = post(client(T1), title="인증 전 시험 글")
    p = client(TP)
    me = p.get("/api/eta/me").json()
    assert me["canWrite"] is False
    lst = p.get("/api/eta/posts").json()
    assert lst["canWrite"] is False and any(x["id"] == pid for x in lst["items"])
    assert p.get(f"/api/eta/posts/{pid}").status_code == 200
    for r in (p.post("/api/eta/posts", json={"scope": "nat", "cat": "free", "title": "제목입니다", "body": "본문 내용입니다"}),
              p.post(f"/api/eta/posts/{pid}/comments", json={"body": "댓글입니다"}),
              p.post(f"/api/eta/posts/{pid}/like"),
              p.post("/api/eta/reports", json={"kind": "post", "id": pid, "why": "기타"}),
              p.post("/api/eta/dm", json={"postId": pid, "body": "안녕하세요"})):
        assert r.status_code == 403 and code(r) == "not_verified", r.text


# 3) 익명성
def test_no_author_identity_in_responses():
    t1, t2, t4 = client(T1), client(T2), client(T4)
    pid = post(t1, title="익명성 시험 글", body="익명성 시험 본문")
    assert t2.post(f"/api/eta/posts/{pid}/comments", json={"body": "첫 댓글", "showBadge": True}).status_code == 200
    assert t1.post(f"/api/eta/posts/{pid}/comments", json={"body": "글쓴이 댓글"}).status_code == 200
    assert t4.post(f"/api/eta/posts/{pid}/comments", json={"body": "다른 사람 댓글"}).status_code == 200
    assert t2.post(f"/api/eta/posts/{pid}/comments", json={"body": "두 번째 댓글"}).status_code == 200
    d = t2.get(f"/api/eta/posts/{pid}").json()
    assert [c["author"] for c in d["comments"]] == ["익명1", "익명(글쓴이)", "익명2", "익명1"]
    assert d["author"] == "익명" and d["badge"] == "직업계고 선생님" and d["canDm"] is True
    no_identity(d)
    no_identity(t2.get("/api/eta/posts").json())
    no_identity(t2.get("/api/eta/posts?tab=mine").json())
    # 1:1 대화(공개 전)
    tid = t2.post("/api/eta/dm", json={"postId": pid, "body": "글 보고 연락드려요"}).json()["threadId"]
    no_identity(t1.get("/api/eta/dm").json())
    th = t1.get(f"/api/eta/dm/{tid}").json()
    no_identity(th)
    assert th["peer"] == "익명 선생님" and th["myReveal"] is None
    # 닉네임 글
    nid = post(t1, anon=False, nick="별명쌤", title="닉네임 글")
    assert t2.get(f"/api/eta/posts/{nid}").json()["author"] == "별명쌤"
    # 본인이 공개하면 그때만 이름이 보인다
    rv = t2.post(f"/api/eta/dm/{tid}/reveal", json={"email": False}).json()["reveal"]
    assert rv["name"] == "에타교사둘" and rv["info"] == "선생님 · 둘상업고" and rv["email"] == ""
    assert t2.post(f"/api/eta/dm/{tid}/reveal", json={}).status_code == 409
    assert t1.get(f"/api/eta/dm/{tid}").json()["peer"] == "에타교사둘 선생님"


# 4) 내용 검사
def test_contact_rejected_and_bad_words_masked():
    t = client(T1)
    for body in ("연락주세요 010-1234-5678", "전화 01012345678", "메일 abc.def@gmail.com", "학교 031-123-4567"):
        r = t.post("/api/eta/posts", json={"scope": "nat", "cat": "free", "title": "연락처 시험", "body": body})
        assert r.status_code == 400 and code(r) == "contact", body
    r = t.post("/api/eta/posts", json={"scope": "nat", "cat": "free", "title": "가", "body": "본문 내용입니다"})
    assert r.status_code == 400 and code(r) == "length"
    r = t.post("/api/eta/posts", json={"scope": "nat", "cat": "free", "title": "욕설 시험", "body": "이건 진짜 씨발 너무해요"})
    assert r.status_code == 200 and r.json()["masked"] is True
    assert "●●" in t.get(f"/api/eta/posts/{r.json()['id']}").json()["body"]
    pid = r.json()["id"]
    r = t.post(f"/api/eta/posts/{pid}/comments", json={"body": "제 메일 a@b.co"})
    assert r.status_code == 400 and code(r) == "contact"


# 5) 신고 3명 → 블라인드, 관리자 풀기·숨기기
def test_report_blind_and_admin_clear_hide():
    t1 = client(T1)
    pid = post(t1, title="신고될 글", body="신고될 본문입니다")
    reporters = [client(T2), client(T3), client(T4)]
    assert t1.post("/api/eta/reports", json={"kind": "post", "id": pid, "why": "기타"}).json()["detail"].endswith("|own")
    assert reporters[0].post("/api/eta/reports", json={"kind": "post", "id": pid, "why": "없는사유"}).status_code == 400
    blinds = [c.post("/api/eta/reports", json={"kind": "post", "id": pid, "why": "욕설·비하"}).json()["blind"]
              for c in reporters]
    assert blinds == [False, False, True]
    r = reporters[0].post("/api/eta/reports", json={"kind": "post", "id": pid, "why": "기타"})
    assert r.status_code == 409 and code(r) == "dup"
    d = t1.get(f"/api/eta/posts/{pid}").json()
    assert d["blind"] and d["title"] == "" and d["body"] == "" and d["reports"] == 3
    assert t1.get(f"/api/eta/posts/{pid}?show=1").json()["body"] == "신고될 본문입니다"
    r = reporters[1].post(f"/api/eta/posts/{pid}/like")
    assert r.status_code == 400 and code(r) == "blind"

    adm = client(role="admin")
    rep = adm.get("/api/admin/eta/reports").json()
    item = next(x for x in rep["items"] if x["kind"] == "post" and x["id"] == pid)
    assert item["reports"] == 3 and item["blind"] and not item["cleared"] and item["board"] == "teach"
    assert rep["openCount"] >= 1
    no_identity(rep)
    assert "a-eta" in adm.get("/api/boot").json()["me"]["badges"]
    assert adm.post(f"/api/admin/eta/xx/{pid}/clear", json={"cleared": True}).status_code == 400
    n0 = audits("eta.clear")
    assert adm.post(f"/api/admin/eta/post/{pid}/clear", json={"cleared": True}).status_code == 200
    assert audits("eta.clear") == n0 + 1
    d = t1.get(f"/api/eta/posts/{pid}").json()
    assert not d["blind"] and d["title"] == "신고될 글"
    assert adm.post(f"/api/admin/eta/post/{pid}/clear", json={"cleared": False}).status_code == 200
    assert audits("eta.unclear") >= 1
    assert t1.get(f"/api/eta/posts/{pid}").json()["blind"] is True
    # 숨기면 이용자에게 404, 목록에서 빠짐 → 풀면 다시 보임
    assert adm.post(f"/api/admin/eta/post/{pid}/hide", json={"hidden": True}).status_code == 200
    assert t1.get(f"/api/eta/posts/{pid}").status_code == 404
    assert all(p["id"] != pid for p in t1.get("/api/eta/posts").json()["items"])
    assert adm.post(f"/api/admin/eta/post/{pid}/hide", json={"hidden": False}).status_code == 200
    assert t1.get(f"/api/eta/posts/{pid}").status_code == 200
    assert audits("eta.hide") >= 1 and audits("eta.unhide") >= 1
    assert adm.post("/api/admin/eta/post/999999/hide", json={"hidden": True}).status_code == 404

    # 댓글도 3명이면 블라인드, 본문은 따로 열기
    cid = client(T4).post(f"/api/eta/posts/{pid}/comments", json={"body": "신고될 댓글"}).json()["id"]
    for c in (client(T1), client(T2), client(T3)):
        c.post("/api/eta/reports", json={"kind": "comment", "id": cid, "why": "특정인 비방"})
    cm = next(c for c in t1.get(f"/api/eta/posts/{pid}").json()["comments"] if c["id"] == cid)
    assert cm["blind"] and cm["body"] == "" and cm["myReported"]
    assert t1.get(f"/api/eta/comments/{cid}/body").json()["body"] == "신고될 댓글"


# 6) 1:1 대화 · 관리자 열람(신고된 대화의 최근 20개)
def test_dm_and_admin_view_limited():
    i1, i2 = client(I1), client(I2)
    pid = post(i1, cat="qna", title="강사 질문 글")
    r = i1.post("/api/eta/dm", json={"postId": pid, "body": "내 글에 대화"})
    assert r.status_code == 400 and code(r) == "self"
    tid = i2.post("/api/eta/dm", json={"postId": pid, "body": "질문 보고 연락드려요"}).json()["threadId"]
    again = i2.post("/api/eta/dm", json={"postId": pid, "body": "한 번 더요"}).json()
    assert again["threadId"] == tid and again["existing"] is True
    assert i1.get("/api/eta/me").json()["dmUnread"] == 2
    assert i1.get("/api/boot").json()["me"]["badges"].get("i-eta") == 2
    lst = i1.get("/api/eta/dm").json()
    assert lst["unread"] == 2 and lst["items"][0]["context"] == "강사 질문 글"
    for k in range(25):
        assert i1.post(f"/api/eta/dm/{tid}/messages", json={"body": f"답장 {k}"}).status_code == 200
    th = i1.get(f"/api/eta/dm/{tid}").json()
    assert len(th["messages"]) == 27 and th["unread"] == 0 and th["canSend"]
    r = i1.post(f"/api/eta/dm/{tid}/messages", json={"body": "제 번호 010-9999-8888"})
    assert r.status_code == 400 and code(r) == "contact"
    # 관리자는 사용자 대화 API 를 못 쓴다 / 남의 대화는 404
    adm = client(role="admin")
    assert adm.get(f"/api/eta/dm/{tid}").status_code == 403
    assert client(T1).get(f"/api/eta/dm/{tid}").status_code == 404
    # 신고(기본 차단)
    rr = i2.post(f"/api/eta/dm/{tid}/report", json={"why": "광고·영업"})
    assert rr.status_code == 200 and rr.json()["blocked"] is True
    assert i2.post(f"/api/eta/dm/{tid}/report", json={"why": "기타"}).status_code == 409
    r = i1.post(f"/api/eta/dm/{tid}/messages", json={"body": "받으세요"})
    assert r.status_code == 403 and code(r) == "blocked"
    rep = adm.get("/api/admin/eta/reports").json()
    dm = next(x for x in rep["dms"] if x["why"] == "광고·영업")
    assert dm["messageCount"] == 20 and dm["status"] == "open"
    n0 = audits("eta.dm_view")
    v = adm.get(f"/api/admin/eta/dm-reports/{dm['id']}").json()
    assert len(v["messages"]) == 20 and v["truncated"] is True
    assert {m["from"] for m in v["messages"]} <= {"신고한 사람", "신고된 사람"}
    assert v["messages"][-1]["body"] == "답장 24"
    no_identity(v)
    assert audits("eta.dm_view") == n0 + 1
    # 신고되지 않은 대화·없는 신고는 볼 수 없다
    assert adm.get("/api/admin/eta/dm-reports/999999").status_code == 404
    assert client(I1).get(f"/api/admin/eta/dm-reports/{dm['id']}").status_code == 403
    assert adm.post(f"/api/admin/eta/dm-reports/{dm['id']}/done", json={"memo": "확인함"}).status_code == 200
    assert audits("eta.dm_done") >= 1
    assert all(x["id"] != dm["id"] for x in adm.get("/api/admin/eta/reports").json()["dms"])
    # 차단 풀기
    assert i2.post(f"/api/eta/dm/{tid}/block", json={"on": False}).json()["blocked"] is False


# 7) 공감·인기글·지역
def test_like_hot_and_region():
    t1 = client(T1)
    pid = post(t1, title="공감 시험 글")
    r = t1.post(f"/api/eta/posts/{pid}/like")
    assert r.status_code == 400 and code(r) == "own_post"
    t2 = client(T2)
    assert t2.post(f"/api/eta/posts/{pid}/like").json() == {"ok": True, "liked": True, "likes": 1}
    assert t2.post(f"/api/eta/posts/{pid}/like").json()["liked"] is False
    # 지역: 경기 선생님은 경기 글에만 쓰기, 서울 게시판은 읽기만
    rid = post(t1, scope="rg", title="경기 지역 글")
    r = t1.post("/api/eta/posts", json={"scope": "rg", "region": "서울", "cat": "free", "title": "남의 지역", "body": "본문 내용입니다"})
    assert r.status_code == 403 and code(r) == "not_my_region"
    t3 = client(T3)  # 서울
    lst = t3.get("/api/eta/posts?scope=rg&region=경기").json()
    assert lst["browsing"] is True and lst["canWrite"] is False and any(p["id"] == rid for p in lst["items"])
    r = t3.post(f"/api/eta/posts/{rid}/comments", json={"body": "다른 지역 댓글"})
    assert r.status_code == 403 and code(r) == "not_my_region"
    assert t3.get("/api/eta/posts?scope=rg&region=없는곳").status_code == 400
    # 강사 지역: 처음엔 없음 → region_unset, 정한 뒤 하루 안에는 못 바꿈
    i1 = client(I1)
    r = i1.get("/api/eta/posts?scope=rg")
    assert r.status_code == 400 and code(r) == "region_unset"
    r = i1.put("/api/eta/region", json={"region": "없음"})
    assert code(r) == "region_invalid"
    ok = i1.put("/api/eta/region", json={"region": "부산"}).json()
    assert ok["region"] == "부산" and ok["regionLockedUntil"]
    r = i1.put("/api/eta/region", json={"region": "대구"})
    assert r.status_code == 400 and code(r) == "region_locked"
    assert i1.get("/api/eta/me").json()["myRegion"] == "부산"
    assert i1.get("/api/eta/posts?scope=rg").json()["region"] == "부산"


# 8) 탈퇴
def test_withdraw_marks_author_and_closes_dm():
    tw, t1 = client(TW), client(T1)
    pid = post(tw, anon=False, nick="곧탈퇴", title="탈퇴할 사람 글")
    other = post(t1, title="탈퇴자가 댓글 단 글")
    assert tw.post(f"/api/eta/posts/{other}/comments", json={"body": "탈퇴자 댓글"}).status_code == 200
    assert tw.post(f"/api/eta/posts/{other}/like").status_code == 200
    tid = t1.post("/api/eta/dm", json={"postId": pid, "body": "탈퇴 전 대화"}).json()["threadId"]
    assert tw.post(f"/api/eta/dm/{tid}/reveal", json={"email": True}).status_code == 200
    assert tw.post("/api/me/withdraw", json={"password": PW}).status_code == 200

    d = t1.get(f"/api/eta/posts/{pid}").json()
    assert d["author"] == "탈퇴한 회원" and d["canDm"] is False
    o = t1.get(f"/api/eta/posts/{other}").json()
    assert o["likes"] == 0 and o["comments"][-1]["author"] == "탈퇴한 회원"
    th = t1.get(f"/api/eta/dm/{tid}").json()
    assert th["closed"] is True and th["canSend"] is False and th["peerReveal"] is None
    r = t1.post(f"/api/eta/dm/{tid}/messages", json={"body": "보내지나요"})
    assert r.status_code == 403 and code(r) == "closed"
    r = t1.post("/api/eta/dm", json={"postId": pid, "body": "새로 대화"})
    assert r.status_code == 404
