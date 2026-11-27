"""NCS 직업기초능력 해시태그 (ncs.py, 2026-10-31). AI 를 쓰지 않는다.

확인할 것:
  (1) 대표 사례에 맞는 능력이 붙고 근거 문장이 따라온다, 관련 없는 글·빈 일지는 안 붙는다, 최대 3개
  (2) 수업일지 '해결한/해결하지 못한 내용' 칸 → 문제해결능력
  (3) 목록·상세 응답에 ncs_tags(기존 칸은 그대로), 일지를 고치면 바로 다시 계산
  (4) 미리보기·요약은 학생만, 요약은 본인 일지만 센다, AI 를 부르지 않는다
실행:  cd diary-backend && python tests/ncs_tags.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "diary_ncs_tags.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from fastapi.testclient import TestClient  # noqa: E402

import tests._pass as _pass  # noqa: E402  일지도 이용권 필요(2026-11-22) — 시험 학생에게 체험을 준다
_pass.enable()
from app import llm, ncs  # noqa: E402
from app.auth import create_access_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Role, User  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


def labels(kind, title, content):
    return [t["label"] for t in ncs.tag(kind, title, content)]


print("=== 1. 분석 ===")
chk("10개 영역", len(ncs.competencies()) == 10 and ncs.competencies()[0]["hashtag"] == "#의사소통능력")
r = ncs.tag("lesson", "옴의 법칙", {"content": "멀티미터로 전압과 전류를 측정하고 저항 값을 계산했다."})
chk("측정·계산 → 수리능력(근거 문장)", r and r[0]["label"] == "수리능력" and "측정" in r[0]["evidence"], r)
chk("모둠·팀 → 대인관계능력", labels("diary", "계주", {"memorable": "모둠 친구들과 팀을 나눠 연습했다."})[:1] == ["대인관계능력"])
chk("발표·토론 → 의사소통능력", "의사소통능력" in labels("diary", "", {"memorable": "수행평가로 조별 발표를 하고 토론했다."}))
chk("현장실습·직무 → 조직이해능력", "조직이해능력" in labels("diary", "", {"memorable": "현장실습 회사에서 직무 설명을 들었다."}))
chk("책임·약속 → 직업윤리", "직업윤리" in labels("diary", "", {"lesson": "약속을 지키고 끝까지 책임지는 게 중요하다."}))
chk("관련 없는 글엔 안 붙음", labels("diary", "평범한 날", {"memorable": "점심이 맛있었다."}) == [])
chk("빈 일지엔 안 붙음", labels("lesson", "", {}) == [])
chk("약한 단서 하나로는 안 붙음(기준 2점)", labels("diary", "", {"memorable": "친구랑 이야기했다."}) == [])
many = {"content": "모둠 팀 협력 발표 토론 측정 계산 실습 회로 납땜 검색 코딩 목표 복습 책임 약속 현장실습 직무"}
chk("최대 3개", len(ncs.tag("lesson", "", many)) == 3)
r = ncs.tag("lesson", "", {"solved_problem": "if와 else 차이가 헷갈렸다.", "solved_process": "짝과 함께 값을 바꿔 실행해 봤다."})
chk("'해결한 내용' 칸 → 문제해결능력(칸 글이 근거)", r and r[0]["label"] == "문제해결능력" and r[0]["evidence"], r)
chk("날씨 같은 값은 보지 않음", labels("diary", "", {"weather": "회로 측정 계산"}) == [])

print("=== 2. API ===")
db = SessionLocal()
s1 = User(udj_user_id=1001, email="n1@example.com", name="가", role=Role.student, school_id=1)
s2 = User(udj_user_id=1002, email="n2@example.com", name="나", role=Role.student, school_id=1)
t1 = User(udj_user_id=1003, email="n3@example.com", name="다", role=Role.teacher, school_id=1)
db.add_all([s1, s2, t1]); db.commit()
H = {k: {"Authorization": f"Bearer {create_access_token(u)}"} for k, u in (("s", s1), ("o", s2), ("t", t1))}
c = TestClient(app)
CALLS = []
llm.requests.post = lambda *a, **k: CALLS.append(1)   # 불리면 안 된다
base = {"kind": "lesson", "entry_date": "2026-10-30", "title": "옴의 법칙", "subject": "전자회로", "teacher_name": ""}
jid = c.post("/api/journals", headers=H["s"], json={**base, "content": {"content": "멀티미터로 전압을 측정하고 계산했다."}}).json()["id"]
c.post("/api/journals", headers=H["o"], json={**base, "content": {"content": "모둠 팀 협력"}})
lst = c.get("/api/journals", headers=H["s"]).json()
chk("목록에 ncs_tags(기존 칸 유지)", lst[0]["ncs_tags"][0]["label"] == "수리능력" and "evidence" not in lst[0]["ncs_tags"][0]
    and {"id", "title", "resume_tags", "preview"} <= set(lst[0]))
d = c.get(f"/api/journals/{jid}", headers=H["s"]).json()
chk("상세에 근거 포함", d["ncs_tags"][0]["evidence"].startswith("멀티미터"))
c.put(f"/api/journals/{jid}", headers=H["s"], json={**base, "content": {"memorable": "", "content": "발표하고 토론했다."}})
chk("고치면 바로 다시 계산", c.get(f"/api/journals/{jid}", headers=H["s"]).json()["ncs_tags"][0]["label"] == "의사소통능력")
r = c.post("/api/ncs/preview", headers=H["s"], json={"kind": "diary", "title": "", "content": {"memorable": "팀 친구들과 협력했다."}})
chk("미리보기", r.status_code == 200 and r.json()[0]["label"] == "대인관계능력")
chk("미리보기는 학생만", c.post("/api/ncs/preview", json={"kind": "diary"}).status_code == 401
    and c.post("/api/ncs/preview", headers=H["t"], json={"kind": "diary"}).status_code == 403)
sm = c.get("/api/ncs/summary", headers=H["s"]).json()
chk("요약: 본인 일지만 셈", sm["journals"] == 1 and {i["key"]: i["count"] for i in sm["items"]}["communication"] == 1
    and {i["key"]: i["count"] for i in sm["items"]}["interpersonal"] == 0, sm)
chk("AI 를 부르지 않음", CALLS == [])
db.close()
print(f"\n===== {sum(OK)}/{len(OK)} 통과 =====")
sys.exit(0 if all(OK) else 1)
