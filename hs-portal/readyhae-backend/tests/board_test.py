"""우리 기수 게시판 + 학과별 자격증·취업처(2026-11-22).

확인할 것
· 같은 학교·같은 기수만 보임(다른 기수·다른 학교 X), 우리 과 게시판은 같은 학과만. 공개 전엔 아무도 못 씀
· 학생 화면은 익명(이름·회원 번호 없음), 댓글 번호 글쓴이·익명1·익명2(다시 달면 같은 번호)
· 금칙어 가림, 공감(내 글 X), 신고 3번 → 자동 숨김(작성자만 보임), 차단
· 내 글에 댓글 → 알림함·푸시, 알림 끄면 안 옴, 차단한 사람 댓글은 안 옴
· 선생님: 작성자 이름 보임, 학과 담당 선생님도 모든 게시판 관리, 지우기·되살리기, 다른 학교 X
· 이용권 없는 학교 학생은 막힘, 탈퇴하면 글·댓글 지워짐
· 자격증·취업처: 학교가 고치면 학생 화면에 반영, 되돌리기, 학과 담당 선생님은 그 학과만
실행: readyhae-backend 에서  python tests/board_test.py
"""
import os
import sys
import tempfile
from datetime import date, timedelta

DB = os.path.join(tempfile.gettempdir(), "readyhae_board_test.db")
if os.path.exists(DB):
    os.remove(DB)
os.environ["DATABASE_URL"] = ""
os.environ["READYHAE_DB_FILE"] = DB
os.environ["SECRET_KEY"] = "test"
os.environ.pop("PUSH_OUTBOX_DIR", None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402

from app import push, routes_board  # noqa: E402
from app.auth import create_access_token  # noqa: E402
from app.crypto import lookup_hash  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import BoardComment, BoardPost, ContentSet, Major, Member, School  # noqa: E402
from app.routes_auth import purge_student  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


PUSHED = []
push.send_to_members_later = lambda ids, title, body, data: PUSHED.append((list(ids), title, body, data))
routes_board.push = push

c = TestClient(app)
db = SessionLocal()
today = date.today()
open_period = dict(period_start=today - timedelta(days=30), period_end=today + timedelta(days=300))
s1 = School(name="가상공고", code_prefix="GSA", basic={}, disclosure={}, edits={}, **open_period)
s2 = School(name="다른공고", code_prefix="GSB", basic={}, disclosure={}, edits={}, **open_period)
s3 = School(name="이용권없는고", code_prefix="GSC", basic={}, disclosure={}, edits={})
db.add_all([s1, s2, s3]); db.commit()
if not db.get(ContentSet, "mech"):
    db.add(ContentSet(key="mech", name="기계", words=[[]], terms=[[]],
                      certs={"craft": ["용접기능사"], "industrial": [], "engineer": []},
                      jobs={"big": {"jobs": ["생산직"], "where": "대기업", "prep": "기능사"}}))
    db.commit()
BASE_CRAFT = db.get(ContentSet, "mech").certs["craft"]   # 서버가 처음 켤 때 채운 계열 내용
mech = Major(school_id=s1.id, name="기계과", content_key="mech", order=0)
elec = Major(school_id=s1.id, name="전기과", content_key="", order=1)
other = Major(school_id=s2.id, name="기계과", content_key="mech", order=0)
m3 = Major(school_id=s3.id, name="기계과", content_key="mech", order=0)
db.add_all([mech, elec, other, m3]); db.commit()

N = [0]


def mem(name, role, school, major=None, year=2027, chief=False, scope=None):
    N[0] += 1
    email = f"u{N[0]}@t.kr"
    x = Member(udj_user_id=1000 + N[0], email=email, email_hash=lookup_hash(email), name=name, phone="01000000000",
               role=role, school_id=school.id, major_id=major.id if major else None,
               entry_year=year if role == "student" else None, is_chief=chief,
               scope_major_id=scope.id if scope else None)
    db.add(x); db.commit()
    return x


A = mem("김가나", "student", s1, mech)          # 2027 기계
B = mem("이다라", "student", s1, mech)          # 2027 기계
C = mem("박마바", "student", s1, elec)          # 2027 전기
D = mem("최사아", "student", s1, mech, 2026)    # 2026 기계
E = mem("정자차", "student", s2, other)         # 다른 학교 2027
F = mem("한카타", "student", s3, m3)            # 이용권 없는 학교
G = mem("오파하", "student", s1, mech)          # 2027 기계(신고용)
T = mem("담임쌤", "teacher", s1, chief=True)
T2 = mem("전기쌤", "teacher", s1, scope=elec)   # 전기과 담당
TX = mem("남의쌤", "teacher", s2, chief=True)


def H(x):
    return {"Authorization": f"Bearer {create_access_token(x)}"}


def names_in(obj, *names):
    s = str(obj)
    return [n for n in names if n in s]


SUP = Member(udj_user_id=9999, email="sup@t.kr", email_hash=lookup_hash("sup@t.kr"), name="운영자", phone="01000000000",
             role="super")
db.add(SUP); db.commit()

print("\n[공개 전: 최종관리자가 켜기 전엔 학생·선생님 모두 못 씀]")
chk("공개 전 학생 404", c.get("/api/community/boards", headers=H(A)).status_code == 404)
chk("공개 전 선생님 관리 404", c.get("/api/school/community/boards", headers=H(T)).status_code == 404)
chk("내 정보에 board_open=false", c.get("/api/auth/me", headers=H(A)).json()["board_open"] is False)
chk("선생님은 공개 못 켬", c.put("/api/super/community/launch", headers=H(T), json={"visible": True}).status_code == 403)
r = c.put("/api/super/community/launch", headers=H(SUP), json={"preview_emails": f"{A.email.upper()}, x@y.kr"}).json()
chk("미리 볼 사람 저장", r["preview_emails"] == [A.email, "x@y.kr"] and r["visible"] is False, r)
r = c.get("/api/community/boards", headers=H(A))
chk("미리 볼 학생은 씀(미리 보기 표시)", r.status_code == 200 and r.json()["preview"] is True, r.text)
chk("다른 학생은 아직 404", c.get("/api/community/boards", headers=H(B)).status_code == 404)
chk("메일 틀리면 400", c.put("/api/super/community/launch", headers=H(SUP), json={"preview_emails": "아무개"}).status_code == 400)
r = c.put("/api/super/community/launch", headers=H(SUP), json={"visible": True, "preview_emails": ""}).json()
chk("최종관리자가 학생에게 공개", r["visible"] is True and r["preview_emails"] == [])
chk("공개 뒤 board_open=true", c.get("/api/auth/me", headers=H(B)).json()["board_open"] is True)

print("\n[게시판 열기]")
r = c.get("/api/community/boards", headers=H(A)).json()
chk("기수 = 2027년 입학", r["cohort"] == "2027년 입학", r)
chk("게시판 묶음 둘(기수 전체·우리 과)", [x["key"] for x in r["groups"]] == ["cohort", "major"], r["groups"])
chk("익명 안내 문구(선생님은 작성자를 볼 수 있음)", "선생님" in r["notice"])
chk("이용권 없는 학교 학생은 막힘", c.get("/api/community/boards", headers=H(F)).status_code == 403)
chk("선생님은 학생 게시판 API 못 씀", c.get("/api/community/boards", headers=H(T)).status_code == 403)

print("\n[글쓰기·보이는 범위]")
r = c.post("/api/community/posts", headers=H(A), json={"scope": "cohort", "category": "free", "title": "안녕 씨발 반가워", "body": "27기 모여라"})
chk("기수 전체 자유글 쓰기", r.status_code == 200, r.text)
p1 = r.json()["id"]
r = c.post("/api/community/posts", headers=H(A), json={"scope": "major", "category": "info", "title": "실습복 정보", "body": "기계과만"})
p2 = r.json()["id"]
d = c.get(f"/api/community/posts/{p1}", headers=H(B)).json()
chk("금칙어 가림", "씨발" not in d["title"] and "*" in d["title"], d["title"])
chk("학생 화면에 이름 없음", not names_in(d, "김가나") and "member_id" not in d, names_in(d, "김가나"))
chk("같은 기수 다른 과(전기)도 기수 전체 글 봄", c.get(f"/api/community/posts/{p1}", headers=H(C)).status_code == 200)
chk("다른 기수(2026)는 못 봄", c.get(f"/api/community/posts/{p1}", headers=H(D)).status_code == 404)
chk("다른 학교는 같은 기수라도 못 봄(같은 학교 안)", c.get(f"/api/community/posts/{p1}", headers=H(E)).status_code == 404)
chk("다른 학교는 우리 과 글 못 봄", c.get(f"/api/community/posts/{p2}", headers=H(E)).status_code == 404)
chk("우리 과 글: 같은 과는 봄", c.get(f"/api/community/posts/{p2}", headers=H(B)).status_code == 200)
chk("우리 과 글: 다른 과는 못 봄", c.get(f"/api/community/posts/{p2}", headers=H(C)).status_code == 404)
lst = c.get("/api/community/posts", headers=H(C), params={"scope": "major", "category": "info"}).json()
chk("전기과 우리 과 목록엔 기계과 글 없음", all(x["id"] != p2 for x in lst["items"]))
lst = c.get("/api/community/posts", headers=H(D), params={"scope": "cohort", "category": "free"}).json()
chk("2026 기수 목록엔 2027 글 없음", lst["total"] == 0)

print("\n[댓글 번호·알림]")
c.post(f"/api/community/posts/{p1}/comments", headers=H(B), json={"body": "반가워"})
c.post(f"/api/community/posts/{p1}/comments", headers=H(C), json={"body": "나도"})
c.post(f"/api/community/posts/{p1}/comments", headers=H(A), json={"body": "고마워"})
d = c.post(f"/api/community/posts/{p1}/comments", headers=H(B), json={"body": "또 왔어"}).json()
who = [x["who"] for x in d["comments"]]
chk("댓글 번호 익명1·익명2·글쓴이·익명1", who == ["익명1", "익명2", "글쓴이", "익명1"], who)
chk("댓글 수 4", d["comment_count"] == 4, d["comment_count"])
al = c.get("/api/community/alerts", headers=H(A)).json()
chk("글쓴이 알림함 3개(내 댓글 제외)", len(al) == 3, len(al))
chk("푸시 3번(글쓴이에게)", len(PUSHED) == 3 and all(x[0] == [A.id] for x in PUSHED), PUSHED)
chk("푸시 누르면 그 글로", PUSHED[0][3]["route"] == f"/community/{p1}")
chk("안 읽은 알림 수", c.get("/api/community/boards", headers=H(A)).json()["unread"] == 3)
c.post("/api/community/alerts/read", headers=H(A))
chk("읽음 처리", c.get("/api/community/boards", headers=H(A)).json()["unread"] == 0)
c.put("/api/community/settings", headers=H(A), json={"notify": False})
PUSHED.clear()
c.post(f"/api/community/posts/{p1}/comments", headers=H(C), json={"body": "알림 꺼짐 확인"})
chk("알림 끄면 푸시·알림함 없음", not PUSHED and len(c.get("/api/community/alerts", headers=H(A)).json()) == 3)
c.put("/api/community/settings", headers=H(A), json={"notify": True})

print("\n[공감·신고·차단]")
chk("내 글엔 공감 못 함", c.post(f"/api/community/posts/{p1}/like", headers=H(A)).status_code == 400)
r = c.post(f"/api/community/posts/{p1}/like", headers=H(B)).json()
chk("공감", r["liked"] and r["like_count"] == 1)
r = c.post(f"/api/community/posts/{p1}/like", headers=H(B)).json()
chk("공감 취소", not r["liked"] and r["like_count"] == 0)
bad = c.post("/api/community/posts", headers=H(G), json={"scope": "cohort", "category": "free", "title": "나쁜 글", "body": "괴롭힘"}).json()["id"]
for who_ in (A, B):
    c.post("/api/community/report", headers=H(who_), json={"kind": "post", "id": bad, "reason": "bully"})
chk("신고 2번이면 아직 보임", c.get(f"/api/community/posts/{bad}", headers=H(C)).status_code == 200)
r = c.post("/api/community/report", headers=H(A), json={"kind": "post", "id": bad, "reason": "bully"}).json()
chk("같은 사람 두 번 신고는 안 셈", "이미" in r["message"])
c.post("/api/community/report", headers=H(C), json={"kind": "post", "id": bad, "reason": "abuse"})
chk("신고 3번 → 자동 숨김(남은 못 봄)", c.get(f"/api/community/posts/{bad}", headers=H(B)).status_code == 404)
chk("작성자는 숨김 표시로 봄", c.get(f"/api/community/posts/{bad}", headers=H(G)).json()["hidden"] is True)
chk("내 글 신고 못 함", c.post("/api/community/report", headers=H(A), json={"kind": "post", "id": p1}).status_code == 400)
g2 = c.post("/api/community/posts", headers=H(G), json={"scope": "cohort", "category": "free", "title": "두 번째", "body": "글"}).json()["id"]
c.post(f"/api/community/posts/{p1}/comments", headers=H(G), json={"body": "차단될 댓글"})
PUSHED.clear()
r = c.post("/api/community/block", headers=H(A), json={"kind": "post", "id": g2})
chk("차단", r.status_code == 200, r.text)
lst = c.get("/api/community/posts", headers=H(A), params={"scope": "cohort", "category": "free"}).json()
chk("차단한 사람 글이 목록에서 사라짐", all(x["id"] != g2 for x in lst["items"]))
d = c.get(f"/api/community/posts/{p1}", headers=H(A)).json()
chk("차단한 사람 댓글도 사라짐", all(x["body"] != "차단될 댓글" for x in d["comments"]))
c.post(f"/api/community/posts/{p1}/comments", headers=H(G), json={"body": "차단 뒤 댓글"})
chk("차단한 사람 댓글은 알림 안 옴", not PUSHED)
chk("차단 풀기", c.delete("/api/community/blocks", headers=H(A)).status_code == 200
    and c.get("/api/community/boards", headers=H(A)).json()["blocked"] == 0)

print("\n[선생님 관리]")
b = c.get("/api/school/community/boards", headers=H(T)).json()
chk("기수 목록(2027·2026)", [y["entry_year"] for y in b["years"]] == [2027, 2026], b["years"])
chk("확인할 신고 1건", b["pending"] == 1, b["pending"])
lst = c.get("/api/school/community/posts", headers=H(T), params={"entry_year": 2027}).json()
chk("선생님 목록에 작성자 이름 보임", any(x["author"]["name"] == "김가나" for x in lst["items"]))
lst = c.get("/api/school/community/posts", headers=H(T2), params={"status": "reported"}).json()
chk("전기과 담당 선생님도 기계과 학생 신고 글 봄", [x["id"] for x in lst["items"]] == [bad], lst["items"])
d = c.get(f"/api/school/community/posts/{bad}", headers=H(T2)).json()
chk("신고 사유 보임", "따돌림·괴롭힘" in d["reasons"] and d["status"] == "hidden", d)
chk("다른 학교 선생님은 못 봄", c.get(f"/api/school/community/posts/{bad}", headers=H(TX)).status_code == 404)
d = c.post(f"/api/school/community/posts/{bad}/restore", headers=H(T)).json()
chk("문제없음 → 되살림·신고 비움", d["status"] == "ok" and d["report_count"] == 0)
chk("되살린 글 학생이 다시 봄", c.get(f"/api/community/posts/{bad}", headers=H(B)).status_code == 200)
d = c.delete(f"/api/school/community/posts/{bad}", headers=H(T2)).json()
chk("선생님 삭제", d["status"] == "deleted" and "전기쌤" in d["deleted_by"])
chk("지운 글 학생 못 봄", c.get(f"/api/community/posts/{bad}", headers=H(G)).status_code == 404)
cid = c.get(f"/api/school/community/posts/{p1}", headers=H(T)).json()["comments"][0]["id"]
d = c.delete(f"/api/school/community/comments/{cid}", headers=H(T)).json()
sd = c.get(f"/api/community/posts/{p1}", headers=H(B)).json()
chk("선생님이 지운 댓글 → '삭제된 댓글이에요.'", sd["comments"][0]["gone"] == "삭제된 댓글이에요." and sd["comments"][0]["body"] == "")
chk("학생은 선생님 API 못 씀", c.get("/api/school/community/boards", headers=H(A)).status_code == 403)

print("\n[같은 학교 안: 다른 학교 학생·선생님은 못 봄, 최종관리자는 모두 봄]")
chk("다른 학교 학생은 댓글 못 닮", c.post(f"/api/community/posts/{p1}/comments", headers=H(E), json={"body": "x"}).status_code == 404)
chk("다른 학교 목록엔 안 나옴", all(x["id"] != p1 for x in c.get("/api/community/posts", headers=H(E), params={"board": "all"}).json()["items"]))
chk("다른 학교 선생님은 못 봄", c.get(f"/api/school/community/posts/{p1}", headers=H(TX)).status_code == 404)
d = c.get(f"/api/super/community/posts/{p1}", headers=H(SUP)).json()
chk("최종관리자는 작성자·학교 봄", d["author"]["name"] == "김가나" and d["school"] == "가상공고")
chk("최종관리자 목록", any(x["id"] == p1 for x in c.get("/api/super/community/posts", headers=H(SUP)).json()["items"]))
sl = [x for x in c.get("/api/super/community/posts", headers=H(SUP)).json()["items"] if x["id"] == p1]
chk("최종관리자 목록엔 작성자 감춤(글을 열 때만, 2026-11-26)", sl and "김가나" not in sl[0]["author"]["name"], sl[:1])

print("\n[기록해와 같은 기능: 홈·순위·스크랩·대댓글·말머리·조회수]")
h = c.get("/api/community/home", headers=H(B)).json()
chk("홈: 게시판 4개 최근 글", len(h["boards"]) == 4 and any(x["id"] == p1 for x in h["boards"][0]["items"]), h["boards"])
NM = mem("나미정", "student", s1, None)
chk("학과 미정이면 기수 전체만", [g["key"] for g in c.get("/api/community/boards", headers=H(NM)).json()["groups"]] == ["cohort"]
    and len(c.get("/api/community/home", headers=H(NM)).json()["boards"]) == 2)
chk("학과 미정은 우리 과 글쓰기 403", c.post("/api/community/posts", headers=H(NM), json={
    "scope": "major", "category": "free", "title": "x", "body": "y"}).status_code == 403)
r = c.post("/api/community/posts", headers=H(B), json={"scope": "cohort", "category": "info", "tag": "question",
                                                       "title": "교복 언제 맞춰요?", "body": "알려 주세요"})
q_id = r.json()["id"]
chk("말머리로 거르기", [x["id"] for x in c.get("/api/community/posts", headers=H(A), params={
    "board": "cohort-info", "tag": "question"}).json()["items"]] == [q_id])
c.get(f"/api/community/posts/{q_id}", headers=H(A)); c.get(f"/api/community/posts/{q_id}", headers=H(A))
chk("조회수 한 사람 한 번", c.get(f"/api/community/posts/{q_id}", headers=H(C)).json()["view_count"] == 2)
chk("글쓴이는 조회수 안 셈", c.get(f"/api/community/posts/{q_id}", headers=H(B)).json()["view_count"] == 2)
r = c.post(f"/api/community/posts/{q_id}/scrap", headers=H(A)).json()
chk("스크랩", r == {"scrapped": True, "scrap_count": 1}, r)
chk("내 스크랩", [x["id"] for x in c.get("/api/community/posts", headers=H(A), params={"board": "scrap"}).json()["items"]] == [q_id])
PUSHED.clear()
d = c.post(f"/api/community/posts/{q_id}/comments", headers=H(A), json={"body": "3월쯤?"}).json()
top = d["comments"][0]["id"]
d = c.post(f"/api/community/posts/{q_id}/comments", headers=H(C), json={"body": "2월이요", "parent_id": top}).json()
chk("답글은 댓글 아래", d["comments"][0]["replies"][0]["body"] == "2월이요", d["comments"])
chk("답글 알림: 댓글 쓴 사람(A)·글쓴이(B)", [x[0][0] for x in PUSHED] == [B.id, A.id, B.id]
    and PUSHED[1][1] == "내 댓글에 답글이 달렸어요", PUSHED)
r = c.post(f"/api/community/comments/{top}/like", headers=H(C)).json()
chk("댓글 공감", r == {"liked": True, "like_count": 1}, r)
chk("실시간 순위", q_id in [x["id"] for x in c.get("/api/community/ranking", headers=H(A)).json()["items"]])
chk("전체 글", c.get("/api/community/posts", headers=H(A), params={"board": "all"}).json()["total"] >= 2)

print("\n[선생님이 기수 고치기]")
chk("범위 밖 연도 400", c.put(f"/api/school/members/{D.id}/entry-year", headers=H(T), json={"entry_year": 1990}).status_code == 400)
chk("전기과 담당은 기계과 학생 못 고침", c.put(f"/api/school/members/{D.id}/entry-year", headers=H(T2), json={"entry_year": 2027}).status_code == 404)
r = c.put(f"/api/school/members/{D.id}/entry-year", headers=H(T), json={"entry_year": 2027})
chk("담임이 2026→2027 고침", r.status_code == 200 and r.json()["entry_year"] == 2027, r.text)
chk("고친 뒤 2027 기수 글을 봄", c.get(f"/api/community/posts/{p1}", headers=H(D)).status_code == 200)
chk("회원 목록에 기수", any(x["id"] == D.id and x["entry_year"] == 2027 for x in c.get("/api/school/members", headers=H(T)).json()))

print("\n[무료/이용권 선택: 이용권·기능 설정의 board 스위치]")
chk("이용권 없는 학교 학생은 막힘(기본)", c.get("/api/community/boards", headers=H(F)).status_code == 403)
c.put("/api/super/license-settings", headers=H(SUP), json={"features": {"free": {"board": True}}})
chk("무료 회원에게도 켜면 씀", c.get("/api/community/boards", headers=H(F)).status_code == 200)
c.put("/api/super/license-settings", headers=H(SUP), json={"features": {"free": {"board": False}}})
chk("다시 끄면 막힘", c.get("/api/community/boards", headers=H(F)).status_code == 403)

print("\n[내 글 고치기·지우기]")
chk("남의 글 못 지움", c.delete(f"/api/community/posts/{p1}", headers=H(B)).status_code == 403)
r = c.put(f"/api/community/posts/{p2}", headers=H(A), json={"scope": "major", "category": "info", "title": "실습복 정보(수정)", "body": "고침"})
chk("내 글 고치기", r.status_code == 200 and r.json()["edited"])
# 학생이 직접 지운 글은 선생님·운영사가 되살리지 못한다(2026-11-26)
chk("내 글 지움", c.delete(f"/api/community/posts/{p2}", headers=H(A)).status_code == 200)
chk("작성자가 지운 글 선생님 되살리기 400", c.post(f"/api/school/community/posts/{p2}/restore", headers=H(T)).status_code == 400)
chk("작성자가 지운 글 운영사 되살리기 400", c.post(f"/api/super/community/posts/{p2}/restore", headers=H(SUP)).status_code == 400)

print("\n[탈퇴]")
purge_student(db, db.get(Member, G.id))
db2 = SessionLocal()
chk("탈퇴하면 글 지워짐", not db2.query(BoardPost).filter(BoardPost.id.in_([bad, g2])).count())
chk("탈퇴하면 댓글 지워짐", not db2.query(BoardComment).filter(BoardComment.body.like("차단%")).count())
chk("댓글 수 다시 셈", db2.get(BoardPost, p1).comment_count == 4, db2.get(BoardPost, p1).comment_count)
db2.close()

print("\n[선생님이 가입한 학생 지우기(2026-11-26)]")
X1 = mem("지울전기", "student", s1, elec)
X2 = mem("지울기계", "student", s1, mech)
x1, x2 = X1.id, X2.id
c.post("/api/community/posts", headers=H(X1), json={"scope": "cohort", "category": "free", "title": "지울 글", "body": "x"})
chk("학생은 못 지움", c.delete(f"/api/school/members/{x1}", headers=H(A)).status_code == 403)
chk("다른 학교 총괄은 못 지움", c.delete(f"/api/school/members/{x1}", headers=H(TX)).status_code == 404)
chk("전기과 담당은 기계과 학생 못 지움", c.delete(f"/api/school/members/{x2}", headers=H(T2)).status_code == 404)
chk("선생님은 이 창구로 못 지움", c.delete(f"/api/school/members/{T2.id}", headers=H(T)).status_code == 404)
r = c.delete(f"/api/school/members/{x1}", headers=H(T2))
chk("전기과 담당이 전기과 학생 지움", r.status_code == 200, r.text)
r = c.delete(f"/api/school/members/{x2}", headers=H(T))
chk("총괄이 기계과 학생 지움", r.status_code == 200, r.text)
names = [x["name"] for x in c.get("/api/school/members", headers=H(T)).json()]
chk("목록에서 빠짐", "지울전기" not in names and "지울기계" not in names and "김가나" in names, names)
db2 = SessionLocal()
chk("회원·글 모두 지워짐", db2.get(Member, x1) is None and not db2.query(BoardPost).filter(BoardPost.title == "지울 글").count())
db2.close()

print("\n[학과별 자격증·취업처]")
lst = c.get("/api/school/career", headers=H(T)).json()
chk("학과 목록 둘", [x["name"] for x in lst] == ["기계과", "전기과"], lst)
chk("학과 담당 선생님은 그 학과만", [x["name"] for x in c.get("/api/school/career", headers=H(T2)).json()] == ["전기과"])
chk("다른 학과 못 고침", c.put(f"/api/school/career/{mech.id}", headers=H(T2), json={"certs": {}}).status_code == 404)
d = c.get(f"/api/school/career/{mech.id}", headers=H(T)).json()
chk("기본값 = 계열 내용", d["certs"]["craft"] == BASE_CRAFT and not d["custom"]["certs"])
d = c.put(f"/api/school/career/{mech.id}", headers=H(T), json={
    "certs": {"craft": ["용접기능사", "특수용접기능사", ""], "industrial": ["용접산업기사"], "engineer": []},
    "jobs": {"big": {"jobs": ["현대자동차 생산직"], "where": "울산 공장", "prep": "용접 기능사"},
             "mid": {"jobs": [], "where": "", "prep": ""}, "nope": {"jobs": ["x"]}}}).json()
chk("저장(빈 칸·없는 분야 버림)", d["certs"]["craft"] == ["용접기능사", "특수용접기능사"] and list(d["jobs"]) == ["big"], d["jobs"])
chk("고친 사람 기록", d["edits"]["certs"]["by"] == "담임쌤")
st = c.get("/api/study", headers=H(A)).json()["content"]
chk("학생 화면에 학교 내용", st["certs"]["craft"][1] == "특수용접기능사" and st["jobs"]["big"]["where"] == "울산 공장" and st["school_edited"])
chk("다른 학교 같은 계열은 그대로", c.get("/api/study", headers=H(E)).json()["content"]["certs"]["craft"] == BASE_CRAFT)
d = c.put(f"/api/school/career/{elec.id}", headers=H(T2), json={"certs": {"craft": ["전기기능사"]}}).json()
st = c.get("/api/study", headers=H(C)).json()
chk("계열 안 정한 학과도 학교가 적은 자격증은 보임", st["content"] and st["content"]["certs"]["craft"] == ["전기기능사"], st)
d = c.put(f"/api/school/career/{mech.id}", headers=H(T), json={"reset_certs": True}).json()
chk("자격증만 계열 기본으로 되돌림", d["certs"]["craft"] == BASE_CRAFT and d["custom"]["jobs"] and not d["custom"]["certs"])

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
