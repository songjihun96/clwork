"""외부활동/학습일지(2026-11-21 추가).

확인할 것:
  (1) 작성 화면 정보(journal-meta)에 세 번째 종류로 나온다 — 칸 5개
  (2) 칸마다 작성 안내(field guides)가 있다
  (3) 저장·읽기·종류별 목록(kind=activity)이 된다. 모르는 종류는 막힌다
  (4) 자소서 재료 변환(build_resume)이 활동 칸 순서로 본문을 만든다
실행:  cd diary-backend && python tests/activity_journal.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "diary_activity_journal.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from fastapi.testclient import TestClient  # noqa: E402

import tests._pass as _pass  # noqa: E402  일지도 이용권 필요(2026-11-22) — 시험 학생에게 체험을 준다
_pass.enable()
from app import ai, help_kb  # noqa: E402
from app.auth import create_access_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Role, User  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


c = TestClient(app)
db = SessionLocal()
st = User(udj_user_id=1, email="s@t.kr", name="가상학생", role=Role.student)
db.add(st); db.commit()
SH = {"Authorization": f"Bearer {create_access_token(st)}"}

print("[1] 작성 화면 정보")
meta = c.get("/api/journal-meta").json()
kinds = [k["kind"] for k in meta["kinds"]]
chk("종류 세 개(학교생활·수업·외부활동)", kinds == ["diary", "lesson", "activity"], str(kinds))
act = next(k for k in meta["kinds"] if k["kind"] == "activity")
chk("이름", act["label"] == "외부활동/학습일지", act["label"])
chk("칸 5개", [f["key"] for f in act["fields"]] == ["act_name", "act_detail", "act_result", "act_feeling", "act_plan"])

print("[2] 칸 안내")
g = help_kb.field_guides()["kinds"]["activity"]
chk("제목과 모든 칸에 안내", {"title", *[k for k, _ in ai.ACTIVITY_FIELDS]} <= set(g), str(sorted(g)))

print("[3] 저장·목록")
body = {"kind": "activity", "entry_date": "2026-11-20", "title": "전기기능사 필기 공부",
        "content": {"act_name": "전기기능사 필기", "act_detail": "기출 60문제 풀이",
                    "act_result": "42문제 맞힘", "act_feeling": "실력이 늘었다", "act_plan": "매일 1회분"}}
r = c.post("/api/journals", json=body, headers=SH)
chk("저장", r.status_code == 200, r.text[:200])
jid = r.json()["id"]
d = c.get(f"/api/journals/{jid}", headers=SH).json()
chk("읽기", d["kind"] == "activity" and d["content"]["act_result"] == "42문제 맞힘", str(d)[:200])
c.post("/api/journals", json={"kind": "diary", "entry_date": "2026-11-20", "title": "체육대회", "content": {}}, headers=SH)
lst = c.get("/api/journals", params={"kind": "activity"}, headers=SH).json()
chk("외부활동만 거르기", [x["id"] for x in lst] == [jid] and lst[0]["kind_label"] == "외부활동/학습일지", str(lst)[:200])
chk("전체엔 둘 다", len(c.get("/api/journals", headers=SH).json()) == 2)
chk("모르는 종류 저장 거절", c.post("/api/journals", json={**body, "kind": "club"}, headers=SH).status_code == 422)

print("[4] 자소서 재료 변환")
res = ai.build_resume("activity", body["content"])
text = str(res)
chk("활동 칸 내용이 들어감", "전기기능사" in text and "42문제" in text, text[:200])

print(f"\n===== {sum(OK)}/{len(OK)} 통과 =====")
sys.exit(0 if all(OK) else 1)
