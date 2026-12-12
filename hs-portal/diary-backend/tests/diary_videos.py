"""기록해 영상 (diary_videos.py, 2026-10-31).

확인할 것:
  (1) 관리자만 만들기·올리기, 유료는 유튜브 불가, 파일을 다 올려야 공개, 조각 순서·확장자 검사
  (2) 누가 보나: 로그인 안 함·이용권 없음·무료 체험만 → 무료만(유료는 개수만), 좌석 받은 학생·개인 이용권·
      이용권 있는 학교의 선생님 → 유료도
  (3) 재생: 무료는 티켓 없이, 유료는 티켓으로만(다른 영상 티켓·이용권 끝남 → 403), Range(넘겨 보기) 206, 이름 워터마크
  (4) 비공개 영상은 안 보임, 지우면 파일도 지움
실행:  cd diary-backend && python tests/diary_videos.py
"""
import os
import shutil
import sys
import tempfile
from datetime import datetime, timedelta

DB = os.path.join(tempfile.gettempdir(), "diary_videos_test.db")
MEDIA = os.path.join(tempfile.gettempdir(), "diary_videos_media")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ["MEDIA_ROOT"] = MEDIA
for p in (DB,):
    if os.path.exists(p):
        os.remove(p)
shutil.rmtree(MEDIA, ignore_errors=True)
sys.path.insert(0, ".")

from fastapi.testclient import TestClient  # noqa: E402

from app import diary_videos as dv  # noqa: E402
from app.auth import create_access_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Role, SchoolSeat, SeatHolder, Subscription, User  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


now = datetime.utcnow()
db = SessionLocal()
adm = User(udj_user_id=1, email="a@example.com", name="관리", role=Role.admin)
seat_s = User(udj_user_id=2, email="seat@example.com", name="좌석학생", role=Role.student, school_id=10)
none_s = User(udj_user_id=3, email="none@example.com", name="없는학생", role=Role.student, school_id=20)
trial_s = User(udj_user_id=4, email="trial@example.com", name="체험학생", role=Role.student, school_id=20,
               free_trial_start_at=now - timedelta(days=1), free_trial_end_at=now + timedelta(days=20))
own_s = User(udj_user_id=5, email="own@example.com", name="개인구매", role=Role.student)
tea = User(udj_user_id=6, email="t@example.com", name="선생님", role=Role.teacher, school_id=10)
tea2 = User(udj_user_id=7, email="t2@example.com", name="다른선생님", role=Role.teacher, school_id=20)
db.add_all([adm, seat_s, none_s, trial_s, own_s, tea, tea2]); db.commit()
seat = SchoolSeat(school_id=10, product="essay", seats=30, expires_at=now + timedelta(days=100))
db.add(seat); db.commit()
db.add(SeatHolder(school_id=10, user_id=seat_s.id, product="essay"))
db.add(Subscription(user_id=own_s.id, expires_at=now + timedelta(days=30)))
db.commit()
H = {k: {"Authorization": f"Bearer {create_access_token(u)}"} for k, u in
     (("a", adm), ("seat", seat_s), ("none", none_s), ("trial", trial_s), ("own", own_s), ("t", tea), ("t2", tea2))}
c = TestClient(app)

print("=== 1. 관리자 ===")
base = {"title": "자기소개서 쓰는 법", "description": "무료 강의", "tier": "free", "source": "youtube",
        "youtube_url": "https://youtu.be/dQw4w9WgXcQ", "is_published": True}
r = c.post("/api/admin/videos", headers=H["a"], json=base)
FREE_YT = r.json()["id"]
chk("무료 유튜브 영상 만들기", r.status_code == 200 and r.json()["youtube_id"] == "dQw4w9WgXcQ", r.text[:200])
chk("학생은 관리 불가", c.post("/api/admin/videos", headers=H["seat"], json=base).status_code == 403)
chk("유료는 유튜브 불가", c.post("/api/admin/videos", headers=H["a"], json={**base, "tier": "paid"}).status_code == 422)
chk("잘못된 유튜브 주소", c.post("/api/admin/videos", headers=H["a"], json={**base, "youtube_url": "https://example.com"}).status_code == 422)
paid = {"title": "합격 자소서 해설", "description": "유료", "tier": "paid", "source": "upload", "is_published": True}
chk("파일 없이 공개 불가", c.post("/api/admin/videos", headers=H["a"], json=paid).status_code == 422)
PAID = c.post("/api/admin/videos", headers=H["a"], json={**paid, "is_published": False}).json()["id"]
dv.CHUNK_MAX = 10      # 테스트용 작은 조각
DATA = b"0123456789ABCDEFGHIJ0123"


def up(vid, i, total, data, name="a.mp4"):
    return c.post(f"/api/admin/videos/{vid}/chunk", headers=H["a"], data={"index": i, "total": total, "filename": name},
                  files={"file": ("blob", data, "application/octet-stream")})


chk("확장자 검사", up(PAID, 0, 3, DATA[:10], "a.exe").status_code == 400)
chk("첫 조각", up(PAID, 0, 3, DATA[:10]).status_code == 200)
chk("순서가 틀리면 409(이어 올리기 안내)", up(PAID, 2, 3, DATA[20:]).status_code == 409)
chk("조각이 너무 크면 413", up(PAID, 1, 3, b"x" * 11).status_code == 413)
up(PAID, 1, 3, DATA[10:20])
r = up(PAID, 2, 3, DATA[20:])
chk("마지막 조각 → 완료", r.json()["upload_done"] and r.json()["size_bytes"] == len(DATA), r.text[:200])
chk("이제 공개 가능", c.put(f"/api/admin/videos/{PAID}", headers=H["a"], json=paid).status_code == 200)
FREE_UP = c.post("/api/admin/videos", headers=H["a"], json={**paid, "title": "무료 파일", "tier": "free", "is_published": False}).json()["id"]
up(FREE_UP, 0, 1, b"freevideo")
c.put(f"/api/admin/videos/{FREE_UP}", headers=H["a"], json={**paid, "title": "무료 파일", "tier": "free"})
HIDDEN = c.post("/api/admin/videos", headers=H["a"], json={**base, "title": "비공개", "is_published": False}).json()["id"]

print("=== 2. 누가 보나 ===")


def lst(h=None):
    return c.get("/api/videos", headers=h or {}).json()


d = lst()
chk("로그인 안 함: 무료만, 유료는 개수만", {i["id"] for i in d["items"]} == {FREE_YT, FREE_UP} and d["locked_count"] == 1
    and "합격" not in str(d))
chk("비공개는 안 보임", HIDDEN not in {i["id"] for i in d["items"]})
chk("이용권 없는 학생: 무료만", lst(H["none"])["locked_count"] == 1 and PAID not in {i["id"] for i in lst(H["none"])["items"]})
chk("무료 체험만인 학생: 구매자 아님", lst(H["trial"])["access"] is False)
chk("좌석 받은 학생: 유료도", lst(H["seat"])["access"] and PAID in {i["id"] for i in lst(H["seat"])["items"]})
chk("개인 이용권 학생: 유료도", lst(H["own"])["access"] is True)
chk("이용권 있는 학교 선생님: 유료도", lst(H["t"])["access"] is True)
chk("이용권 없는 학교 선생님: 무료만", lst(H["t2"])["access"] is False)
chk("로그인 안 함: 유료 상세 404(있는지도 숨김)", c.get(f"/api/videos/{PAID}").status_code == 404)
r = c.get(f"/api/videos/{PAID}", headers=H["none"])
chk("이용권 없음: 유료 상세 402", r.status_code == 402 and "이용권" in r.json()["detail"])

print("=== 3. 재생 ===")
d = c.get(f"/api/videos/{FREE_YT}").json()
chk("무료 유튜브: 영상 id", d["youtube_id"] == "dQw4w9WgXcQ" and "src" not in d)
d = c.get(f"/api/videos/{FREE_UP}").json()
r = c.get(d["src"])
chk("무료 파일: 티켓 없이 재생", d["src"] == f"/api/videos/{FREE_UP}/stream" and r.status_code == 200 and r.content == b"freevideo")
d = c.get(f"/api/videos/{PAID}", headers=H["seat"]).json()
chk("유료: 티켓 붙은 주소·워터마크", "?t=" in d["src"] and d["watermark"].startswith("좌석학생"), d)
r = c.get(d["src"])
chk("유료: 티켓으로 재생", r.status_code == 200 and r.content == DATA)
r = c.get(d["src"], headers={"Range": "bytes=5-9"})
chk("넘겨 보기(Range 206)", r.status_code == 206 and r.content == DATA[5:10], (r.status_code, r.content))
chk("유료: 티켓 없으면 403", c.get(f"/api/videos/{PAID}/stream").status_code == 403)
other_ticket = dv._ticket(seat_s.id, FREE_UP)
chk("다른 영상 티켓은 403", c.get(f"/api/videos/{PAID}/stream?t={other_ticket}").status_code == 403)
chk("이용권 없는 학생 티켓은 403", c.get(f"/api/videos/{PAID}/stream?t={dv._ticket(none_s.id, PAID)}").status_code == 403)
seat.expires_at = now - timedelta(days=1); db.commit()
chk("이용권이 끝나면 티켓이 있어도 403", c.get(d["src"]).status_code == 403)
seat.expires_at = now + timedelta(days=100); db.commit()
chk("조회수", c.get("/api/admin/videos", headers=H["a"]).json()["items"][0]["view_count"] >= 0)

print("=== 4. 지우기 ===")
path = os.path.join(MEDIA, "videos")
before = len(os.listdir(path))
chk("지우면 파일도 지움", c.delete(f"/api/admin/videos/{PAID}", headers=H["a"]).status_code == 200
    and len(os.listdir(path)) == before - 1)
chk("지운 영상은 404", c.get(f"/api/videos/{PAID}", headers=H["seat"]).status_code == 404)

db.close()
print(f"\n===== {sum(OK)}/{len(OK)} 통과 =====")
sys.exit(0 if all(OK) else 1)
