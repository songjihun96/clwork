"""일지 활동 사진 검사.

올리기 → 저장할 때 묶기 → 순서·빼기, 사진을 모르는 앱(image_ids 없음)이
저장해도 사진이 남는지, 누가 볼 수 있는지(본인·선생님·공유 링크·남),
일지 삭제·탈퇴 시 파일까지 지워지는지 본다.
"""
import io
import os
import shutil
import sys

os.environ["DATABASE_URL"] = "sqlite:////tmp/ji.db"
os.environ["SECRET_KEY"] = "x"
os.environ["MEDIA_ROOT"] = "/tmp/ji_media"
if os.path.exists("/tmp/ji.db"):
    os.remove("/tmp/ji.db")
shutil.rmtree("/tmp/ji_media", ignore_errors=True)
sys.path.insert(0, ".")

from datetime import datetime, timedelta

from fastapi.testclient import TestClient
from PIL import Image

from app.auth import create_access_token
from app.database import SessionLocal
from app.main import app
from app.models import JournalImage, Role, User

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


db = SessionLocal()
SCHOOL = 21
s1 = User(udj_user_id=801, email="a@t.kr", name="김학생", role=Role.student,
          school_id=SCHOOL, teacher_udj_id=901, verified=True)
s2 = User(udj_user_id=802, email="b@t.kr", name="이학생", role=Role.student,
          school_id=SCHOOL, teacher_udj_id=902, verified=True)
tea = User(udj_user_id=901, email="t@t.kr", name="담임", role=Role.teacher,
           school_id=SCHOOL, class_name="1반")
tea_other = User(udj_user_id=903, email="o@t.kr", name="남교사", role=Role.teacher,
                 school_id=999, class_name="1반")
for u in (s1, s2, tea, tea_other):
    db.add(u)
db.commit()
for u in (s1, s2, tea, tea_other):
    db.refresh(u)
H1 = {"Authorization": f"Bearer {create_access_token(s1)}"}
H2 = {"Authorization": f"Bearer {create_access_token(s2)}"}
HT = {"Authorization": f"Bearer {create_access_token(tea)}"}
HO = {"Authorization": f"Bearer {create_access_token(tea_other)}"}
S1_ID = s1.id
db.close()
c = TestClient(app)


def png(color=(200, 30, 30), mode="RGB"):
    buf = io.BytesIO()
    Image.new(mode, (40, 30), color).save(buf, "PNG")
    return buf.getvalue()


def upload(h, journal_id=None, data=None, ctype="image/png"):
    form = {"journal_id": str(journal_id)} if journal_id else {}
    return c.post("/api/journal-images", headers=h, data=form,
                  files={"file": ("a.png", data or png(), ctype)})


def media_files():
    out = []
    for root, _, files in os.walk("/tmp/ji_media"):
        out += files
    return out


print("── 새 일지: 먼저 올리고 저장할 때 묶기")
a = upload(H1).json()
b = upload(H1, data=png((0, 0, 0, 0), "RGBA")).json()
chk("업로드 응답에 id·주소", a.get("id") and a["url"].startswith("/api/journal-images/"))
chk("투명 PNG 도 받는다", b.get("id"))
chk("사진 아닌 파일 거부", upload(H1, data=b"hello", ctype="text/plain").status_code == 400)
chk("깨진 이미지 거부", upload(H1, data=b"not an image").status_code == 400)
chk("원본·웹·썸네일 3장씩", len(media_files()) == 6, media_files())

body = {"kind": "diary", "entry_date": "2026-05-01", "title": "현장실습",
        "content": {"good": "용접"}, "image_ids": [b["id"], a["id"]]}
JID = c.post("/api/journals", json=body, headers=H1).json()["id"]
d = c.get(f"/api/journals/{JID}", headers=H1).json()
chk("저장하면 일지에 묶인다(순서대로)", [i["id"] for i in d["images"]] == [b["id"], a["id"]])

print("── 사진을 모르는 앱(image_ids 없음)이 저장")
r = c.put(f"/api/journals/{JID}", headers=H1, json={
    "kind": "diary", "entry_date": "2026-05-01", "title": "현장실습(앱에서 고침)",
    "content": {"good": "용접"}})
chk("저장 성공", r.status_code == 200)
d = c.get(f"/api/journals/{JID}", headers=H1).json()
chk("웹에서 붙인 사진이 그대로", len(d["images"]) == 2)
chk("목록 응답 모양은 그대로(사진 필드 없음)",
    "images" not in c.get("/api/journals", headers=H1).json()[0])

print("── 순서 바꾸기·빼기")
c.put(f"/api/journals/{JID}", headers=H1, json={**body, "image_ids": [a["id"]]})
d = c.get(f"/api/journals/{JID}", headers=H1).json()
chk("뺀 사진은 사라진다", [i["id"] for i in d["images"]] == [a["id"]])
chk("뺀 사진 파일도 지운다", len(media_files()) == 3, media_files())
chk("뺀 사진 주소는 404", c.get(f"/api/journal-images/{b['id']}", headers=H1).status_code == 404)

print("── 남의 사진·다른 일지 사진은 못 가져온다")
other = upload(H2).json()
c.put(f"/api/journals/{JID}", headers=H1, json={**body, "image_ids": [a["id"], other["id"]]})
d = c.get(f"/api/journals/{JID}", headers=H1).json()
chk("남의 사진 id 는 무시", [i["id"] for i in d["images"]] == [a["id"]])
J2 = c.post("/api/journals", headers=H1, json={**body, "image_ids": [a["id"]]}).json()["id"]
chk("다른 일지 사진도 무시", c.get(f"/api/journals/{J2}", headers=H1).json()["images"] == [])
chk("남의 일지에 올리기 거부", upload(H2, journal_id=JID).status_code == 404)

print("── 누가 볼 수 있나")
url = f"/api/journal-images/{a['id']}"
chk("본인", c.get(url, headers=H1).status_code == 200)
chk("본인 썸네일", c.get(url + "?variant=thumbnail", headers=H1).headers["content-type"] == "image/jpeg")
chk("다른 학생 404", c.get(url, headers=H2).status_code == 404)
chk("로그인 안 함 404", c.get(url).status_code == 404)
chk("제출 전 담임도 404", c.get(url, headers=HT).status_code == 404)
c.post(f"/api/journals/{JID}/submit", headers=H1)
chk("제출 후 담임은 본다", c.get(url, headers=HT).status_code == 200)
chk("다른 학교 교사 404", c.get(url, headers=HO).status_code == 404)
td = c.get(f"/api/teacher/journals/{JID}", headers=HT).json()
chk("선생님 상세에 사진", [i["id"] for i in td["images"]] == [a["id"]])

tok = c.post(f"/api/journals/{JID}/share", headers=H1).json()["share_token"]
sh = c.get(f"/api/share/{tok}").json()
chk("공유 화면에 사진 주소(토큰 포함)", sh["images"] and f"share={tok}" in sh["images"][0]["url"])
chk("공유 주소로 로그인 없이 열림", c.get(sh["images"][0]["url"]).status_code == 200)
chk("틀린 토큰 404", c.get(url + "?share=" + "x" * 30).status_code == 404)
c.delete(f"/api/journals/{JID}/share", headers=H1)
chk("공유 끊으면 404", c.get(sh["images"][0]["url"]).status_code == 404)

print("── 지우기")
p = upload(H1).json()
chk("안 묶인 사진은 바로 지운다", c.delete(f"/api/journal-images/{p['id']}", headers=H1).status_code == 200
    and c.get(f"/api/journal-images/{p['id']}", headers=H1).status_code == 404)
c.delete(f"/api/journal-images/{a['id']}", headers=H1)
chk("묶인 사진은 X 만으로 안 지워진다(저장해야 지워짐)",
    c.get(f"/api/journal-images/{a['id']}", headers=H1).status_code == 200)
c.delete(f"/api/journals/{JID}", headers=H1)
chk("일지 지우면 사진도 404", c.get(url, headers=H1).status_code == 404)

print("── 저장 안 하고 떠난 사진은 하루 뒤 정리")
o = upload(H1).json()
db = SessionLocal()
db.get(JournalImage, o["id"]).created_at = datetime.utcnow() - timedelta(days=2)
db.commit()
db.close()
upload(H1)
db = SessionLocal()
chk("오래된 미저장 사진 삭제", db.get(JournalImage, o["id"]) is None)
db.close()

print("── 장수 제한")
ids = [upload(H1).json()["id"] for _ in range(12)]
J3 = c.post("/api/journals", headers=H1, json={**body, "image_ids": ids}).json()["id"]
chk("10장까지만 묶인다", len(c.get(f"/api/journals/{J3}", headers=H1).json()["images"]) == 10)
chk("가득 찬 일지에 더 올리기 거부", upload(H1, journal_id=J3).status_code == 400)

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
