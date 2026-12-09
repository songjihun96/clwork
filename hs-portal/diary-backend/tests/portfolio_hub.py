"""활동형 포트폴리오 허브(/api/pf/*) 통합 검사.

기능(CRUD·자동저장·이력·사진 여러 장·정렬·대표·갤러리·타임라인·공개 페이지·공유
링크·PDF·AI·기존 일지 연동·관리자)과 보안(타 사용자 접근·비공개 파일 직접 접근·
공유 만료/해제·권한 없는 삭제·위조/악성 파일·EXIF 제거·역할 분리)을 실제 API·DB·
디스크로 확인한다. AI 는 응답만 흉내 낸다(실제 품질은 재지 않는다).
"""
import io
import json
import os
import shutil
import sys
import time
import zipfile

# PostgreSQL 로도 돌릴 수 있다(외래키 순서 같은 운영 DB 차이를 잡는다):
#   PFH_TEST_DATABASE_URL=postgresql://user:pw@localhost/빈DB python tests/portfolio_hub.py
os.environ["DATABASE_URL"] = os.environ.get("PFH_TEST_DATABASE_URL", "sqlite:////tmp/pfh.db")
os.environ["SECRET_KEY"] = "x"
os.environ["MEDIA_ROOT"] = "/tmp/pfh_media"
os.environ["ANTHROPIC_API_KEY"] = "test-key"
os.environ["DIARY_SITE_URL"] = "https://diary.test"
for p in ("/tmp/pfh.db",):
    if os.path.exists(p):
        os.remove(p)
shutil.rmtree("/tmp/pfh_media", ignore_errors=True)
sys.path.insert(0, ".")

from datetime import date, datetime, timedelta  # noqa: E402

import requests  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app import ai_jobs  # noqa: E402
from app.auth import create_access_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import JournalEntry, Role, SchoolSeat, SeatHolder, User  # noqa: E402
from app.portfolio_hub.models import (PfActivity, PfHistory, PfMedia, PfShareLink)  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


db = SessionLocal()
now = datetime.utcnow()
s1 = User(udj_user_id=801, email="s1@t.kr", name="홍길동", role=Role.student, school_id=11,
          school_name="근명고", department="소프트웨어과", grade=2, verified=True)
s2 = User(udj_user_id=802, email="s2@t.kr", name="이학생", role=Role.student, school_id=12,
          school_name="다른고", grade=1)
s3 = User(udj_user_id=803, email="s3@t.kr", name="무권한", role=Role.student, school_id=13)
tea = User(udj_user_id=901, email="t@t.kr", name="교사", role=Role.teacher, school_id=11)
adm = User(udj_user_id=1, email="a@t.kr", name="관리자", role=Role.admin)
for u in (s1, s2, s3, tea, adm):
    db.add(u)
db.commit()
for u in (s1, s2, s3, tea, adm):
    db.refresh(u)
db.add(SchoolSeat(school_id=11, seats=5, started_at=now, expires_at=now + timedelta(days=200)))
db.add(SeatHolder(school_id=11, user_id=s1.id))
db.add(SchoolSeat(school_id=12, seats=5, started_at=now, expires_at=now + timedelta(days=200)))
db.add(SeatHolder(school_id=12, user_id=s2.id))
j1 = JournalEntry(user_id=s1.id, kind="lesson", entry_date=date(2026, 4, 10), title="센서 실습",
                  subject="전자회로", content=json.dumps({"memo": "아두이노로 온도 센서를 연결했다."}))
j2 = JournalEntry(user_id=s2.id, kind="diary", entry_date=date(2026, 4, 11), title="남의 일지",
                  content=json.dumps({"memo": "비밀"}))
db.add_all([j1, j2])
db.commit()
J1, J2 = j1.id, j2.id
J1_CONTENT = j1.content
H = lambda u: {"Authorization": f"Bearer {create_access_token(u)}"}  # noqa: E731
S1H, S2H, S3H, TH, AH = H(s1), H(s2), H(s3), H(tea), H(adm)
db.close()

c = TestClient(app)
ai_jobs.POLL_SECONDS = 0.1
ai_jobs.start()


def img_bytes(fmt="JPEG", size=(1200, 800), color=(200, 30, 30), exif_gps=False, mode="RGB"):
    im = Image.new(mode, size, color)
    buf = io.BytesIO()
    kw = {}
    if exif_gps:
        ex = Image.Exif()
        ex[0x010F] = "PhoneMaker"                 # Make
        ex[0x8825] = {1: "N", 2: (37.0, 30.0, 0.0)}  # GPSInfo
        kw["exif"] = ex.tobytes()
    im.save(buf, fmt, **kw)
    return buf.getvalue()


def upload(headers, aid, name, data, mime="image/jpeg", **form):
    return c.post("/api/pf/media", headers=headers,
                  data={"activity_id": str(aid), **form}, files={"file": (name, data, mime)})


print("=== 1. 포트폴리오 CRUD ===")
r = c.post("/api/pf/activities", json={"title": "스마트 화분 프로젝트"}, headers=S1H)
chk("제목만으로 생성", r.status_code == 200, r.text)
A1 = r.json()["id"]
chk("기본값: 비공개·작성 중", r.json()["visibility"] == "private" and r.json()["status"] == "draft")
r = c.post("/api/pf/activities", json={"title": "  "}, headers=S1H)
chk("빈 제목 거부", r.status_code == 400)
r = c.post("/api/pf/activities", json={"title": "x", "category": "hacker"}, headers=S1H)
chk("없는 카테고리 거부", r.status_code == 400)
r = c.put(f"/api/pf/activities/{A1}", headers=S1H, json={
    "summary": "토양 수분을 재는 화분을 만들었다.", "description": "센서로 수분을 측정하고 3일 동안 기록했다.",
    "category": "project", "start_date": "2026-04-01", "end_date": "2026-06-30",
    "role": "회로 설계", "process": "설계 → 제작 → 시험", "skills": ["아두이노", "C", "아두이노"],
    "outcome": "작동하는 시제품", "achievements": "교내 발표", "tags": ["IoT", "#센서"],
    "links": [{"label": "깃허브", "url": "https://github.com/x"}, {"label": "나쁜", "url": "javascript:alert(1)"}]})
d = r.json()
chk("수정", r.status_code == 200, r.text)
chk("학년도·학기·학년 자동 계산", d["school_year"] == 2026 and d["semester"] == 1 and d["grade"] == 2, str(d))
chk("역량 중복 제거", d["skills"] == ["아두이노", "C"])
chk("태그 정리(# 제거)", sorted(d["tags"]) == ["IoT", "센서"], str(d["tags"]))
chk("javascript: 링크 차단(XSS)", len(d["links"]) == 1)
r = c.put(f"/api/pf/activities/{A1}", headers=S1H, json={"start_date": "2026-07-01"})
chk("종료일 < 시작일 거부", r.status_code == 400)
r = c.get(f"/api/pf/activities/{A1}/history", headers=S1H)
chk("수정 이력 남음", len(r.json()) >= 1)

for i, (t, cat, s, e) in enumerate([("동아리 회장", "club", "2025-03-02", "2026-02-20"),
                                     ("정보처리기능사", "award", "2026-05-20", "2026-05-20"),
                                     ("진로 탐색 캠프", "career", "2026-05-01", None)]):
    c.post("/api/pf/activities", headers=S1H, json={"title": t, "category": cat, "start_date": s,
                                                     "end_date": e, "status": "published"})
r = c.get("/api/pf/activities", params={"q": "화분"}, headers=S1H)
chk("검색", r.json()["total"] == 1)
r = c.get("/api/pf/activities", params={"tag": "IoT"}, headers=S1H)
chk("태그 필터", r.json()["total"] == 1)
r = c.get("/api/pf/activities", params={"category": "award"}, headers=S1H)
chk("카테고리 필터", r.json()["total"] == 1)
r = c.get("/api/pf/activities", params={"sort": "start", "order": "asc", "size": 2, "page": 1}, headers=S1H)
chk("정렬·페이지네이션", r.json()["pages"] == 2 and r.json()["items"][0]["title"] == "동아리 회장", str(r.json()["items"][0]["title"]))
r = c.get("/api/pf/activities", params={"status": "published"}, headers=S1H)
chk("상태 필터", r.json()["total"] == 3)

print("=== 2. 임시저장·자동저장 ===")
r = c.put("/api/pf/drafts", headers=S1H, json={"title": "쓰는 중", "description": "자동저장 본문"})
chk("새 글 자동저장", r.status_code == 200)
chk("새 글 초안 불러오기", c.get("/api/pf/drafts", headers=S1H).json()["draft"]["title"] == "쓰는 중")
chk("남의 초안은 안 보임", c.get("/api/pf/drafts", headers=S2H).json()["draft"] is None)
c.put("/api/pf/drafts", params={"activity_id": A1}, headers=S1H, json={"summary": "수정 중"})
chk("기존 글 초안", c.get("/api/pf/drafts", params={"activity_id": A1}, headers=S1H).json()["draft"]["summary"] == "수정 중")
chk("남의 글 초안 저장 404", c.put("/api/pf/drafts", params={"activity_id": A1}, headers=S2H, json={}).status_code == 404)
c.post("/api/pf/activities", json={"title": "초안에서 생성"}, headers=S1H)
chk("생성하면 새 글 초안 정리", c.get("/api/pf/drafts", headers=S1H).json()["draft"] is None)

print("=== 3. 사진·파일 업로드 ===")
r = upload(S1H, A1, "gps.jpg", img_bytes(exif_gps=True))
chk("JPEG 업로드", r.status_code == 200, r.text)
M1 = r.json()["id"]
db = SessionLocal()
m1 = db.get(PfMedia, M1)
orig = Image.open(f"/tmp/pfh_media/{m1.storage_key}")
chk("EXIF(GPS·기기) 제거", len(orig.getexif()) == 0, str(dict(orig.getexif())))
web = Image.open(f"/tmp/pfh_media/{m1.web_key}")
chk("웹용 WebP·리사이즈", web.format == "WEBP" and max(web.size) <= 1600)
th = Image.open(f"/tmp/pfh_media/{m1.thumb_key}")
chk("썸네일 WebP", th.format == "WEBP" and max(th.size) <= 480)
db.close()
r = upload(S1H, A1, "a.png", img_bytes("PNG", mode="RGBA", color=(0, 0, 0, 0)), "image/png", caption="투명 PNG")
chk("투명 PNG", r.status_code == 200, r.text)
M2 = r.json()["id"]
r = upload(S1H, A1, "c.webp", img_bytes("WEBP"), "image/webp")
chk("WEBP", r.status_code == 200, r.text)
M3 = r.json()["id"]
chk("첫 사진이 대표 이미지", c.get(f"/api/pf/activities/{A1}", headers=S1H).json()["cover"]["id"] == M1)
r = upload(S1H, A1, "fake.jpg", b"<?php echo 1; ?>" * 10)
chk("위조 이미지(텍스트) 거부", r.status_code == 400, r.text)
r = upload(S1H, A1, "g.gif", img_bytes("GIF"), "image/gif")
chk("GIF 거부(허용 형식 아님)", r.status_code == 400, r.text)
r = upload(S1H, A1, "virus.exe", b"MZ\x90\x00" * 100, "application/octet-stream")
chk("실행 파일 거부", r.status_code == 400, r.text)
r = upload(S1H, A1, "doc.pdf", b"MZ\x90\x00" * 100, "application/pdf")
chk("확장자 위조 PDF 거부", r.status_code == 400, r.text)
r = upload(S1H, A1, "js.pdf", b"%PDF-1.4\n1 0 obj << /OpenAction << /S /JavaScript /JS (app.alert(1)) >> >>", "application/pdf")
chk("자바스크립트 PDF 거부", r.status_code == 400, r.text)
r = upload(S1H, A1, "report.pdf", b"%PDF-1.4\n%%EOF\n", "application/pdf")
chk("정상 PDF 첨부", r.status_code == 200 and r.json()["kind"] == "file", r.text)
F1 = r.json()["id"]
zb = io.BytesIO()
with zipfile.ZipFile(zb, "w") as z:
    z.writestr("readme.txt", "hi")
    z.writestr("run.bat", "del *")
r = upload(S1H, A1, "bundle.zip", zb.getvalue(), "application/zip")
chk("ZIP 안 실행 파일 거부", r.status_code == 400, r.text)
zb = io.BytesIO()
with zipfile.ZipFile(zb, "w") as z:
    z.writestr("[Content_Types].xml", "<x/>")
    z.writestr("word/document.xml", "<x/>")
    z.writestr("word/vbaProject.bin", "macro")
r = upload(S1H, A1, "macro.docx", zb.getvalue(), "application/octet-stream")
chk("매크로 문서 거부", r.status_code == 400, r.text)
zb = io.BytesIO()
with zipfile.ZipFile(zb, "w") as z:
    z.writestr("[Content_Types].xml", "<x/>")
    z.writestr("word/document.xml", "<x/>")
r = upload(S1H, A1, "ok.docx", zb.getvalue(), "application/octet-stream")
chk("정상 DOCX", r.status_code == 200, r.text)
zb = io.BytesIO()
with zipfile.ZipFile(zb, "w") as z:
    z.writestr("../../evil.txt", "x")
r = upload(S1H, A1, "trav.zip", zb.getvalue(), "application/zip")
chk("ZIP 경로 조작(../) 거부", r.status_code == 400, r.text)
zb = io.BytesIO()
with zipfile.ZipFile(zb, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("big.txt", b"0" * (20 * 1024 * 1024))   # 20MB 가 수십 KB 로 압축됨
r = upload(S1H, A1, "bomb.zip", zb.getvalue(), "application/zip")
chk("압축 폭탄 ZIP 거부", r.status_code == 400, f"{len(zb.getvalue())}B {r.text}")
r = upload(S2H, A1, "x.jpg", img_bytes())
chk("남의 포트폴리오에 업로드 404", r.status_code == 404)

print("=== 4. 순서·대표·설명 ===")
r = c.post(f"/api/pf/activities/{A1}/media/order", json={"ids": [M3, M1, M2]}, headers=S1H)
chk("순서 변경", r.status_code == 200)
imgs = c.get(f"/api/pf/activities/{A1}", headers=S1H).json()["images"]
chk("순서 저장됨", [m["id"] for m in imgs] == [M3, M1, M2], str([m["id"] for m in imgs]))
chk("남의 사진 섞인 순서 거부", c.post(f"/api/pf/activities/{A1}/media/order", json={"ids": [999999]}, headers=S1H).status_code == 400)
c.post(f"/api/pf/activities/{A1}/cover", json={"media_id": M3}, headers=S1H)
chk("대표 이미지 변경", c.get(f"/api/pf/activities/{A1}", headers=S1H).json()["cover"]["id"] == M3)
chk("파일을 대표로 지정 거부", c.post(f"/api/pf/activities/{A1}/cover", json={"media_id": F1}, headers=S1H).status_code == 400)
r = c.put(f"/api/pf/media/{M1}", json={"caption": "완성품", "alt_text": "빨간 화분"}, headers=S1H)
chk("설명·대체텍스트", r.json()["caption"] == "완성품" and r.json()["alt_text"] == "빨간 화분")
chk("남의 사진 수정 404", c.put(f"/api/pf/media/{M1}", json={"caption": "x"}, headers=S2H).status_code == 404)
chk("남의 사진 삭제 404", c.delete(f"/api/pf/media/{M1}", headers=S2H).status_code == 404)

print("=== 5. 비공개 파일 접근 차단 ===")
chk("소유자 원본 접근", c.get(f"/api/pf/media/{M1}?variant=original", headers=S1H).status_code == 200)
chk("익명 비공개 사진 404", c.get(f"/api/pf/media/{M1}").status_code == 404)
chk("다른 학생 비공개 사진 404", c.get(f"/api/pf/media/{M1}", headers=S2H).status_code == 404)
chk("경로 탈출 차단", c.get("/api/pf/media/..%2F..%2Fetc%2Fpasswd").status_code in (404, 422))

print("=== 6. 타임라인 ===")
r = c.get("/api/pf/timeline", params={"group": "year"}, headers=S1H).json()
chk("연도별 묶음", [g["label"] for g in r["groups"]][:2] == ["2026년", "2025년"], str([g["label"] for g in r["groups"]]))
ids_all = [it["id"] for g in r["groups"] for it in g["items"]]
chk("활동이 한 번씩만 나옴", len(ids_all) == len(set(ids_all)))
item = next(it for g in r["groups"] for it in g["items"] if it["id"] == A1)
chk("기간 겹침 표시", len(item["overlaps"]) >= 1, str(item["overlaps"]))
r = c.get("/api/pf/timeline", params={"group": "semester"}, headers=S1H).json()
chk("학기별 묶음", any(g["label"] == "2025학년도 1학기" for g in r["groups"]), str([g["label"] for g in r["groups"]]))
r = c.get("/api/pf/timeline", params={"group": "grade"}, headers=S1H).json()
chk("학년별 묶음", any(g["label"] == "1학년" for g in r["groups"]) and any(g["label"] == "2학년" for g in r["groups"]))
chk("남의 타임라인 비어 있음", c.get("/api/pf/timeline", headers=S2H).json()["total"] == 0)

print("=== 7. 공개 페이지 ===")
prof = c.get("/api/pf/profile", headers=S1H).json()
PUB = prof["public_id"]
chk("기본 비공개", prof["page_visibility"] == "private" and prof["show_contact"] is False)
chk("비공개 페이지 404", c.get(f"/api/pf/public/{PUB}").status_code == 404)
c.put("/api/pf/profile", headers=S1H, json={"page_visibility": "public", "headline": "만드는 사람",
                                            "contact_email": "me@x.kr", "allow_indexing": True,
                                            "featured": [A1, 99999]})
c.put(f"/api/pf/activities/{A1}", headers=S1H, json={"visibility": "public"})
r = c.get(f"/api/pf/public/{PUB}")
pg = r.json()
chk("공개 페이지 열림", r.status_code == 200, r.text)
chk("공개 활동만 노출", [a["id"] for a in pg["activities"]] == [A1], str([a["id"] for a in pg["activities"]]))
chk("연락처 숨김(기본)", "contact_email" not in pg["profile"])
chk("학교 숨김(기본)", "school_name" not in pg["profile"])
chk("대표 포트폴리오(남의 id 제외)", [f["id"] for f in pg["featured"]] == [A1])
chk("공개 화면에 원본 주소 없음", "original_url" not in pg["activities"][0]["images"][0])
chk("비공개 파일(PDF)은 공개 안 됨", pg["activities"][0]["files"] == [])
url = pg["activities"][0]["images"][0]["url"]
chk("공개 사진 무인증 조회", c.get(url).status_code == 200, url)
chk("공개라도 원본은 소유자만", c.get(f"/api/pf/media/{M1}?variant=original&p={PUB}").status_code == 404)
chk("검색 허용 시 사이트맵 포함", PUB in c.get("/api/pf/sitemap.xml").text)
c.put("/api/pf/profile", headers=S1H, json={"allow_indexing": False})
r = c.get(f"/api/pf/public/{PUB}")
chk("검색 거부 시 noindex 헤더", "noindex" in r.headers.get("x-robots-tag", ""))
chk("검색 거부 시 사이트맵 제외", PUB not in c.get("/api/pf/sitemap.xml").text)
c.put("/api/pf/profile", headers=S1H, json={"show_contact": True, "show_school": True})
pg = c.get(f"/api/pf/public/{PUB}").json()
chk("학생이 켠 항목만 공개", pg["profile"].get("contact_email") == "me@x.kr" and pg["profile"].get("school_name") == "근명고")
c.put(f"/api/pf/media/{F1}", json={"is_public": True}, headers=S1H)
pg = c.get(f"/api/pf/public/{PUB}").json()
chk("공개 허용한 파일만 노출", len(pg["activities"][0]["files"]) == 1)
chk("공개 활동의 다른 학생 비공개 활동 접근 404",
    c.get(f"/api/pf/public/{PUB}/activities/{A1 + 1}").status_code == 404)

print("=== 8. 공유 링크 ===")
c.put("/api/pf/profile", headers=S1H, json={"page_visibility": "link"})
chk("링크 전용은 공개 주소로 404", c.get(f"/api/pf/public/{PUB}").status_code == 404)
r = c.post("/api/pf/share-links", json={"scope": "profile", "expires_in_days": 7}, headers=S1H)
L = r.json()
TOK = L["token"]
chk("공유 링크 발급", r.status_code == 200 and len(TOK) >= 40, r.text)
db = SessionLocal()
row = db.get(PfShareLink, L["id"])
chk("토큰 원문 미저장(해시만)", row.token_hash != TOK and len(row.token_hash) == 64 and TOK not in row.token_hash)
db.close()
chk("목록에 토큰 원문 없음", "token" not in c.get("/api/pf/share-links", headers=S1H).json()[0])
r = c.get(f"/api/pf/shared/{TOK}")
chk("공유 페이지 열림", r.status_code == 200 and "noindex" in r.headers.get("x-robots-tag", ""), r.text)
url = r.json()["activities"][0]["images"][0]["url"]
chk("공유 토큰으로 사진 조회", c.get(url).status_code == 200)
chk("틀린 토큰 404", c.get("/api/pf/shared/" + "A" * 43).status_code == 404)
chk("다른 토큰으로 사진 조회 불가", c.get(f"/api/pf/media/{M1}?t={'B' * 43}").status_code == 404)
db = SessionLocal()
db.get(PfShareLink, L["id"]).expires_at = datetime.utcnow() - timedelta(seconds=1)
db.commit()
db.close()
chk("만료된 링크 404", c.get(f"/api/pf/shared/{TOK}").status_code == 404)
chk("만료 링크로 사진 404", c.get(url).status_code == 404)
r = c.post("/api/pf/share-links", json={"scope": "activity", "activity_id": A1}, headers=S1H)
TOK2, L2 = r.json()["token"], r.json()["id"]
chk("활동 단위 공유", c.get(f"/api/pf/shared/{TOK2}").json()["activity"]["id"] == A1)
chk("남이 내 링크 해제 404", c.delete(f"/api/pf/share-links/{L2}", headers=S2H).status_code == 404)
c.delete(f"/api/pf/share-links/{L2}", headers=S1H)
chk("해제된 링크 즉시 404", c.get(f"/api/pf/shared/{TOK2}").status_code == 404)
chk("남의 활동 공유 404", c.post("/api/pf/share-links", json={"scope": "activity", "activity_id": A1}, headers=S2H).status_code == 404)
chk("QR(우리 주소만)", c.get("/api/pf/qr", params={"url": f"https://diary.test/p/{PUB}"}, headers=S1H).headers["content-type"] == "image/png")
chk("QR 외부 주소 거부", c.get("/api/pf/qr", params={"url": "https://evil.com"}, headers=S1H).status_code == 400)

print("=== 9. 기존 일지 연동 ===")
chk("연결 가능한 내 일지만", [j["id"] for j in c.get("/api/pf/journals", headers=S1H).json()] == [J1])
r = c.post(f"/api/pf/activities/{A1}/references", json={"journal_ids": [J1]}, headers=S1H)
chk("일지 연결", r.status_code == 200 and r.json()["activity"]["references"][0]["title"] == "센서 실습")
chk("남의 일지 연결 404", c.post(f"/api/pf/activities/{A1}/references", json={"journal_ids": [J2]}, headers=S1H).status_code == 404)
r = c.post("/api/pf/activities/from-journal", json={"journal_id": J1}, headers=S1H)
chk("일지로 활동 만들기", r.status_code == 200 and r.json()["category"] == "class" and "온도 센서" in r.json()["description"], r.text)
FROMJ = r.json()["id"]
db = SessionLocal()
chk("원본 일지는 그대로", db.get(JournalEntry, J1).content == J1_CONTENT)
db.close()
c.delete(f"/api/pf/activities/{FROMJ}", headers=S1H)
db = SessionLocal()
chk("활동 지워도 원본 일지 유지", db.get(JournalEntry, J1) is not None)
db.close()

print("=== 10. 복제·삭제 ===")
r = c.post(f"/api/pf/activities/{A1}/duplicate", headers=S1H)
DUP = r.json()
chk("복제(사진·참조 포함, 비공개 초안)", DUP["image_count"] == 3 and DUP["visibility"] == "private" and len(DUP["references"]) == 1, str(DUP)[:200])
chk("남의 활동 복제 404", c.post(f"/api/pf/activities/{A1}/duplicate", headers=S2H).status_code == 404)
chk("남의 활동 삭제 404", c.delete(f"/api/pf/activities/{A1}", headers=S2H).status_code == 404)
db = SessionLocal()
keys = [m.storage_key for m in db.query(PfMedia).filter(PfMedia.activity_id == DUP["id"])]
db.close()
c.delete(f"/api/pf/activities/{DUP['id']}", headers=S1H)
chk("삭제 시 파일도 정리", all(not os.path.exists(f"/tmp/pfh_media/{k}") for k in keys))
chk("원본 활동 사진 파일은 유지", os.path.exists(f"/tmp/pfh_media/{m1.storage_key}"))

print("=== 11. PDF ===")
r = c.post("/api/pf/export/pdf", json={"inline": True}, headers=S1H)
chk("전체 PDF 생성", r.status_code == 200 and r.content[:5] == b"%PDF-", r.text[:200])
pages = int(r.headers.get("x-page-count", "0"))
chk("여러 쪽(표지~마무리)", pages >= 6, str(pages))
chk("파일명 자동 생성", "portfolio_" in r.headers["content-disposition"] and "2026" in r.headers["content-disposition"])
from pypdf import PdfReader  # noqa: E402
rd = PdfReader(io.BytesIO(r.content))
text = "".join(p.extract_text() or "" for p in rd.pages)
chk("한글 출력", "스마트 화분 프로젝트" in text and "홍길동" in text, text[:200])
chk("이미지 포함", any("/Image" in str(p.get("/Resources", {}).get("/XObject", {})) or p.images for p in rd.pages))
r2 = c.post("/api/pf/export/pdf", json={"activity_ids": [A1], "include_photos": False,
                                        "orientation": "landscape", "page_numbers": False}, headers=S1H)
chk("선택·사진 제외·가로형", r2.status_code == 200 and PdfReader(io.BytesIO(r2.content)).pages[0].mediabox.width > 800)
r3 = c.post("/api/pf/export/pdf", json={"categories": ["award"]}, headers=S1H)
chk("카테고리 필터 PDF", r3.status_code == 200)
r4 = c.post("/api/pf/export/pdf", json={"date_from": "2030-01-01"}, headers=S1H)
chk("조건에 맞는 것 없으면 400", r4.status_code == 400)
chk("남의 활동 PDF 불가", c.post("/api/pf/export/pdf", json={"activity_ids": [A1]}, headers=S2H).status_code == 400)
chk("익명 PDF 불가", c.post("/api/pf/export/pdf", json={}).status_code == 401)
chk("PDF 이력", len(c.get("/api/pf/exports", headers=S1H).json()) == 3)

print("=== 12. AI ===")


class Res:
    def __init__(self, b):
        self.status_code = 200
        self._b = b
        self.headers = {}

    def json(self):
        return self._b


sent = []


def reply(body):
    def f(url, headers=None, json=None, timeout=None):
        sent.append(json)
        return Res({"content": [{"type": "text", "text": __import__("json").dumps(body, ensure_ascii=False)}],
                    "usage": {"input_tokens": 1, "output_tokens": 1}, "stop_reason": "end_turn"})
    return f


def wait(job_id, headers):
    for _ in range(100):
        time.sleep(0.1)
        s = c.get(f"/api/ai/jobs/{job_id}", headers=headers).json()
        if s["status"] in ("done", "failed"):
            return s
    return {"status": "timeout"}


A3 = c.post("/api/pf/activities", json={"title": "무권한 학생 활동"}, headers=S3H).json()["id"]
chk("이용권 없어도 포트폴리오는 무료", bool(A3))
chk("이용권 없으면 AI 402", c.post("/api/pf/ai/guide", json={"activity_id": A3}, headers=S3H).status_code == 402)
requests.post = reply({"result": "센서로 토양 수분을 측정하고 100일 동안 기록했습니다.", "notes": ["다듬음"]})
r = c.post("/api/pf/ai/text", json={"activity_id": A1, "field": "description", "action": "polish"}, headers=S1H)
chk("문장 정리 요청", r.status_code == 200, r.text)
H1 = r.json()["history_id"]
chk("작업 완료", wait(r.json()["job_id"], S1H)["status"] == "done")
h = c.get(f"/api/pf/ai/history/{H1}", headers=S1H).json()
chk("결과는 대기(미반영)", h["status"] == "pending" and h["ai_generated"] is True)
chk("원문 보존", h["original"] == "센서로 수분을 측정하고 3일 동안 기록했다.")
chk("원문에 없던 숫자 경고", any("100" in w for w in h["output"]["warnings"]), str(h["output"]))
chk("승인 전 원문 그대로", c.get(f"/api/pf/activities/{A1}", headers=S1H).json()["description"].startswith("센서로 수분을"))
chk("개인정보 가명처리(이름 미전송)", "홍길동" not in json.dumps(sent[-1], ensure_ascii=False))
chk("남이 승인 불가", c.post(f"/api/pf/ai/history/{H1}/apply", json={}, headers=S2H).status_code == 404)
r = c.post(f"/api/pf/ai/history/{H1}/apply", json={"value": "센서로 토양 수분을 측정하고 3일 동안 기록했습니다."}, headers=S1H)
chk("학생이 고친 값으로 반영", r.status_code == 200)
a = c.get(f"/api/pf/activities/{A1}", headers=S1H).json()
chk("반영됨 + AI 사용 표시", a["description"].endswith("기록했습니다.") and a["ai_used"] is True)
db = SessionLocal()
chk("반영 전 스냅샷 저장", db.query(PfHistory).filter(PfHistory.activity_id == A1, PfHistory.reason == "ai_apply").count() == 1)
db.close()
chk("두 번 반영 불가", c.post(f"/api/pf/ai/history/{H1}/apply", json={}, headers=S1H).status_code == 400)
chk("AI 는 공개 범위 못 바꿈", a["visibility"] == "public")

requests.post = reply({"caption": "작업대 위의 화분과 전선", "alt_text": "화분 사진", "observed": ["화분"],
                       "link_suggestion": "제작 과정 부분"})
r = c.post(f"/api/pf/ai/photo/{M1}", headers=S1H)
wait(r.json()["job_id"], S1H)
h = c.get(f"/api/pf/ai/history/{r.json()['history_id']}", headers=S1H).json()
chk("사진 설명 초안", h["output"]["caption"] == "작업대 위의 화분과 전선")
chk("사진을 실제로 보냄", any(p.get("type") == "image" for p in sent[-1]["messages"][0]["content"]))
c.post(f"/api/pf/ai/history/{h['id']}/apply", json={}, headers=S1H)
chk("사진 설명 반영", c.get(f"/api/pf/activities/{A1}", headers=S1H).json()["images"][1]["caption"] == "작업대 위의 화분과 전선")
chk("파일은 사진 분석 거부", c.post(f"/api/pf/ai/photo/{F1}", headers=S1H).status_code == 400)

requests.post = reply({"structure": [{"section": "무엇을", "guide": "g", "status": "충분"}],
                       "questions": ["무엇이 어려웠나요?"], "outline": "o"})
r = c.post("/api/pf/ai/guide", json={"activity_id": A1}, headers=S1H)
wait(r.json()["job_id"], S1H)
chk("작성 구조·질문", c.get(f"/api/pf/ai/history/{r.json()['history_id']}", headers=S1H).json()["output"]["questions"])

ids_all = [x["id"] for x in c.get("/api/pf/activities", headers=S1H, params={"size": 50}).json()["items"]]
requests.post = reply({"summaries": [{"id": A1, "summary": "수분 측정 화분 제작"}, {"id": 99999, "summary": "x"}],
                       "category_suggestions": [{"id": A1, "category": "inquiry", "reason": "탐구"}, {"id": A1, "category": "bad"}],
                       "duplicates": [], "skills": ["회로 설계"], "featured": [{"id": A1, "reason": "대표"}],
                       "intro_draft": "저는 만드는 것을 좋아합니다."})
r = c.post("/api/pf/ai/organize", json={}, headers=S1H)
wait(r.json()["job_id"], S1H)
h = c.get(f"/api/pf/ai/history/{r.json()['history_id']}", headers=S1H).json()
chk("정리: 없는 활동 id 걸러냄", [s["id"] for s in h["output"]["summaries"]] == [A1])
chk("정리: 없는 카테고리 걸러냄", [s["category"] for s in h["output"]["category_suggestions"]] == ["inquiry"])
chk("시간순 정렬 제안", sorted(h["output"]["chronological"]) == sorted(ids_all))
c.post(f"/api/pf/ai/history/{h['id']}/apply", json={"summaries": [A1], "intro": True}, headers=S1H)
chk("선택한 요약만 반영", c.get(f"/api/pf/activities/{A1}", headers=S1H).json()["summary"] == "수분 측정 화분 제작")
chk("소개 초안 반영", c.get("/api/pf/profile", headers=S1H).json()["bio"] == "저는 만드는 것을 좋아합니다.")

c.put(f"/api/pf/activities/{A1}", headers=S1H, json={"outcome": "연락처 010-1234-5678 로 문의"})
r = c.get(f"/api/pf/review/{A1}", headers=S1H).json()
chk("규칙 검토: 개인정보 위험 탐지", any(x["type"] == "전화번호" for x in r["privacy_risks"]), str(r))
requests.post = reply({"issues": [{"field": "process", "type": "불분명", "message": "단계를 더"}],
                       "typos": [], "overall": "좋음"})
r = c.post(f"/api/pf/ai/review/{A1}", headers=S1H)
wait(r.json()["job_id"], S1H)
h = c.get(f"/api/pf/ai/history/{r.json()['history_id']}", headers=S1H).json()
chk("AI 검토 + 규칙 검토 함께", h["output"]["ai_issues"] and h["output"]["privacy_risks"])
chk("검토 결과는 반영 불가(참고용)", c.post(f"/api/pf/ai/history/{h['id']}/apply", json={}, headers=S1H).status_code == 400)

print("=== 13. 권한 분리 ===")
chk("교사는 학생 포트폴리오 API 불가", c.get("/api/pf/activities", headers=TH).status_code == 403)
_db = SessionLocal()
_sch = User(udj_user_id=951, email="sch@t.kr", name="학교", role=Role.school, school_id=11)
_db.add(_sch)
_db.commit()
_db.refresh(_sch)
SCH = H(_sch)
_db.close()
chk("학교 계정도 학생 포트폴리오 API 불가", c.get("/api/pf/activities", headers=SCH).status_code == 403)
chk("학교 계정은 관리자 API 불가", c.get("/api/pf/admin/stats", headers=SCH).status_code == 403)
chk("학생은 관리자 API 불가", c.get("/api/pf/admin/stats", headers=S1H).status_code == 403)
chk("익명 목록 401", c.get("/api/pf/activities").status_code == 401)
chk("다른 학교 학생 상세 404", c.get(f"/api/pf/activities/{A1}", headers=S2H).status_code == 404)

print("=== 14. 관리자 ===")
st = c.get("/api/pf/admin/stats", headers=AH).json()
chk("통계(저장 용량·AI·PDF)", st["storage"]["images"] >= 3 and st["pdf"]["total"] >= 3 and st["ai_30d"]["total"] >= 4, str(st)[:300])
chk("관리자 화면 이름 가림", st["storage"]["top_users"][0]["name"] == "홍*동")
lst = c.get("/api/pf/admin/activities", params={"school": "근명"}, headers=AH).json()
chk("학교로 검색", lst["total"] >= 1 and lst["items"][0]["owner"]["name"] == "홍*동")
chk("공개 제한은 사유 필수", c.post(f"/api/pf/admin/activities/{A1}/restrict", json={}, headers=AH).status_code == 400)
c.put("/api/pf/profile", headers=S1H, json={"page_visibility": "public"})
c.post(f"/api/pf/admin/activities/{A1}/restrict", json={"reason": "개인정보 노출"}, headers=AH)
chk("공개 제한 → 공개 페이지에서 사라짐", c.get(f"/api/pf/public/{PUB}").json()["activities"] == [])
chk("공개 제한 사유는 학생에게 보임", c.get(f"/api/pf/activities/{A1}", headers=S1H).json()["hidden_reason"] == "개인정보 노출")
c.post(f"/api/pf/admin/activities/{A1}/restrict", json={"hidden": False}, headers=AH)
c.post(f"/api/pf/admin/media/{M3}/hide", json={"reason": "부적절"}, headers=AH)
chk("숨긴 사진은 공개 화면에서 404", c.get(f"/api/pf/media/{M3}?p={PUB}").status_code == 404)
r = c.post("/api/pf/report", json={"target_type": "profile", "public_id": PUB, "reason": "privacy"})
chk("익명 신고 접수", r.status_code == 200)
rep = c.get("/api/pf/admin/reports", headers=AH).json()
chk("신고 목록", len(rep) == 1)
c.post(f"/api/pf/admin/reports/{rep[0]['id']}", json={"status": "resolved", "note": "확인"}, headers=AH)
chk("신고 처리", c.get("/api/pf/admin/reports", params={"status": "resolved"}, headers=AH).json()[0]["status"] == "resolved")
c.put("/api/pf/admin/settings", json={"settings": {"pf.max_media_per_activity": 3}}, headers=AH)
chk("업로드 제한 설정 적용", upload(S1H, A1, "z.jpg", img_bytes()).status_code == 400)
chk("설정 범위 검증", c.put("/api/pf/admin/settings", json={"settings": {"pf.image_max_mb": 9999}}, headers=AH).status_code == 400)
c.put("/api/pf/admin/settings", json={"settings": {"pf.max_media_per_activity": 30},
                                      "categories": [{"key": "club", "label": "동아리", "enabled": True}]}, headers=AH)
chk("카테고리 이름 관리", any(x["label"] == "동아리" for x in c.get("/api/pf/meta", headers=S1H).json()["categories"]))
chk("관리자 조치 로그", len(c.get("/api/pf/admin/logs", headers=AH).json()) >= 5)

print("=== 15. 탈퇴 시 정리 ===")
from app import portfolio_hub  # noqa: E402
db = SessionLocal()
keys = [m.storage_key for m in db.query(PfMedia).filter(PfMedia.owner_id == s1.id)]
portfolio_hub.purge_user(db, s1.id)
db.commit()
chk("활동·파일 모두 삭제", db.query(PfActivity).filter(PfActivity.owner_id == s1.id).count() == 0
    and all(not os.path.exists(f"/tmp/pfh_media/{k}") for k in keys))
db.close()

ai_jobs.stop()
print(f"\n===== {sum(OK)}/{len(OK)} 통과 =====")
sys.exit(0 if all(OK) else 1)
