"""전국·지역 익명 게시판 검사(2026-11-29).

확인할 것:
  (1) 공개 전엔 학생 메뉴에서 숨고(404), 미리 볼 학생 메일만 쓸 수 있다. 운영자만 스위치를 바꾼다
  (2) 현재 위치 → 시·도 확인표: 서울·부산 좌표, 국외 좌표 거절, 좌표는 어디에도 저장하지 않는다
  (3) 전국 글: 위치 확인 없이도 누구나 쓰고 본다
  (4) 지역 글: 확인표가 있어야 쓰고, 같은 시·도 학생만 목록·글·댓글을 본다
      (다른 시·도 404, 확인표 없음 403, 남의 확인표·끝난 확인표·위조 확인표는 무효)
  (5) 학생만 쓴다(학교 계정·운영자는 403). 비로그인 401
  (6) 익명: 학생 화면에 작성자 정보가 없고, 댓글은 글쓴이·익명1·익명2
  (7) 금칙어 가림, 내 글 공감 금지, 남의 글 고치기·지우기 금지
  (8) 신고 3번 자동 숨김, 차단하면 그 사람 글이 안 보임, 알림함
  (9) 운영자: 목록엔 작성자 없음, 글을 열면 작성자 + 감사 기록, 지우기·되살리기,
      작성자가 직접 지운 글은 되살리기 거절
  (10) 탈퇴하면 글·댓글이 지워지고 남의 글 댓글 수가 맞춰진다
실행:  cd backend && python tests/board.py
"""
import os
import sys
import tempfile
from datetime import datetime, timedelta

DB = os.path.join(tempfile.gettempdir(), "udj_board.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ.pop("KAKAO_REST_KEY", None)          # 카카오 없이 가까운 학교로 시·도를 어림한다
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from fastapi.testclient import TestClient  # noqa: E402
from jose import jwt  # noqa: E402

from app import board  # noqa: E402
from app.auth import hash_password  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import AdminAuditLog, Role, School, User  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


db = SessionLocal()
pw = hash_password("pass1234")
db.add_all([
    School(name="가상서울고", category="특성화고", region="서울", address="서울 중구", latitude=37.5665, longitude=126.9780),
    School(name="가상부산고", category="특성화고", region="부산", address="부산 중구", latitude=35.1796, longitude=129.0756),
])
users = {
    "adm": User(email="admin@example.com", name="운영자", role=Role.admin, password_hash=pw),
    "a": User(email="a@example.com", name="서울학생", role=Role.student, password_hash=pw),
    "a2": User(email="a2@example.com", name="서울학생둘", role=Role.student, password_hash=pw),
    "b": User(email="b@example.com", name="부산학생", role=Role.student, password_hash=pw),
    "c": User(email="c@example.com", name="위치없는학생", role=Role.student, password_hash=pw),
    "sch": User(email="school@example.com", name="학교", role=Role.school, password_hash=pw),
}
db.add_all(users.values()); db.commit()
ID = {k: u.id for k, u in users.items()}
db.close()

c = TestClient(app)
TOK = {}
for k, u in [("adm", "admin"), ("a", "a"), ("a2", "a2"), ("b", "b"), ("c", "c"), ("sch", "school")]:
    r = c.post("/api/auth/login", json={"email": f"{u}@example.com", "password": "pass1234"})
    TOK[k] = r.json().get("access_token")
chk("로그인 토큰", all(TOK.values()), TOK)


def H(k, region_token=None):
    h = {"Authorization": f"Bearer {TOK[k]}"}
    if region_token:
        h["X-Board-Region"] = region_token
    return h


print("(1) 공개 스위치")
r = c.get("/api/board/boards", headers=H("a"))
chk("공개 전 boards: hidden", r.status_code == 200 and r.json()["access"]["hidden"] is True, r.text)
chk("공개 전 글 목록 404", c.get("/api/board/posts", headers=H("a")).status_code == 404)
chk("학생은 운영자 설정 못 바꿈 403",
    c.put("/api/admin/board/settings", headers=H("a"), json={"visible": True}).status_code == 403)
r = c.put("/api/admin/board/settings", headers=H("adm"), json={"preview_emails": "a@example.com"})
chk("미리 볼 메일 저장", r.status_code == 200 and r.json()["preview_emails"] == ["a@example.com"], r.text)
r = c.get("/api/board/boards", headers=H("a")).json()["access"]
chk("미리 볼 학생은 쓸 수 있음(preview 표시)", r["ok"] and r["preview"], r)
chk("다른 학생은 여전히 404", c.get("/api/board/posts", headers=H("b")).status_code == 404)
r = c.put("/api/admin/board/settings", headers=H("adm"), json={"visible": True})
chk("학생에게 공개", r.status_code == 200 and r.json()["visible"] is True, r.text)
r = c.get("/api/board/boards", headers=H("b")).json()
chk("공개 뒤 b 사용 가능, 위치 확인 전이라 전국만", r["access"]["ok"] and r["region"] == ""
    and [g["key"] for g in r["groups"]] == ["nation"], r)

print("(2) 현재 위치 → 시·도")
r = c.post("/api/board/locate", headers=H("a"), json={"lat": 37.57, "lng": 126.98})
chk("서울 좌표 → 서울", r.status_code == 200 and r.json()["region"] == "서울", r.text)
RA = r.json()["token"]
RA2 = c.post("/api/board/locate", headers=H("a2"), json={"lat": 37.50, "lng": 127.03}).json()["token"]
r = c.post("/api/board/locate", headers=H("b"), json={"lat": 35.16, "lng": 129.06})
chk("부산 좌표 → 부산", r.status_code == 200 and r.json()["region"] == "부산", r.text)
RB = r.json()["token"]
chk("국외 좌표 거절 400", c.post("/api/board/locate", headers=H("c"), json={"lat": 48.85, "lng": 2.35}).status_code == 400)
chk("학교에서 먼 국내 좌표(바다)는 알 수 없음 400",
    c.post("/api/board/locate", headers=H("c"), json={"lat": 33.0, "lng": 124.0}).status_code == 400)
chk("학교 계정은 위치 확인 403",
    c.post("/api/board/locate", headers=H("sch"), json={"lat": 37.57, "lng": 126.98}).status_code == 403)
r = c.get("/api/board/boards", headers=H("a", RA)).json()
chk("확인표를 보내면 우리 지역 게시판이 보임", r["region"] == "서울" and len(r["groups"]) == 2, r)
# 좌표를 저장하는 칸이 없다: 게시판 표 어디에도 lat/lng 열이 없다
cols = {col.name for t in [board.BoardPost, board.BoardComment, board.BoardAlert] for col in t.__table__.columns}
chk("게시판 표에 좌표 칸 없음", not ({"lat", "lng", "latitude", "longitude"} & cols), cols)

print("(3) 전국 글")
r = c.post("/api/board/posts", headers=H("c"),
           json={"scope": "nation", "category": "free", "title": "전국 첫 글", "body": "안녕하세요", "tag": "daily"})
chk("위치 확인 없이 전국 글 쓰기", r.status_code == 200, r.text)
P_NATION = r.json()["id"]
for k, t in [("a", RA), ("b", RB), ("c", None)]:
    items = c.get("/api/board/posts?board=nation-free", headers=H(k, t)).json()["items"]
    chk(f"{k} 전국 글 보임", any(i["id"] == P_NATION for i in items))

print("(4) 지역 글")
chk("확인표 없이 지역 글 쓰기 403", c.post("/api/board/posts", headers=H("c"), json={
    "scope": "region", "category": "free", "title": "x", "body": "x"}).status_code == 403)
r = c.post("/api/board/posts", headers=H("a", RA),
           json={"scope": "region", "category": "info", "title": "서울 입학설명회", "body": "토요일에 있어요"})
chk("서울 학생 지역 글 쓰기", r.status_code == 200, r.text)
P_SEOUL = r.json()["id"]
items = c.get("/api/board/posts?board=region-info", headers=H("a2", RA2)).json()["items"]
chk("같은 서울 학생 목록에 보임", any(i["id"] == P_SEOUL for i in items))
items = c.get("/api/board/posts?board=region-info", headers=H("b", RB)).json()["items"]
chk("부산 학생 목록엔 안 보임", not any(i["id"] == P_SEOUL for i in items))
chk("부산 학생이 글을 열면 404", c.get(f"/api/board/posts/{P_SEOUL}", headers=H("b", RB)).status_code == 404)
chk("부산 학생 댓글 404", c.post(f"/api/board/posts/{P_SEOUL}/comments", headers=H("b", RB),
                                json={"body": "몰래"}).status_code == 404)
chk("확인표 없는 학생 글 열면 403", c.get(f"/api/board/posts/{P_SEOUL}", headers=H("c")).status_code == 403)
chk("확인표 없는 학생 지역 목록 403", c.get("/api/board/posts?board=region-info", headers=H("c")).status_code == 403)
items = c.get("/api/board/posts?board=all", headers=H("b", RB)).json()["items"]
chk("부산 학생 '전체 글'에도 서울 글 없음", not any(i["id"] == P_SEOUL for i in items))
chk("남의 확인표(서울 학생 것)를 부산 학생이 쓰면 무효",
    c.get(f"/api/board/posts/{P_SEOUL}", headers=H("b", RA)).status_code == 403)
old = jwt.encode({"sub": str(ID["c"]), "typ": "board_region", "rgn": "서울",
                  "exp": datetime.utcnow() - timedelta(minutes=1)}, "x", algorithm="HS256")
chk("끝난 확인표 무효", c.get(f"/api/board/posts/{P_SEOUL}", headers=H("c", old)).status_code == 403)
fake = jwt.encode({"sub": str(ID["c"]), "typ": "board_region", "rgn": "서울",
                   "exp": datetime.utcnow() + timedelta(hours=1)}, "다른키", algorithm="HS256")
chk("위조 확인표 무효", c.get(f"/api/board/posts/{P_SEOUL}", headers=H("c", fake)).status_code == 403)
login_as_pass = TOK["c"]
chk("로그인 토큰을 확인표로 쓰면 무효",
    c.get(f"/api/board/posts/{P_SEOUL}", headers=H("c", login_as_pass)).status_code == 403)
# 서울 학생이 부산에 가면 서울 글은 안 보이고, 내 글 모아 보기에선 남아 지울 수 있다
RA_BUSAN = c.post("/api/board/locate", headers=H("a"), json={"lat": 35.17, "lng": 129.07}).json()["token"]
chk("서울 학생이 부산에서 확인하면 부산 글만",
    c.get(f"/api/board/posts/{P_SEOUL}", headers=H("a", RA_BUSAN)).status_code == 404)

print("(5) 역할")
chk("학교 계정 글쓰기 403", c.post("/api/board/posts", headers=H("sch"), json={
    "scope": "nation", "category": "free", "title": "x", "body": "x"}).status_code == 403)
chk("운영자도 학생 화면 글쓰기 403", c.post("/api/board/posts", headers=H("adm"), json={
    "scope": "nation", "category": "free", "title": "x", "body": "x"}).status_code == 403)
chk("비로그인 401", c.get("/api/board/posts").status_code == 401)
chk("학생은 운영자 목록 403", c.get("/api/admin/board/posts", headers=H("a")).status_code == 403)

print("(6) 익명")
c.post(f"/api/board/posts/{P_SEOUL}/comments", headers=H("a2", RA2), json={"body": "갈게요"})
r = c.post(f"/api/board/posts/{P_SEOUL}/comments", headers=H("a", RA), json={"body": "고마워요"})
d = r.json()
whos = [x["who"] for x in d["comments"]]
chk("댓글 이름 익명1·글쓴이", whos == ["익명1", "글쓴이"], whos)
txt = r.text
chk("학생 화면에 이름·메일·user_id 없음",
    "서울학생" not in txt and "@example.com" not in txt and "user_id" not in txt, txt[:200])
r = c.post(f"/api/board/posts/{P_SEOUL}/comments", headers=H("a2", RA2),
           json={"body": "답글", "parent_id": d["comments"][1]["id"]})
d = r.json()
chk("답글은 위 댓글 아래 한 단계", d["comments"][1]["replies"][0]["who"] == "익명1", d["comments"])
chk("댓글 수 3", d["comment_count"] == 3, d["comment_count"])

print("(7) 금칙어·권한")
bad = open("app/data/badwords.txt", encoding="utf-8").read().splitlines()
word = next((w.strip() for w in bad if w.strip() and not w.startswith("#")), "")
r = c.post("/api/board/posts", headers=H("b", RB), json={
    "scope": "nation", "category": "free", "title": "제목", "body": f"이건 {word} 이에요"})
body = c.get(f"/api/board/posts/{r.json()['id']}", headers=H("b", RB)).json()["body"]
chk("금칙어 가림", word and word not in body and "**" in body, body)
P_B = r.json()["id"]
chk("내 글 공감 금지 400", c.post(f"/api/board/posts/{P_B}/like", headers=H("b", RB)).status_code == 400)
chk("남의 글 고치기 403", c.put(f"/api/board/posts/{P_B}", headers=H("c"), json={
    "title": "x", "body": "x"}).status_code == 403)
chk("남의 글 지우기 404", c.delete(f"/api/board/posts/{P_B}", headers=H("c")).status_code == 404)
r = c.post(f"/api/board/posts/{P_NATION}/like", headers=H("a", RA))
chk("공감", r.json() == {"liked": True, "like_count": 1}, r.text)

print("(8) 신고·차단·알림")
for k, t in [("a", RA), ("c", None)]:
    c.post("/api/board/report", headers=H(k, t), json={"kind": "post", "id": P_B, "reason": "abuse"})
chk("신고 2번까진 보임", c.get(f"/api/board/posts/{P_B}", headers=H("c")).status_code == 200)
c.post("/api/board/report", headers=H("a2", RA2), json={"kind": "post", "id": P_B, "reason": "abuse"})
chk("신고 3번 자동 숨김(남에겐 404)", c.get(f"/api/board/posts/{P_B}", headers=H("c")).status_code == 404)
chk("글쓴이 본인은 숨김 글을 봄", c.get(f"/api/board/posts/{P_B}", headers=H("b", RB)).json()["hidden"] is True)
r = c.post("/api/board/block", headers=H("a", RA), json={"kind": "post", "id": P_NATION})
chk("차단", r.status_code == 200, r.text)
items = c.get("/api/board/posts?board=nation-free", headers=H("a", RA)).json()["items"]
chk("차단한 사람 글 안 보임", not any(i["id"] == P_NATION for i in items))
c.delete("/api/board/blocks", headers=H("a"))
c.post(f"/api/board/posts/{P_NATION}/comments", headers=H("b", RB), json={"body": "반가워요"})
al = c.get("/api/board/alerts", headers=H("c")).json()
chk("글쓴이 알림함에 새 댓글", al and "새 댓글" in al[0]["text"], al)
chk("안 읽은 알림 수", c.get("/api/board/boards", headers=H("c")).json()["unread"] == 1)

print("(9) 운영자")
r = c.get("/api/admin/board/posts?status=reported", headers=H("adm")).json()
chk("신고 글 목록", any(i["id"] == P_B and i["status"] == "hidden" for i in r["items"]), r)
chk("목록엔 작성자 없음", all("author" not in i for i in r["items"]) and "부산학생" not in str(r))
r = c.get(f"/api/admin/board/posts/{P_B}", headers=H("adm")).json()
chk("글을 열면 작성자 보임", r["author"]["email"] == "b@example.com", r["author"])
chk("신고 사유", r["reasons"] == ["욕설·비하"] * 3, r["reasons"])
db = SessionLocal()
chk("작성자 확인 감사 기록", db.query(AdminAuditLog).filter(AdminAuditLog.action == "board.view",
                                                      AdminAuditLog.target_id == str(P_B)).count() == 1)
db.close()
r = c.post(f"/api/admin/board/posts/{P_B}/restore", headers=H("adm")).json()
chk("문제없음으로 되살리기", r["status"] == "ok" and r["report_count"] == 0, r["status"])
chk("되살린 글 다시 보임", c.get(f"/api/board/posts/{P_B}", headers=H("c")).status_code == 200)
r = c.delete(f"/api/admin/board/posts/{P_B}", headers=H("adm")).json()
chk("운영자 삭제", r["status"] == "deleted" and r["deleted_by"] == "운영자")
chk("운영자가 지운 글은 되살리기 가능",
    c.post(f"/api/admin/board/posts/{P_B}/restore", headers=H("adm")).json()["status"] == "ok")
detail = c.get(f"/api/admin/board/posts/{P_SEOUL}", headers=H("adm")).json()
cid = detail["comments"][0]["id"]
r = c.delete(f"/api/admin/board/comments/{cid}", headers=H("adm")).json()
chk("운영자 댓글 삭제", r["comments"][0]["status"] == "deleted")
seen = c.get(f"/api/board/posts/{P_SEOUL}", headers=H("a", RA)).json()
chk("학생 화면엔 '삭제된 댓글'", seen["comments"][0]["gone"] == "삭제된 댓글이에요.", seen["comments"][0])
chk("운영자 댓글 되살리기",
    c.post(f"/api/admin/board/comments/{cid}/restore", headers=H("adm")).json()["comments"][0]["status"] == "ok")
c.delete(f"/api/board/posts/{P_SEOUL}", headers=H("a", RA_BUSAN))
r = c.post(f"/api/admin/board/posts/{P_SEOUL}/restore", headers=H("adm"))
chk("다른 지역에서도 내 글 지우기, 작성자가 지운 글은 되살리기 거절 400", r.status_code == 400, r.text)
r = c.get("/api/admin/board/boards", headers=H("adm")).json()
chk("운영자 게시판 현황", r["nation_posts"] >= 2 and any(x["region"] == "서울" for x in r["regions"]), r)
r = c.get("/api/admin/board/posts?region=서울&status=deleted", headers=H("adm")).json()
chk("지역·지운 글로 거르기", [i["id"] for i in r["items"]] == [P_SEOUL], r["items"])

print("(10) 탈퇴")
before = c.get(f"/api/board/posts/{P_NATION}", headers=H("a", RA)).json()["comment_count"]
r = c.request("DELETE", "/api/auth/me", headers=H("b"), json={"password": "pass1234"})
chk("탈퇴", r.status_code == 200, r.text)
after = c.get(f"/api/board/posts/{P_NATION}", headers=H("a", RA)).json()
chk("탈퇴한 학생 댓글 지워지고 댓글 수 맞춤", after["comment_count"] == before - 1, (before, after["comment_count"]))
db = SessionLocal()
chk("탈퇴한 학생 글 없음", db.query(board.BoardPost).filter(board.BoardPost.user_id == ID["b"]).count() == 0)
db.close()

print("(11) 잠시 닫기")
c.put("/api/admin/board/settings", headers=H("adm"), json={"enabled": False})
r = c.get("/api/board/posts", headers=H("a"))
chk("닫으면 403 + 안내", r.status_code == 403 and "닫았어요" in r.text, r.text)
c.put("/api/admin/board/settings", headers=H("adm"), json={"enabled": True})

print("(12) 카카오 좌표→시·도(응답을 흉내 냄)")


class _Res:
    def __init__(self, docs):
        self.docs = docs

    def raise_for_status(self):
        pass

    def json(self):
        return {"documents": self.docs}


_real_get = board.requests.get
os.environ["KAKAO_REST_KEY"] = "dummy"
try:
    board.requests.get = lambda *a, **k: _Res([{"region_type": "B", "region_1depth_name": "강원특별자치도"}])
    chk("강원특별자치도 → 강원", board._kakao_region(37.88, 127.73) == "강원")
    board.requests.get = lambda *a, **k: _Res([{"region_1depth_name": "전북특별자치도"}])
    chk("전북특별자치도 → 전북", board._kakao_region(35.82, 127.15) == "전북")
    board.requests.get = lambda *a, **k: _Res([])
    chk("카카오가 빈 답 → 알 수 없음", board._kakao_region(37.0, 125.0) == "")

    def boom(*a, **k):
        raise board.requests.ConnectionError("x")
    board.requests.get = boom
    db = SessionLocal()
    chk("카카오 실패 → 가까운 학교로 어림(서울)", board.detect_region(db, 37.56, 126.97) == "서울")
    db.close()
finally:
    board.requests.get = _real_get
    os.environ.pop("KAKAO_REST_KEY", None)

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
