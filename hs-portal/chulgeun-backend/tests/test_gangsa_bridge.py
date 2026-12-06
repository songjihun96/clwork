"""강사잇다 '학생 고민 답변' 창구·답변 규칙·채택 수 보내기 시험(2026-12-06 API 약속).

    cd hs-portal/chulgeun-backend && python -m pytest -q tests

test_flow.py 와 한 번에 돌려도 서로 흔들지 않게 한다(app 을 아직 안 불러왔으면 임시 DB 를 만들고, 이미 불러왔으면 같이 쓴다).
학생·선생님·운영자는 DB 에 바로 넣고 member_token 으로 들어간다. 강사잇다로 보내는 호출은 requests.post 를 바꿔 끼워 본다.
"""

import json
import os
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if "app.main" not in sys.modules:
    _tmp = Path(tempfile.mkdtemp(prefix="chulgeun-gb-test-"))
    os.environ.update({
        "CHULGEUN_DB_FILE": str(_tmp / "t.db"), "MAIL_OUTBOX_DIR": str(_tmp / "mail"), "CHULGEUN_SYNC_NOTIFY": "1",
        "CHULGEUN_JOBS": "0", "CHULGEUN_SUPER_EMAILS": "boss@ggm.kr", "SECRET_KEY": "t" * 40, "ENV": "test",
        "PARTNER_SECRET": "", "ANTHROPIC_API_KEY": "", "ANTHROPIC_API_KEYS": "", "SMS_PROVIDER": "",
    })
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app import board, common, crypto, gangsa  # noqa: E402
from app.auth import counselor_token, member_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def _jobfields_open(monkeypatch):
    """업종·직무 방침 시행일이 지난 것으로 둔다(닫힌 때는 test_11b). 다른 시험 파일이 먼저 app 을 불러도 맞게 시험마다."""
    monkeypatch.setenv("JOBFIELDS_FROM", "2026-01-01")
from app.models import Answer, Counselor, Member, Post, School, TeacherComment  # noqa: E402

SECRET = "gb-bridge-secret"
BASE = "/api/bridge/gangsa"
STUDENT, SCHOOL, COMPANY, TEACHER = "김창구", "창구시험고등학교", "한빛정밀", "윤담임"
UIDS = [8801, 8802, 8803, 8804]
GIDS = [501, 502, 503, 504, 505, 506, 999]
c = TestClient(app)
S = {}
OK = "강사잇다에서 쓴 답변입니다. 먼저 담당 선생님과 오늘 이야기해 보고, 근무 시간을 적어 두세요."   # 30자 넘음
OK2 = "고친 답변입니다. 근로계약서를 먼저 확인하고, 받지 못한 돈은 날짜별로 적어 두면 도움이 돼요."


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("GANGSA_TO_CHULGEUN_SECRET", SECRET)
    monkeypatch.setenv("GANGSA_BRIDGE_SECRET", "login-secret")
    monkeypatch.setenv("COMMENT_VISIBLE_FROM", "2000-01-01T00:00:00Z")
    monkeypatch.setattr(gangsa, "status", lambda gid: {"active": True})   # /c 로그인 상태 확인을 부르지 않게
    yield


@pytest.fixture(scope="module", autouse=True)
def _cleanup():
    """끝나면 이 파일이 만든 줄을 지운다(같은 DB 를 쓰는 test_flow 가 글 수를 세므로)."""
    yield
    from app.models import Alert, Reask
    db = SessionLocal()
    try:
        sid = S.get("school")
        if sid:
            pids = [p.id for p in db.query(Post).filter(Post.school_id == sid).all()]
            for model, col in ((Answer, Answer.post_id), (TeacherComment, TeacherComment.post_id),
                               (Reask, Reask.post_id)):
                db.query(model).filter(col.in_(pids or [-1])).delete(synchronize_session=False)
            db.query(Post).filter(Post.school_id == sid).delete(synchronize_session=False)
            mids = [m.id for m in db.query(Member).filter(Member.school_id == sid).all()]
            db.query(Alert).filter(Alert.member_id.in_(mids or [-1])).delete(synchronize_session=False)
        db.query(Member).filter(Member.udj_user_id.in_(UIDS)).delete(synchronize_session=False)
        if sid:
            db.query(School).filter(School.id == sid).delete(synchronize_session=False)
        db.query(Counselor).filter(Counselor.gangsa_user_id.in_(GIDS)).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


@pytest.fixture
def sent(monkeypatch):
    """강사잇다로 보내는 채택 수를 모은다(실제로 나가지 않음)."""
    box = []

    class R:
        status_code = 200

    def fake_post(url, json=None, headers=None, timeout=None):
        box.append({"url": url, "json": json, "secret": (headers or {}).get("X-Bridge-Secret")})
        return R()

    # 채택 수 보내기는 약속의 공용 값 GANGSA_BRIDGE_SECRET(강사잇다 CHULGEUN_BRIDGE_SECRET)만 쓴다
    monkeypatch.setenv("GANGSA_BRIDGE_SECRET", "push-secret")
    monkeypatch.setattr(gangsa.requests, "post", fake_post)
    return box


def H(gid=501, secret=SECRET):
    h = {"X-Bridge-Secret": secret}
    if gid is not None:
        h["X-Gangsa-User-Id"] = str(gid)
    return h


def put(pid, text, gid=501, name="정강사", certified=True):
    return c.put(f"{BASE}/posts/{pid}/answer", headers=H(gid), json={"body": text, "name": name, "certified": certified})


def mails():
    d = Path(os.environ["MAIL_OUTBOX_DIR"])
    return sorted(d.glob("*.eml")) if d.exists() else []


def _member(db, uid, role, name, school_id, **kw):
    m = Member(udj_user_id=uid, role=role, name=name, email=f"gb{uid}@x.kr", school_id=school_id,
               joined_at=datetime.utcnow(), privacy_ok_at=datetime.utcnow(), **kw)
    db.add(m)
    db.commit()
    db.refresh(m)
    return m


def _new_post(member_key="kim", title="회사 고민", body="일이 힘들어서 어떻게 해야 할지 모르겠어요. 조언 부탁해요."):
    r = c.post("/api/s/posts", headers=S[member_key], json={"title": title, "body": body})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _counselor(gid):
    db = SessionLocal()
    try:
        return db.query(Counselor).filter(Counselor.gangsa_user_id == gid).first()
    finally:
        db.close()


def _aid(pid, gid):
    return next(a["id"] for a in c.get(f"{BASE}/posts/{pid}", headers=H(gid)).json()["answers"] if a["mine"])


def test_01_setup():
    db = SessionLocal()
    try:
        s = School(name=SCHOOL, code="GBTEST", period_end=date(2099, 2, 28))
        db.add(s)
        db.commit()
        db.refresh(s)
        stu = _member(db, 8801, "student", STUDENT, s.id, class_name="3-7", company_enc=crypto.encrypt(COMPANY),
                      start_date=common.today_kst() - timedelta(days=15), industry="제조업", job_role="용접 보조",
                      email_ok=True)
        stu2 = _member(db, 8802, "student", "박다른", s.id, class_name="3-1")
        t = _member(db, 8803, "teacher", TEACHER, s.id)
        boss = _member(db, 8804, "super", "운영자", None)
        S.update(school=s.id, stu=stu.id, stu2=stu2.id,
                 kim={"Authorization": "Bearer " + member_token(stu)},
                 park={"Authorization": "Bearer " + member_token(stu2)},
                 t={"Authorization": "Bearer " + member_token(t)},
                 boss={"Authorization": "Bearer " + member_token(boss)})
    finally:
        db.close()
    body = (f"저는 {STUDENT}이고 {SCHOOL} 3-7반이에요. {COMPANY}에서 월급을 아직 못 받았어요. "
            "연락은 010-1234-5678 이나 kim@test.kr 로 주세요.")
    S["pid"] = _new_post(title=f"{COMPANY} 월급 문제", body=body)
    r = c.post(f"/api/t/posts/{S['pid']}/comments", headers=S["t"], json={"body": f"{STUDENT} 학생은 내일 상담 예정이에요."})
    assert r.status_code == 200, r.text


def test_02_secret_and_user_header(monkeypatch):
    for h in ({}, {"X-Bridge-Secret": "wrong"}, {"X-Gangsa-User-Id": "501"}):
        r = c.get(f"{BASE}/posts", headers=h)
        assert r.status_code == 403 and r.json() == {"detail": r.json()["detail"]}       # 몸통은 detail 하나
        assert r.headers.get("X-Error-Code") == "bridge_forbidden"
    assert c.get(f"{BASE}/adopt-counts", headers={"X-Bridge-Secret": "wrong"}).status_code == 403
    # 로그인용 값은 전용 값이 있으면 받지 않는다
    assert c.get(f"{BASE}/posts", headers=H(secret="login-secret")).status_code == 403
    # 전용 값이 비면 API 약속의 GANGSA_BRIDGE_SECRET 으로 연다, 둘 다 비면 닫힘
    monkeypatch.setenv("GANGSA_TO_CHULGEUN_SECRET", "")
    assert c.get(f"{BASE}/posts", headers=H(secret="login-secret")).status_code == 200
    monkeypatch.setenv("GANGSA_BRIDGE_SECRET", "")
    assert c.get(f"{BASE}/posts", headers=H(secret="")).status_code == 403
    assert c.get(f"{BASE}/posts", headers=H(secret="login-secret")).status_code == 403
    monkeypatch.setenv("GANGSA_TO_CHULGEUN_SECRET", SECRET)
    # 강사 머리글
    for bad in (None, "abc", "0"):
        r = c.get(f"{BASE}/posts", headers=H(gid=bad))
        assert r.status_code == 400 and r.headers.get("X-Error-Code") == "bad_user"
    assert c.get(f"{BASE}/posts?tab=zzz", headers=H()).status_code == 400
    assert c.get(f"{BASE}/posts/999999", headers=H()).status_code == 404


def test_03_list_and_detail_masked():
    r = c.get(f"{BASE}/posts", headers=H(999))
    assert r.status_code == 200, r.text
    assert _counselor(999) is None                       # 읽기만 해서는 강사 줄을 만들지 않는다
    data = r.json()
    assert set(data) == {"items", "has_more", "open_count"}
    item = next(x for x in data["items"] if x["id"] == S["pid"])
    assert set(item) == {"id", "title", "created_at", "state", "answer_count", "days", "danger", "labor",
                         "answered_by_me", "my_answer_adopted", "adopted_by", "comment_count", "profile"}
    assert item["labor"] is True and item["state"] == "waiting" and item["adopted_by"] == ""
    assert item["comment_count"] == 1 and item["created_at"].endswith("Z")
    assert item["profile"] == {"grade": "직업계고 3학년", "status": "현장실습 3주차", "industry": "제조업", "job": "용접 보조"}
    d = c.get(f"{BASE}/posts/{S['pid']}", headers=H(999)).json()
    assert {"body", "ai_answer", "answers", "teacher_comments", "reasks", "my_answer", "profile", "labor"} <= set(d)
    assert d["my_answer"] is None
    assert d["teacher_comments"][0]["label"] == "담당 선생님" and "OO" in d["teacher_comments"][0]["body"]
    dump = json.dumps([data, d], ensure_ascii=False)
    for secret_word in (STUDENT, "창구", SCHOOL, COMPANY, "3-7", TEACHER, "010-1234", "kim@test.kr", "member_id",
                        "school", "company", "class_name"):
        assert secret_word not in dump, secret_word
    assert "(번호 가림)" in d["body"] and "(메일 가림)" in d["body"]


def test_03b_ai_answer_masked_for_counselor():
    """AI 첫 답변은 가렸던 이름을 되돌려 학생에게 보여 준다 → 강사(창구·/c)에게는 다시 가려서(2026-12-06 보안 검토 지적)."""
    from app import counsel
    from app.models import Post
    db = SessionLocal()
    try:
        p = db.get(Post, S["pid"])
        p.ai_answer, p.ai_state = f"{STUDENT} 학생, {COMPANY}에 먼저 말해 보고 {SCHOOL} 선생님께도 알려요. 010-1234-5678", "done"
        db.commit()
        local = json.dumps(counsel.post_view(db, p, None, True), ensure_ascii=False)
    finally:
        db.close()
    d = c.get(f"{BASE}/posts/{S['pid']}", headers=H(999)).json()
    assert d["ai_answer"] and "OO" in d["ai_answer"] and "(번호 가림)" in d["ai_answer"]
    for dump in (json.dumps(d, ensure_ascii=False), local):
        for w in (STUDENT, COMPANY, SCHOOL, "010-1234"):
            assert w not in dump, w


def test_04_answer_rules():
    pid = S["pid"]
    n_mail = len(mails())
    for bad, code in (("짧은 답변", "too_short"), ("가" * 29, "too_short"),
                      (OK + " 전화 010-9999-8888", "contact_blocked"), (OK + " 메일 a.b@c.kr", "contact_blocked"),
                      (OK + " 번호 02 123 4567", "contact_blocked")):
        r = put(pid, bad)
        assert r.status_code == 400 and r.headers.get("X-Error-Code") == code, (bad, r.text)
    assert _counselor(501) is None                         # 규칙에 걸리면 강사 줄도 만들지 않는다
    r = put(pid, "가" * 30)                                 # 딱 30자는 된다
    assert r.status_code == 200, r.text
    me = _counselor(501)
    assert me and me.name == "정강사" and me.certified is True    # 처음 답한 강사잇다 강사 자동 생성
    assert len(mails()) == n_mail + 1                       # 새 답은 학생에게 알림
    r = put(pid, OK2, name="정강사2", certified=False)       # 두 번째는 새 답이 아니라 고치기(1인 1답)
    assert r.status_code == 200
    d = r.json()
    assert [a["body"] for a in d["answers"] if a["mine"]] == [OK2]
    assert d["my_answer"]["editable"] is True and d["my_answer"]["hidden"] is False
    assert len(mails()) == n_mail + 1                       # 고쳐도 다시 알리지 않는다
    assert _counselor(501).name == "정강사2" and _counselor(501).certified is False
    db = SessionLocal()
    try:
        assert db.query(Answer).filter(Answer.post_id == pid, Answer.counselor_id == me.id).count() == 1
        with pytest.raises(board.ApiError) as e:            # 공통 함수로 두 번째 답 → 409 already_answered
            board.add_answer(db, db.get(Post, pid), db.get(Counselor, me.id), OK)
        assert e.value.status_code == 409 and e.value.code == "already_answered"
    finally:
        db.close()
    # /c 화면도 30자·연락처 규칙(20→30)
    co = {"Authorization": "Bearer " + counselor_token(_counselor(501))}
    assert c.post(f"/api/c/posts/{pid}/answer", headers=co, json={"body": "가" * 25}).status_code == 400
    assert c.post(f"/api/c/posts/{pid}/answer", headers=co, json={"body": OK + " 010-1111-2222"}).status_code == 400
    cp = c.get(f"/api/c/posts/{pid}", headers=co).json()
    assert cp["teacher_comments"][0]["label"] == "담당 선생님" and TEACHER not in json.dumps(cp, ensure_ascii=False)
    assert all(a["adopted_by"] == "" for a in cp["answers"])
    # 목록 표시
    item = next(x for x in c.get(f"{BASE}/posts?tab=mine", headers=H(501)).json()["items"] if x["id"] == pid)
    assert item["answered_by_me"] is True and item["state"] == "answered"


def test_05_delete_before_adopt_and_reanswer():
    pid = S["pid"]
    assert put(pid, OK, gid=503, name="삼강사").status_code == 200
    before = c.get(f"{BASE}/posts", headers=H(503)).json()["open_count"]
    n_mail = len(mails())
    r = c.delete(f"{BASE}/posts/{pid}/answer", headers=H(503))
    assert r.status_code == 200 and r.json() == {"ok": True}
    d = c.get(f"{BASE}/posts/{pid}", headers=H(503)).json()
    assert d["my_answer"] is None and not any(a["mine"] for a in d["answers"])
    assert c.get(f"{BASE}/posts", headers=H(503)).json()["open_count"] == before + 1
    assert len(mails()) == n_mail                           # 지워도 알림은 건드리지 않는다
    assert c.delete(f"{BASE}/posts/{pid}/answer", headers=H(503)).status_code == 404
    assert c.delete(f"{BASE}/posts/{pid}/answer", headers=H(999)).status_code == 404
    stu_view = c.get(f"/api/s/posts/{pid}", headers=S["kim"]).json()
    assert all(a["counselor"] != "삼강사" for a in stu_view["answers"])
    assert put(pid, OK, gid=503, name="삼강사").status_code == 200      # 지운 뒤 다시 쓸 수 있다


def test_06_hidden_and_blocked():
    pid = S["pid"]
    db = SessionLocal()
    try:
        a = db.query(Answer).filter(Answer.post_id == pid, Answer.counselor_id == _counselor(503).id).first()
        a.hidden = True
        db.commit()
    finally:
        db.close()
    r = put(pid, OK2, gid=503)
    assert r.status_code == 403 and r.headers.get("X-Error-Code") == "answer_hidden"
    assert c.delete(f"{BASE}/posts/{pid}/answer", headers=H(503)).status_code == 403
    d = c.get(f"{BASE}/posts/{pid}", headers=H(503)).json()
    assert d["my_answer"]["hidden"] is True and d["my_answer"]["editable"] is False
    assert not any(a["mine"] for a in d["answers"])          # answers[] 에는 숨긴 답이 없다
    db = SessionLocal()
    try:
        db.query(Counselor).filter(Counselor.gangsa_user_id == 503).update({Counselor.blocked: True})
        db.commit()
    finally:
        db.close()
    for r in (c.get(f"{BASE}/posts", headers=H(503)), c.get(f"{BASE}/posts/{pid}", headers=H(503)),
              put(pid, OK, gid=503), c.delete(f"{BASE}/posts/{pid}/answer", headers=H(503))):
        assert r.status_code == 403 and r.headers.get("X-Error-Code") == "counselor_blocked"
        assert "정지" in r.json()["detail"]
    ac = c.get(f"{BASE}/adopt-counts?ids=503", headers=H()).json()
    assert ac["items"][0]["blocked"] is True


def _core(j):
    """보낸 몸통에서 선택 칸 answer_count 를 뺀 것."""
    return {k: v for k, v in j.items() if k != "answer_count"}


def test_07_adopt_pushes_and_locks(sent):
    pid = S["pid"]
    assert put(pid, OK, gid=502, name="이강사").status_code == 200
    r = c.post(f"/api/s/posts/{pid}/adopt", headers=S["kim"], json={"answer_id": _aid(pid, 501)})
    assert r.status_code == 200, r.text
    assert len(sent) == 1 and sent[0]["url"] == gangsa.api_base() + "/api/bridge/chulgeun/adopt-count"
    assert sent[0]["secret"] == "push-secret"
    assert _core(sent[0]["json"]) == {"source": "chulgeun", "gangsa_user_id": 501, "adopt_count": 1}
    assert isinstance(sent[0]["json"]["answer_count"], int) and sent[0]["json"]["answer_count"] >= 1
    d = c.get(f"{BASE}/posts/{pid}", headers=H(501)).json()
    assert d["state"] == "adopted" and d["adopted_by"] == "student"
    assert d["my_answer"]["adopted"] is True and d["my_answer"]["adopted_by"] == "student"
    assert d["my_answer"]["editable"] is False
    item = next(x for x in c.get(f"{BASE}/posts?tab=adopted", headers=H(501)).json()["items"] if x["id"] == pid)
    assert item["my_answer_adopted"] is True
    # 채택 뒤 고치기·지우기 금지
    r = put(pid, OK2)
    assert r.status_code == 409 and r.headers.get("X-Error-Code") == "post_closed"
    r = c.delete(f"{BASE}/posts/{pid}/answer", headers=H(501))
    assert r.status_code == 409 and r.headers.get("X-Error-Code") == "answer_adopted"
    r = c.delete(f"{BASE}/posts/{pid}/answer", headers=H(502))
    assert r.status_code == 409 and r.headers.get("X-Error-Code") == "post_closed"
    assert put(pid, OK2, gid=505).status_code == 409          # 닫힌 글에 새 답도 안 됨
    # 운영자가 채택된 답을 숨기면 채택이 풀리고 강사잇다에도 바로 줄여 보낸다
    sent.clear()
    r = c.patch(f"/api/admin/answers/{_aid(pid, 501)}", headers=S["boss"], json={"hidden": True})
    assert r.status_code == 200, r.text
    assert sent and _core(sent[0]["json"]) == {"source": "chulgeun", "gangsa_user_id": 501, "adopt_count": 0}


def test_08_push_failure_does_not_block(monkeypatch):
    monkeypatch.setenv("GANGSA_BRIDGE_SECRET", "push-secret")
    calls = []

    def boom(*a, **k):
        calls.append(1)
        raise gangsa.requests.ConnectionError("down")

    monkeypatch.setattr(gangsa.requests, "post", boom)
    pid = _new_post()
    assert put(pid, OK, gid=502, name="이강사").status_code == 200
    r = c.post(f"/api/s/posts/{pid}/adopt", headers=S["kim"], json={"answer_id": _aid(pid, 502)})
    assert r.status_code == 200 and r.json()["state"] == "adopted"
    assert calls == [1]


def test_08b_push_secret_is_shared_value_only(monkeypatch):
    """채택 수 보내기 비밀값은 GANGSA_BRIDGE_SECRET 하나뿐(강사잇다가 모르는 별도 이름은 안 씀)."""
    monkeypatch.setenv("CHULGEUN_TO_GANGSA_SECRET", "other")
    monkeypatch.setenv("GANGSA_BRIDGE_SECRET", "shared")
    assert gangsa.adopt_secret() == "shared"
    monkeypatch.setenv("GANGSA_BRIDGE_SECRET", "")
    assert gangsa.adopt_secret() == "" and not gangsa.adopt_push_ready()


def test_09_adopt_count_cap_and_teacher(sent):
    """같은 학생 채택은 3번까지만, 선생님 추천은 1번으로 센다. adopt-counts 와 보낸 값이 같다."""
    for _ in range(4):                                        # 김창구 4번 채택 → 3
        pid = _new_post()
        assert put(pid, OK, gid=504, name="사강사").status_code == 200
        assert c.post(f"/api/s/posts/{pid}/adopt", headers=S["kim"], json={"answer_id": _aid(pid, 504)}).status_code == 200
    assert sent[-1]["json"]["adopt_count"] == 3
    pid = _new_post("park")                                   # 박다른 글, 8일 지나 선생님 추천 → 4
    assert put(pid, OK, gid=504, name="사강사").status_code == 200
    db = SessionLocal()
    try:
        p = db.get(Post, pid)
        p.clock_at = datetime.utcnow() - timedelta(days=board.RECOMMEND_DAYS + 1)
        db.commit()
    finally:
        db.close()
    r = c.post(f"/api/t/posts/{pid}/recommend", headers=S["t"], json={"answer_id": _aid(pid, 504)})
    assert r.status_code == 200, r.text
    assert sent[-1]["json"] == {"source": "chulgeun", "gangsa_user_id": 504, "adopt_count": 4, "answer_count": 5}
    d = c.get(f"{BASE}/posts/{pid}", headers=H(504)).json()
    assert d["adopted_by"] == "teacher" and d["my_answer"]["adopted_by"] == "teacher"
    assert c.delete(f"{BASE}/posts/{pid}/answer", headers=H(504)).status_code == 409    # 추천 채택도 못 지움
    ac = c.get(f"{BASE}/adopt-counts?ids=504,506", headers={"X-Bridge-Secret": SECRET}).json()
    assert ac["source"] == "chulgeun" and ac["as_of"].endswith("Z")
    by = {x["gangsa_user_id"]: x for x in ac["items"]}
    assert by[504]["adopt_count"] == 4 and by[504]["answer_count"] == 5
    assert by[506] == {"gangsa_user_id": 506, "adopt_count": 0, "answer_count": 0, "blocked": False}
    allc = {x["gangsa_user_id"] for x in c.get(f"{BASE}/adopt-counts", headers={"X-Bridge-Secret": SECRET}).json()["items"]}
    assert {501, 502, 504} <= allc and 506 not in allc
    # 학생 화면은 예전처럼 출근해 기준 badge(마크 칸 추가 없음)
    sa = c.get(f"/api/s/posts/{pid}", headers=S["park"]).json()["answers"][0]
    assert sa["adopt_count"] == 4 and "mark" not in sa
    # 창구 답변 mark 모양 {name, level}
    assert board.mark(29) is None and board.mark(30) == {"name": "반딧불", "level": 1}
    assert board.mark(60)["level"] == 2 and board.mark(100) == {"name": "등대", "level": 3}


def test_10_paging_and_open_count():
    p1, p2 = _new_post(), _new_post()
    assert put(p1, OK, gid=502, name="이강사").status_code == 200
    r = c.get(f"{BASE}/posts?limit=1", headers=H(999)).json()
    assert len(r["items"]) == 1 and r["has_more"] is True
    r2 = c.get(f"{BASE}/posts?limit=1&offset=1", headers=H(999)).json()
    assert r2["items"][0]["id"] != r["items"][0]["id"]
    assert c.get(f"{BASE}/posts?limit=999", headers=H(999)).status_code == 200
    # 999 는 아무 데도 안 답함 → open_count = 열린 글 전부, 502 는 답한 열린 글만큼 적다
    full = c.get(f"{BASE}/posts?limit=200", headers=H(999)).json()
    assert full["open_count"] == len(full["items"])
    open_ids = {x["id"] for x in full["items"]}
    assert {p1, p2} <= open_ids
    # 답 적은 글이 먼저: 답 0개인 p2 가 답 1개인 p1 보다 앞
    order = [x["id"] for x in full["items"]]
    assert order.index(p2) < order.index(p1)
    r502 = c.get(f"{BASE}/posts?limit=200", headers=H(502)).json()
    mine_open = sum(1 for x in r502["items"] if x["answered_by_me"])
    assert mine_open >= 1 and r502["open_count"] == len(r502["items"]) - mine_open


def test_11_member_industry_job():
    r = c.patch("/api/me", headers=S["park"], json={"industry": "IT", "job_role": "웹 개발 보조"})
    assert r.status_code == 200 and r.json()["industry"] == "IT" and r.json()["job_role"] == "웹 개발 보조"
    assert c.patch("/api/me", headers=S["park"], json={"job_role": "가" * 41}).status_code == 400
    assert c.patch("/api/me", headers=S["park"], json={"industry": "가" * 41}).status_code == 400
    r = c.patch("/api/me", headers=S["park"], json={"industry": "", "job_role": ""})
    assert r.json()["industry"] == "" and r.json()["job_role"] == ""
    # 선생님은 보기만(자기 칸을 바꾸지 못함, 학생 칸은 목록에서 보임)
    r = c.patch("/api/me", headers=S["t"], json={"industry": "IT"})
    assert r.status_code == 200 and r.json()["industry"] == ""
    c.patch("/api/me", headers=S["park"], json={"industry": "서비스"})
    pid = _new_post("park")
    tv = c.get(f"/api/t/posts/{pid}", headers=S["t"]).json()
    assert tv["industry"] == "서비스"
    # 업종이 비어도 강사 목록에서 빠지지 않는다
    c.patch("/api/me", headers=S["park"], json={"industry": ""})
    item = next(x for x in c.get(f"{BASE}/posts?limit=200", headers=H(999)).json()["items"] if x["id"] == pid)
    assert item["profile"]["industry"] == "" and item["profile"]["status"] == "현장실습 전"


def test_11b_jobfields_closed_before_policy_date(monkeypatch):
    """방침 시행일 전: 업종·직무를 받지 않고, 강사에게 학생 정보 줄(학년·주차·업종·직무)을 주지 않는다."""
    monkeypatch.setenv("JOBFIELDS_FROM", "2099-01-01")
    o = c.get("/api/s/post-options", headers=S["park"]).json()
    assert o["open"] is False and o["opens_on"] == "2099-01-01"
    with SessionLocal() as db:
        before = db.get(Member, c.get("/api/me", headers=S["park"]).json()["id"]).industry or ""
    r = c.patch("/api/me", headers=S["park"], json={"industry": "건설", "job_role": "현장 보조"})
    assert r.status_code == 200 and r.json()["industry"] == before and r.json()["job_role"] != "현장 보조"
    with SessionLocal() as db:
        stu = db.query(Member).filter(Member.industry == "제조업").first()
        assert board.student_profile(stu, db.get(School, stu.school_id)) == {"grade": "", "status": "", "industry": "", "job": ""}
    monkeypatch.setenv("JOBFIELDS_FROM", "2026-01-01")
    assert c.get("/api/s/post-options", headers=S["park"]).json()["open"] is True
