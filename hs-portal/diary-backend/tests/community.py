"""전국·지역 익명 게시판(2026-11-23) 검사.

전국·지역 나눔(다른 시·도는 못 봄, 학교 없는 학생은 전국만), 익명 번호, 공감·댓글·알림(끄기·차단),
신고 3번 자동 숨김, 차단, 금칙어, 도배 막기, 운영자 관리(작성자 보기·지우기·되살리기·감사 기록),
이용 범위 스위치(유료만 날짜·닫기), 탈퇴 때 지우기.
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta

TMP = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(TMP, "community.db").replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ["PUSH_OUTBOX_DIR"] = os.path.join(TMP, "push")
os.environ["PARTNER_SECRET"] = ""
sys.path.insert(0, ".")

from fastapi.testclient import TestClient                  # noqa: E402
from app.main import app                                    # noqa: E402
from app.database import SessionLocal                       # noqa: E402
from app.models import (                                    # noqa: E402
    AuditLog, CommunityPost, Role, SchoolRegion, Setting, Subscription, User,
)
from app.auth import create_access_token                    # noqa: E402
from app import community, udj                              # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


db = SessionLocal()
now = datetime.utcnow()


def mk(uid, name, school_id=None, role=Role.student, **kw):
    u = User(udj_user_id=uid, email=f"u{uid}@t.kr", name=name, role=role, school_id=school_id,
             school_name=f"학교{school_id}" if school_id else "", **kw)
    db.add(u)
    db.commit()
    db.refresh(u)
    return u, {"Authorization": f"Bearer {create_access_token(u)}"}


# 학교 7·8 = 경기, 9 = 서울(로그인 때 받아 둔 값처럼 미리 적어 둠), 10 = UDJ 에 물어봄
db.add_all([SchoolRegion(school_id=7, region="경기", fetched_at=now),
            SchoolRegion(school_id=8, region="경기", fetched_at=now),
            SchoolRegion(school_id=9, region="서울", fetched_at=now)])
db.commit()
a, A = mk(1, "경기학생A", 7)
b, B = mk(2, "경기학생B", 8)
s, S = mk(3, "서울학생", 9)
p, P = mk(4, "개인학생")                       # 학교 없음
t, T = mk(5, "선생님", 7, role=Role.teacher)
adm, ADM = mk(6, "운영자", role=Role.admin)
c4, C4 = mk(7, "신고C", 7)
c5, C5 = mk(8, "신고D", 7)

c = TestClient(app)

print("=== 0. 공개 전: 관리자가 켜기 전엔 아무도 못 씀 ===")
r = c.get("/api/community/boards", headers=A).json()
chk("처음엔 숨김", r["access"]["hidden"] is True and r["access"]["ok"] is False, r["access"])
chk("공개 전 목록 404", c.get("/api/community/posts", headers=A).status_code == 404)
chk("공개 전 글쓰기 404", c.post("/api/community/posts", headers=A, json={
    "scope": "nation", "category": "free", "title": "x", "body": "y"}).status_code == 404)
chk("학생은 공개 못 켬", c.put("/api/admin/community/settings", headers=A, json={"visible": True}).status_code == 403)
chk("선생님도 못 켬", c.put("/api/admin/community/settings", headers=T, json={"visible": True}).status_code == 403)
chk("메일 틀리면 400", c.put("/api/admin/community/settings", headers=ADM,
                           json={"preview_emails": "아무개"}).status_code == 400)
r = c.put("/api/admin/community/settings", headers=ADM, json={"preview_emails": "U2@T.KR, x@y.kr"}).json()
chk("미리 볼 학생 저장(소문자)", r["preview_emails"] == ["u2@t.kr", "x@y.kr"] and r["visible"] is False, r)
r = c.get("/api/community/boards", headers=B).json()
chk("미리 볼 학생은 씀(미리 보기 표시)", r["access"]["ok"] is True and r["access"]["preview"] is True, r["access"])
chk("다른 학생은 여전히 숨김", c.get("/api/community/boards", headers=A).json()["access"]["hidden"] is True)
r = c.put("/api/admin/community/settings", headers=ADM, json={"visible": True, "preview_emails": ""}).json()
chk("관리자가 학생에게 공개", r["visible"] is True and r["preview_emails"] == [])
chk("공개 뒤 누구나", c.get("/api/community/boards", headers=A).json()["access"]["ok"] is True)
chk("공개 바꾼 기록", db.query(AuditLog).filter(AuditLog.action == "community.settings",
                                             AuditLog.detail.like("visible=True%")).count() == 1)


print("=== 1. 게시판 목록: 지역은 학교 시·도, 학교 없으면 전국만 ===")
r = c.get("/api/community/boards", headers=A).json()
chk("경기 학생: 전국 + 우리 지역(경기)", [x["key"] for x in r["scopes"]] == ["nation", "region"]
    and r["region"] == "경기" and "경기" in r["scopes"][1]["name"], r)
chk("익명 안내에 운영자가 작성자를 볼 수 있다고 적음", "운영자" in r["notice"] and "작성자" in r["notice"])
chk("처음엔 누구나 쓸 수 있음", r["access"]["ok"] is True and r["access"]["paid_from"] == "")
r = c.get("/api/community/boards", headers=P).json()
chk("개인 학생: 전국만", [x["key"] for x in r["scopes"]] == ["nation"] and r["region"] == "" and r["region_note"])
chk("선생님은 못 씀", c.get("/api/community/boards", headers=T).status_code == 403)
chk("운영자도 학생 게시판 화면은 아님", c.get("/api/community/boards", headers=ADM).status_code == 403)

print("=== 2. 시·도 이름 맞추기 · UDJ 에 묻기 ===")
chk("서울특별시→서울", community.norm_region("서울특별시") == "서울")
chk("강원특별자치도→강원", community.norm_region("강원특별자치도") == "강원")
chk("전북특별자치도→전북", community.norm_region("전북특별자치도") == "전북")
chk("충청남도→충남", community.norm_region("충청남도") == "충남")
chk("모르는 값→빈 값", community.norm_region("해외") == "")
orig = udj.fetch_school_info
udj.fetch_school_info = lambda sid: {"id": sid, "name": "x", "region": "부산광역시"}
q, Q = mk(9, "부산학생", 10)
r = c.get("/api/community/boards", headers=Q).json()
chk("UDJ 에서 받아 부산 지역", r["region"] == "부산", r)
chk("받은 값을 적어 둠", db.get(SchoolRegion, 10).region == "부산")
udj.fetch_school_info = lambda sid: None
db.expire_all()
chk("UDJ 가 안 돼도 적어 둔 값", c.get("/api/community/boards", headers=Q).json()["region"] == "부산")
udj.fetch_school_info = orig

print("=== 3. 글쓰기 · 지역 나눔 ===")
r = c.post("/api/community/posts", headers=A, json={"scope": "region", "category": "info",
                                                    "title": "경기 정보", "body": "취업 박람회 있어요"})
chk("지역 글 쓰기", r.status_code == 200, r.text)
reg_id = r.json()["id"]
chk("글에 경기 저장", db.get(CommunityPost, reg_id).region == "경기")
nat_id = c.post("/api/community/posts", headers=A, json={"scope": "nation", "category": "free",
                                                         "title": "전국 자유", "body": "안녕 씨발 반가워"}).json()["id"]
chk("금칙어 가림", "씨발" not in db.get(CommunityPost, nat_id).body and "**" in db.get(CommunityPost, nat_id).body)
chk("개인 학생은 지역 글 못 씀", c.post("/api/community/posts", headers=P, json={
    "scope": "region", "category": "free", "title": "x", "body": "y"}).status_code == 403)
chk("빈 제목 막음", c.post("/api/community/posts", headers=A, json={
    "scope": "nation", "category": "free", "title": " ", "body": "y"}).status_code == 400)
chk("이상한 게시판 막음", c.post("/api/community/posts", headers=A, json={
    "scope": "school", "category": "free", "title": "x", "body": "y"}).status_code == 400)
items = c.get("/api/community/posts", headers=B, params={"scope": "region", "category": "info"}).json()["items"]
chk("같은 경기 다른 학교 학생은 지역 글 봄", [x["id"] for x in items] == [reg_id])
items = c.get("/api/community/posts", headers=S, params={"scope": "region", "category": "info"}).json()["items"]
chk("서울 학생은 경기 지역 글 못 봄(목록)", items == [])
chk("서울 학생은 경기 지역 글 못 엶", c.get(f"/api/community/posts/{reg_id}", headers=S).status_code == 404)
chk("개인 학생 지역 목록 막음", c.get("/api/community/posts", headers=P,
                                    params={"scope": "region", "category": "info"}).status_code == 403)
items = c.get("/api/community/posts", headers=P, params={"scope": "nation", "category": "free"}).json()["items"]
chk("전국 글은 개인 학생도 봄", [x["id"] for x in items] == [nat_id])
chk("서울 학생도 전국 글 엶", c.get(f"/api/community/posts/{nat_id}", headers=S).status_code == 200)
d = c.get(f"/api/community/posts/{nat_id}", headers=S).json()
chk("작성자 정보 없음(익명)", "author" not in d and "user_id" not in d and d["mine"] is False)
chk("게시판 이름", d["board"] == "전국 · 자유게시판", d["board"])
chk("검색", [x["id"] for x in c.get("/api/community/posts", headers=S, params={
    "scope": "nation", "category": "free", "q": "반가워"}).json()["items"]] == [nat_id])

print("=== 4. 고치기·공감 ===")
chk("남의 글 못 고침", c.put(f"/api/community/posts/{nat_id}", headers=S,
                             json={"title": "x", "body": "y"}).status_code == 403)
r = c.put(f"/api/community/posts/{nat_id}", headers=A, json={"scope": "nation", "category": "free",
                                                            "title": "전국 자유(수정)", "body": "안녕 반가워"})
chk("내 글 고침", r.status_code == 200 and r.json()["edited"] is True)
chk("내 글 공감 못 함", c.post(f"/api/community/posts/{nat_id}/like", headers=A).status_code == 400)
r = c.post(f"/api/community/posts/{nat_id}/like", headers=S).json()
chk("공감", r == {"liked": True, "like_count": 1}, r)
r = c.post(f"/api/community/posts/{nat_id}/like", headers=S).json()
chk("공감 취소", r == {"liked": False, "like_count": 0}, r)

print("=== 5. 댓글 익명 번호 · 알림 ===")
outbox = os.path.join(TMP, "push", "push.jsonl")
from app.models import PushDevice                           # noqa: E402
db.add(PushDevice(user_id=a.id, token="tok-a", platform="android"))
db.commit()
r = c.post(f"/api/community/posts/{nat_id}/comments", headers=S, json={"body": "반가워요"}).json()
r = c.post(f"/api/community/posts/{nat_id}/comments", headers=P, json={"body": "저도요"}).json()
r = c.post(f"/api/community/posts/{nat_id}/comments", headers=S, json={"body": "또 왔어요"}).json()
r = c.post(f"/api/community/posts/{nat_id}/comments", headers=A, json={"body": "고마워요"}).json()
chk("익명1·익명2·익명1·글쓴이", [x["who"] for x in r["comments"]] == ["익명1", "익명2", "익명1", "글쓴이"],
    [x["who"] for x in r["comments"]])
chk("댓글 수", r["comment_count"] == 4)
import time                                                 # noqa: E402
time.sleep(0.6)
lines = open(outbox, encoding="utf-8").read().splitlines() if os.path.exists(outbox) else []
chk("내 글 댓글 3개 → 푸시 3번(내 댓글은 안 보냄)", len(lines) == 3, len(lines))
msg = json.loads(lines[0])["message"] if lines else {}
chk("푸시 화면 주소", msg.get("data", {}).get("route") == f"/community/{nat_id}", msg)
r = c.get("/api/community/boards", headers=A).json()
chk("안 읽은 알림 3", r["unread"] == 3, r["unread"])
al = c.get("/api/community/alerts", headers=A).json()
chk("알림함", len(al) == 3 and al[0]["post_id"] == nat_id and not al[0]["read"])
c.post("/api/community/alerts/read", headers=A)
chk("읽음", c.get("/api/community/boards", headers=A).json()["unread"] == 0)
chk("알림 끄기", c.put("/api/community/settings", headers=A, json={"notify": False}).json() == {"notify": False})
c.post(f"/api/community/posts/{nat_id}/comments", headers=S, json={"body": "끈 뒤 댓글"})
chk("끄면 알림 안 쌓임", c.get("/api/community/boards", headers=A).json()["unread"] == 0)
c.put("/api/community/settings", headers=A, json={"notify": True})
cid_s = [x for x in c.get(f"/api/community/posts/{nat_id}", headers=S).json()["comments"] if x["mine"]][0]["id"]
chk("남의 댓글 못 지움", c.delete(f"/api/community/comments/{cid_s}", headers=P).status_code == 404)
r = c.delete(f"/api/community/comments/{cid_s}", headers=S).json()
chk("내 댓글 지움 → 삭제 표시", any(x["gone"] == "삭제된 댓글이에요." for x in r["comments"]))

print("=== 6. 차단 ===")
live_s = [x for x in c.get(f"/api/community/posts/{nat_id}", headers=S).json()["comments"]
          if x["mine"] and not x["gone"]][0]["id"]
r = c.post("/api/community/block", headers=A, json={"kind": "comment", "id": live_s})
chk("댓글 쓴 사람 차단", r.status_code == 200, r.text)
d = c.get(f"/api/community/posts/{nat_id}", headers=A).json()
chk("차단한 사람 댓글 안 보임", all(x["who"] != "익명1" for x in d["comments"]), [x["who"] for x in d["comments"]])
c.post(f"/api/community/posts/{nat_id}/comments", headers=S, json={"body": "차단 뒤 댓글"})
chk("차단한 사람 댓글은 알림 없음", c.get("/api/community/boards", headers=A).json()["unread"] == 0)
s_post = c.post("/api/community/posts", headers=S, json={"scope": "nation", "category": "free",
                                                         "title": "서울 글", "body": "내용"}).json()["id"]
items = c.get("/api/community/posts", headers=A, params={"scope": "nation", "category": "free"}).json()["items"]
chk("차단한 사람 글 목록에서 빠짐", s_post not in [x["id"] for x in items])
chk("차단 풀기", c.delete("/api/community/blocks", headers=A).status_code == 200
    and s_post in [x["id"] for x in c.get("/api/community/posts", headers=A,
                                          params={"scope": "nation", "category": "free"}).json()["items"]])

print("=== 7. 신고 3번 → 자동 숨김 ===")
chk("내 글 신고 못 함", c.post("/api/community/report", headers=S,
                               json={"kind": "post", "id": s_post}).status_code == 400)
r = c.post("/api/community/report", headers=A, json={"kind": "post", "id": s_post, "reason": "abuse"})
chk("신고 응답", r.json()["ok"] and "운영자" in r.json()["message"], r.text)
chk("같은 사람 두 번은 한 번으로", "이미" in c.post("/api/community/report", headers=A,
                                               json={"kind": "post", "id": s_post}).json()["message"])
for h in (B, C4):
    c.post("/api/community/report", headers=h, json={"kind": "post", "id": s_post, "reason": "abuse"})
db.expire_all()
chk("신고 3번 숨김", db.get(CommunityPost, s_post).hidden is True and db.get(CommunityPost, s_post).report_count == 3)
items = c.get("/api/community/posts", headers=P, params={"scope": "nation", "category": "free"}).json()["items"]
chk("다른 학생에겐 안 보임", s_post not in [x["id"] for x in items])
items = c.get("/api/community/posts", headers=S, params={"scope": "nation", "category": "free"}).json()["items"]
chk("쓴 사람에겐 숨김 표시로 보임", any(x["id"] == s_post and x["hidden"] for x in items))

print("=== 8. 운영자 관리 ===")
chk("학생은 관리 못 함", c.get("/api/admin/community/boards", headers=A).status_code == 403)
r = c.get("/api/admin/community/boards", headers=ADM).json()
chk("확인할 신고 1", r["pending"] == 1, r["pending"])
chk("시·도 17개", len(r["regions"]) == 17 and any(x["region"] == "경기" and x["posts"] == 1 for x in r["regions"]))
r = c.get("/api/admin/community/posts", headers=ADM, params={"status": "reported"}).json()
chk("신고된 글만", [x["id"] for x in r["items"]] == [s_post])
chk("목록엔 작성자 없음(열 때만, 2026-11-26)", r["items"][0]["author"] is None, r["items"][0].get("author"))
r = c.get("/api/admin/community/posts", headers=ADM, params={"region": "경기"}).json()
chk("지역으로 거름", [x["id"] for x in r["items"]] == [reg_id])
r = c.get(f"/api/admin/community/posts/{s_post}", headers=ADM).json()
chk("신고 이유", r["reasons"] == ["욕설·비하"] * 3 and r["status"] == "hidden")
chk("글을 열면 작성자 이름·학교", r["author"]["name"] == "서울학생" and r["author"]["school"] == "학교9", r.get("author"))
chk("작성자 확인은 감사 기록", db.query(AuditLog).filter(AuditLog.action == "community.view").count() >= 1)
r = c.post(f"/api/admin/community/posts/{s_post}/restore", headers=ADM).json()
chk("문제없음 → 되살림·신고 비움", r["status"] == "ok" and r["report_count"] == 0)
chk("되살린 글 다시 보임", s_post in [x["id"] for x in c.get("/api/community/posts", headers=P, params={
    "scope": "nation", "category": "free"}).json()["items"]])
r = c.delete(f"/api/admin/community/posts/{s_post}", headers=ADM).json()
chk("운영자 지움", r["status"] == "deleted" and r["deleted_by"] == "운영자")
chk("지운 글 학생에겐 404", c.get(f"/api/community/posts/{s_post}", headers=S).status_code == 404)
chk("지운 글 목록", [x["id"] for x in c.get("/api/admin/community/posts", headers=ADM,
                                            params={"status": "deleted"}).json()["items"]] == [s_post])
cm = c.get(f"/api/admin/community/posts/{nat_id}", headers=ADM).json()["comments"]
chk("댓글 작성자도 보임", cm[0]["author"]["name"] == "서울학생" and cm[1]["author"]["school"] == "개인")
r = c.delete(f"/api/admin/community/comments/{cm[1]['id']}", headers=ADM).json()
chk("댓글 지움", r["comments"][1]["status"] == "deleted")
r = c.post(f"/api/admin/community/comments/{cm[1]['id']}/restore", headers=ADM).json()
chk("댓글 되살림", r["comments"][1]["status"] == "ok")
# 작성자가 직접 지운 글은 운영자가 되살리지 못한다(2026-11-26)
own_del = c.post("/api/community/posts", headers=A, json={"scope": "nation", "category": "free",
                                                          "title": "지울 글", "body": "내가 지울 글"}).json()["id"]
c.delete(f"/api/community/posts/{own_del}", headers=A)
r = c.post(f"/api/admin/community/posts/{own_del}/restore", headers=ADM)
chk("작성자가 지운 글은 되살리기 400", r.status_code == 400, r.text[:120])
# 댓글 신고 3번 → 숨김, 글 댓글 수 줄어듦
before = c.get(f"/api/community/posts/{nat_id}", headers=P).json()["comment_count"]
for h in (B, C4, C5):
    c.post("/api/community/report", headers=h, json={"kind": "comment", "id": cm[1]["id"], "reason": "privacy"})
after = c.get(f"/api/community/posts/{nat_id}", headers=B).json()
chk("댓글 신고 3번 숨김", any(x["gone"] == "신고로 숨겨진 댓글이에요." for x in after["comments"])
    and after["comment_count"] == before - 1, (before, after["comment_count"]))
chk("쓴 사람에겐 댓글이 보임", any(x["mine"] and x["hidden"] and x["body"]
                                for x in c.get(f"/api/community/posts/{nat_id}", headers=P).json()["comments"]))
chk("신고된 댓글 → 확인할 신고", c.get("/api/admin/community/boards", headers=ADM).json()["pending"] == 1)

print("=== 9. 도배 막기 ===")
for i in range(8):
    c.post("/api/community/posts", headers=B, json={"scope": "nation", "category": "info",
                                                    "title": f"글{i}", "body": "x"})
codes = [c.post("/api/community/posts", headers=B, json={"scope": "nation", "category": "info",
                                                         "title": f"더{i}", "body": "x"}).status_code
         for i in range(3)]
chk("1시간 10개까지", codes == [200, 200, 429], codes)

print("=== 10. 이용 범위 스위치 ===")
chk("학생은 설정 못 바꿈", c.put("/api/admin/community/settings", headers=A,
                                json={"enabled": True, "paid_from": ""}).status_code == 403)
chk("날짜 틀리면 400", c.put("/api/admin/community/settings", headers=ADM,
                            json={"enabled": True, "paid_from": "내년"}).status_code == 400)
future = (datetime.utcnow() + timedelta(days=365)).date().isoformat()
r = c.put("/api/admin/community/settings", headers=ADM, json={"enabled": True, "paid_from": future}).json()
chk("1년 뒤부터 유료만 → 지금은 누구나", r["paid_from"] == future and r["paid_only_now"] is False)
chk("학생 화면에 날짜 안내", c.get("/api/community/boards", headers=P).json()["access"]["paid_from"] == future)
chk("무료 학생 지금은 씀", c.get("/api/community/posts", headers=P, params={"scope": "nation"}).status_code == 200)
today = (datetime.utcnow() + timedelta(hours=9)).date().isoformat()
c.put("/api/admin/community/settings", headers=ADM, json={"enabled": True, "paid_from": today})
r = c.get("/api/community/boards", headers=P).json()
chk("오늘부터 유료만 → 무료 학생 막힘(이유 안내)", r["access"]["ok"] is False and "이용권" in r["access"]["reason"]
    and r["scopes"][0]["key"] == "nation")
chk("목록 402", c.get("/api/community/posts", headers=P, params={"scope": "nation"}).status_code == 402)
chk("알림함·알림 끄기는 됨", c.get("/api/community/alerts", headers=P).status_code == 200
    and c.put("/api/community/settings", headers=P, json={"notify": True}).status_code == 200)
db.add(Subscription(user_id=p.id, expires_at=datetime.utcnow() + timedelta(days=30)))
db.commit()
chk("개인 이용권 생기면 씀", c.get("/api/community/posts", headers=P, params={"scope": "nation"}).status_code == 200)
pt = db.get(User, b.id)
pt.free_trial_start_at, pt.free_trial_end_at = datetime.utcnow(), datetime.utcnow() + timedelta(days=10)
db.commit()
chk("무료 체험 중이면 씀", c.get("/api/community/posts", headers=B, params={"scope": "nation"}).status_code == 200)
chk("체험 끝·이용권 없는 학생 막힘", c.get("/api/community/posts", headers=S, params={"scope": "nation"}).status_code == 402)
c.put("/api/admin/community/settings", headers=ADM, json={"enabled": False, "paid_from": ""})
chk("게시판 닫기 → 403·안내", c.get("/api/community/posts", headers=A, params={"scope": "nation"}).status_code == 403
    and "닫" in c.get("/api/community/boards", headers=A).json()["access"]["reason"])
c.put("/api/admin/community/settings", headers=ADM, json={"enabled": True, "paid_from": ""})
chk("다시 누구나", c.get("/api/community/posts", headers=S, params={"scope": "nation"}).status_code == 200)
chk("설정 바꾼 기록", db.query(AuditLog).filter(AuditLog.action == "community.settings").count() >= 4)

print("=== 11. 탈퇴 때 지우기 ===")
community.purge_user(db, s.id)
db.commit()
db.expire_all()
chk("서울 학생 글 사라짐", db.get(CommunityPost, s_post) is None)
d = c.get(f"/api/community/posts/{nat_id}", headers=A).json()
chk("서울 학생 댓글 사라지고 댓글 수 다시 셈", all(x["who"] != "익명1" for x in d["comments"])
    and d["comment_count"] == len([x for x in d["comments"] if not x["gone"]]), d["comment_count"])

print("=== 12. 에브리타임식 개편: 게시판 여러 개·홈·모아 보기·스크랩·대댓글·댓글 공감 ===")
from app.models import CommunityAlert                                       # noqa: E402
r = c.get("/api/community/boards", headers=A).json()
chk("전국 게시판 4개 + 경기 4개", [len(g["boards"]) for g in r["groups"]] == [4, 4]
    and r["groups"][1]["boards"][3]["name"] == "경기 정보·행사"
    and r["groups"][1]["boards"][1]["name"] == "경기 자격증·공부", r["groups"])
chk("개인 학생은 전국 묶음만", len(c.get("/api/community/boards", headers=P).json()["groups"]) == 1)
r = c.post("/api/community/posts", headers=A, json={"scope": "nation", "category": "cert",
                                                    "title": "전기기능사 기출", "body": "이 문제 어려워요"})
chk("자격증 게시판 글", r.status_code == 200, r.text)
cert_id = r.json()["id"]
r = c.post("/api/community/posts", headers=A, json={
    "scope": "region", "category": "cert", "title": "시험장 위치", "body": "경기 시험장 어디예요"})
chk("지역 자격증 게시판 글", r.status_code == 200, r.text)
reg_cert_id = r.json()["id"]
chk("지역엔 고민 상담 없음", c.post("/api/community/posts", headers=A, json={
    "scope": "region", "category": "worry", "title": "x", "body": "y"}).status_code == 400)
d = c.get("/api/community/posts", headers=B, params={"board": "nation-cert"}).json()
chk("게시판 키로 목록·이름", [x["id"] for x in d["items"]] == [cert_id] and d["board"]["name"] == "자격증·공부"
    and d["board"]["writable"] is True, d["board"])
chk("목록에 게시판 이름", d["items"][0]["board_short"] == "자격증·공부")
chk("이상한 키 400", c.get("/api/community/posts", headers=B, params={"board": "x-y"}).status_code == 400)
chk("개인 학생 지역 키 403", c.get("/api/community/posts", headers=P, params={"board": "region-free"}).status_code == 403)
h = c.get("/api/community/home", headers=B).json()
chk("홈: 게시판 8개 최근 글", len(h["boards"]) == 8
    and next(x for x in h["boards"] if x["key"] == "nation-cert")["items"][0]["id"] == cert_id)
chk("홈: 개인 학생은 전국 4개만", len(c.get("/api/community/home", headers=P).json()["boards"]) == 4)
chk("고민 상담 게시판 없음", c.get("/api/community/posts", headers=B, params={"board": "nation-worry"}).status_code == 400)
chk("지역 진로·취업 글 목록", c.get("/api/community/posts", headers=A, params={"board": "region-career"}).status_code == 200)
db.expire_all()
cp = db.get(CommunityPost, cert_id)
cp.like_count = 10
db.commit()
chk("HOT 게시판", cert_id in [x["id"] for x in c.get("/api/community/posts", headers=B, params={"board": "hot"}).json()["items"]])
chk("홈 HOT", cert_id in [x["id"] for x in c.get("/api/community/home", headers=B).json()["hot"]])
chk("실시간 인기", c.get("/api/community/home", headers=B).json()["live"][0]["id"] == cert_id)
best = c.get("/api/community/posts", headers=B, params={"board": "best"}).json()
chk("BEST 공감 많은 순", best["items"][0]["id"] == cert_id and best["board"]["writable"] is False)
chk("내가 쓴 글", cert_id in [x["id"] for x in c.get("/api/community/posts", headers=A, params={"board": "mine"}).json()["items"]]
    and cert_id not in [x["id"] for x in c.get("/api/community/posts", headers=B, params={"board": "mine"}).json()["items"]])
chk("전체 검색", [x["id"] for x in c.get("/api/community/posts", headers=B, params={"board": "all", "q": "기출"}).json()["items"]] == [cert_id])
r = c.post(f"/api/community/posts/{cert_id}/scrap", headers=B).json()
chk("스크랩", r == {"scrapped": True, "scrap_count": 1}, r)
chk("스크랩 목록", [x["id"] for x in c.get("/api/community/posts", headers=B, params={"board": "scrap"}).json()["items"]] == [cert_id])
chk("글에 스크랩 표시", c.get(f"/api/community/posts/{cert_id}", headers=B).json()["scrapped"] is True)
chk("스크랩 풀기", c.post(f"/api/community/posts/{cert_id}/scrap", headers=B).json()["scrapped"] is False)
c.post(f"/api/community/posts/{cert_id}/scrap", headers=B)
db.query(CommunityAlert).delete()
db.commit()
d = c.post(f"/api/community/posts/{cert_id}/comments", headers=B, json={"body": "답이 3번 아닌가요"}).json()
top = d["comments"][0]["id"]
d = c.post(f"/api/community/posts/{cert_id}/comments", headers=C4, json={"body": "저도 3번", "parent_id": top}).json()
chk("답글은 댓글 아래", len(d["comments"]) == 1 and d["comments"][0]["replies"][0]["who"] == "익명2", d["comments"])
chk("댓글 수에 답글 포함", d["comment_count"] == 2)
reply = d["comments"][0]["replies"][0]["id"]
d = c.post(f"/api/community/posts/{cert_id}/comments", headers=A, json={"body": "고마워요", "parent_id": reply}).json()
chk("답글의 답글은 같은 묶음", len(d["comments"]) == 1 and [x["who"] for x in d["comments"][0]["replies"]] == ["익명2", "글쓴이"])
db.expire_all()
texts_b = [x.text for x in db.query(CommunityAlert).filter(CommunityAlert.user_id == b.id).all()]
texts_a = [x.text for x in db.query(CommunityAlert).filter(CommunityAlert.user_id == a.id).all()]
chk("댓글 쓴 사람에게 답글 알림", len(texts_b) == 2 and all("내 댓글" in t for t in texts_b), texts_b)
chk("글쓴이는 댓글·답글 알림(자기 답글은 빼고)", len(texts_a) == 2 and all("내 글" in t for t in texts_a), texts_a)
chk("다른 글 댓글엔 답글 못 닮", c.post(f"/api/community/posts/{nat_id}/comments", headers=B,
                                       json={"body": "x", "parent_id": top}).status_code == 400)
chk("댓글 단 글", cert_id in [x["id"] for x in c.get("/api/community/posts", headers=C4, params={"board": "commented"}).json()["items"]])
chk("내 댓글 공감 못 함", c.post(f"/api/community/comments/{top}/like", headers=B).status_code == 400)
r = c.post(f"/api/community/comments/{top}/like", headers=A).json()
chk("댓글 공감", r == {"liked": True, "like_count": 1}, r)
d = c.get(f"/api/community/posts/{cert_id}", headers=A).json()
chk("댓글 공감 표시", d["comments"][0]["liked"] is True and d["comments"][0]["like_count"] == 1)
c.post("/api/community/block", headers=A, json={"kind": "comment", "id": reply})
d = c.get(f"/api/community/posts/{cert_id}", headers=A).json()
chk("차단한 사람 답글 빠짐", [x["who"] for x in d["comments"][0]["replies"]] == ["글쓴이"], d["comments"])
c.delete("/api/community/blocks", headers=A)
c.delete(f"/api/community/comments/{top}", headers=B)
d = c.get(f"/api/community/posts/{cert_id}", headers=A).json()
chk("지운 댓글 아래 답글 남음", bool(d["comments"][0]["gone"]) and len(d["comments"][0]["replies"]) == 2, d["comments"])
adm_c = c.get(f"/api/admin/community/posts/{cert_id}", headers=ADM).json()["comments"]
chk("운영자: 답글 표시", adm_c[1]["parent_id"] == top)
community.purge_user(db, b.id)
db.commit()
db.expire_all()
chk("탈퇴 → 스크랩 수 다시 셈", db.get(CommunityPost, cert_id).scrap_count == 0)
d = c.get(f"/api/community/posts/{cert_id}", headers=A).json()
chk("탈퇴 → 위 댓글 없어도 답글은 보임", sum(len(x["replies"]) for x in d["comments"]) + len(d["comments"]) >= 2, d["comments"])

print("=== 13. 말머리·조회수·기간별 인기 글 ===")
r = c.post("/api/community/posts", headers=A, json={"scope": "nation", "category": "career", "tag": "question",
                                                    "title": "현장실습 질문", "body": "면접 복장?"})
q_id = r.json()["id"]
c.post("/api/community/posts", headers=A, json={"scope": "nation", "category": "career", "tag": "엉뚱",
                                                "title": "말머리 이상", "body": "x"})
d = c.get("/api/community/posts", headers=S, params={"board": "nation-career", "tag": "question"}).json()
chk("말머리로 거르기", [x["id"] for x in d["items"]] == [q_id] and d["items"][0]["tag_name"] == "질문", d["items"])
chk("모르는 말머리는 빈 값", any(x["tag"] == "" for x in c.get("/api/community/posts", headers=S,
                                                               params={"board": "nation-career"}).json()["items"]))
chk("말머리 목록", [x["name"] for x in c.get("/api/community/boards", headers=S).json()["tags"]] == ["질문", "정보", "후기", "일상"])
r = c.put(f"/api/community/posts/{q_id}", headers=A, json={"title": "현장실습 질문", "body": "면접 복장?", "tag": "review"})
chk("고칠 때 말머리 바꿈", r.json()["tag"] == "review")
c.get(f"/api/community/posts/{q_id}", headers=A)
chk("글쓴이가 보면 조회수 안 셈", c.get(f"/api/community/posts/{q_id}", headers=A).json()["view_count"] == 0)
c.get(f"/api/community/posts/{q_id}", headers=S)
c.get(f"/api/community/posts/{q_id}", headers=S)
chk("한 사람은 한 번만", c.get(f"/api/community/posts/{q_id}", headers=S).json()["view_count"] == 1)
chk("다른 사람이 보면 +1", c.get(f"/api/community/posts/{q_id}", headers=P).json()["view_count"] == 2)
chk("댓글 달아도 조회수 그대로", c.post(f"/api/community/posts/{q_id}/comments", headers=C4,
                                       json={"body": "정장이요"}).json()["view_count"] == 2)
r = c.get("/api/community/ranking", headers=S, params={"period": "live"}).json()
chk("실시간 순위", r["period"] == "live" and len(r["items"]) >= 1 and q_id in [x["id"] for x in r["items"]], r)
db.expire_all()
old = db.get(CommunityPost, q_id)
old.created_at = datetime.utcnow() - timedelta(days=3)
db.commit()
chk("3일 전 글은 실시간·일간엔 없음", q_id not in [x["id"] for x in c.get("/api/community/ranking", headers=S,
                                                                      params={"period": "day"}).json()["items"]])
chk("주간엔 있음", q_id in [x["id"] for x in c.get("/api/community/ranking", headers=S,
                                                   params={"period": "week"}).json()["items"]])
chk("모르는 기간은 실시간", c.get("/api/community/ranking", headers=S, params={"period": "x"}).json()["period"] == "live")
chk("전체 글(낱말 없이)", c.get("/api/community/posts", headers=S, params={"board": "all"}).json()["total"] >= 3)

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
