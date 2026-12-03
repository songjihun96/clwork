"""설명회·참가 행사 혜택 합치기(2026-11-29) 검사.

확인할 것: (1) 카탈로그에 혜택이 하나(events)만 있고 이름이 바뀌었다,
(2) 예전에 briefing 만 켜 두고 저장한 플랜도 합친 혜택이 켜져 설명회·참가 행사를
모두 등록할 수 있다, (3) 둘 다 꺼진 플랜은 둘 다 막힌다,
(4) 관리자가 다시 저장하면 briefing 이 남지 않는다,
(5) 기간 정지된 학교는 검색 순서에서 무료와 같다.
"""
import os, sys, json
os.environ["UDJ_FREE_ALL_UNTIL"] = "off"   # 플랜별 동작 시험(2027-12-31까지 모두 무료는 preview.py (18)에서 따로)
os.environ["DATABASE_URL"] = "sqlite:////tmp/plan_events_merge.db"; os.environ["SECRET_KEY"] = "x"
os.environ["PARTNER_SECRET"] = "test-partner-secret"

if os.path.exists("/tmp/plan_events_merge.db"):
    os.remove("/tmp/plan_events_merge.db")
sys.path.insert(0, ".")
from fastapi.testclient import TestClient
from app import main
from app.main import app
from app.database import SessionLocal
from app.models import *
from app.auth import hash_password, create_access_token
from datetime import date, timedelta

OK = []
def chk(n, c, e=""):
    OK.append(bool(c)); print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


print("=== 1. 카탈로그 ===")
keys = [k for k, _ in main.PERK_CATALOG]
chk("briefing 키 없음", "briefing" not in keys, str(keys))
chk("합친 이름", main.PERK_LABEL["events"] == "학교 설명회·참가 행사 일정 등록")
chk("메인 기사 우선 노출", main.PERK_LABEL["article_priority"] == "메인 기사 우선 노출")

db = SessionLocal()
# 운영과 같은 모양: 관리자가 예전에 저장한 값 — 베이직은 설명회만, 무료는 아무것도
for plan, saved in ((Plan.basic, ["briefing"]), (Plan.free, [])):
    db.add(Setting(key=f"plan_perks_{plan.value}", value=json.dumps(saved)))
    db.add(Setting(key=f"plan_perks_known_{plan.value}", value=json.dumps(sorted(main.LEGACY_PERK_KEYS))))
sb = School(name="베이직고등학교", category="특성화고", region="경기", address="수원시",
            coed=Coed.coed, plan=Plan.basic, is_visible=True, phone="031-000-0000")
sf = School(name="무료고등학교", category="특성화고", region="경기", address="용인시",
            coed=Coed.coed, plan=Plan.free, is_visible=True, phone="031-000-0001")
db.add(sb); db.add(sf); db.commit(); db.refresh(sb); db.refresh(sf)
ub = User(email="b@t.kr", password_hash=hash_password("p1234567"), name="베이직 담당",
          role=Role.school, school_id=sb.id)
uf = User(email="f@t.kr", password_hash=hash_password("p1234567"), name="무료 담당",
          role=Role.school, school_id=sf.id)
adm = User(email="a@t.kr", password_hash=hash_password("p1234567"), name="관리자", role=Role.admin)
db.add_all([ub, uf, adm]); db.commit(); [db.refresh(u) for u in (ub, uf, adm)]
HB = {"Authorization": f"Bearer {create_access_token(ub)}"}
HF = {"Authorization": f"Bearer {create_access_token(uf)}"}
HA = {"Authorization": f"Bearer {create_access_token(adm)}"}
db.close()
c = TestClient(app)
D = (date.today() + timedelta(days=10)).isoformat()


def add(h, kind):
    return c.post("/api/school-admin/events", json={
        "kind": kind, "title": "일정", "start_date": D}, headers=h)


print("=== 2. 예전 '설명회만' 저장값 → 합친 혜택 켜짐 ===")
db = SessionLocal()
bk = main.get_plan_perk_keys(db, Plan.basic)
db.close()
# 2026-12-01 학교 미리보기 혜택(pv_*)은 저장 당시 몰랐던 키라 베이직 기본값대로 켜진다
chk("베이직 = events", [k for k in bk if not k.startswith("pv_")] == ["events"], str(bk))
for kind in ("briefing", "admission"):
    r = add(HB, kind)
    chk(f"베이직 {kind} 등록", r.status_code == 200, str(r.json())[:150])
p = c.get("/api/school-admin/profile", headers=HB).json()
chk("학교 화면 혜택 문구", p["my_perks"][0] == "학교 설명회·참가 행사 일정 등록", str(p["my_perks"]))

print("=== 3. 꺼진 플랜은 둘 다 막힘 ===")
for kind in ("briefing", "admission"):
    r = add(HF, kind)
    chk(f"무료 {kind} 막힘", r.status_code == 403 and "설명회·참가 행사" in r.json()["detail"],
        f"{r.status_code} {r.text[:120]}")

print("=== 4. 플랜 목록·다시 저장 ===")
m = c.get("/api/meta").json()
cat = [x.get("key") for x in m.get("perk_catalog", [])]
chk("meta 카탈로그에 briefing 없음", cat and "briefing" not in cat and "events" in cat, str(cat))
r = c.patch("/api/admin/plan-perks/basic", headers=HA, json={"keys": ["events", "briefing"]})
chk("관리자 저장", r.status_code == 200, r.text[:150])
db = SessionLocal()
row = db.query(Setting).filter(Setting.key == "plan_perks_basic").first()
chk("저장값에 briefing 안 남음", json.loads(row.value) == ["events"], row.value)
db.close()

print("=== 5. 기간 정지된 프리미엄은 검색 순서도 무료와 같다 ===")
db = SessionLocal()
for n in ("가프리미엄고등학교", "하정지고등학교"):
    db.add(School(name=n, category="특성화고", region="경기", address="수원시",
                  coed=Coed.coed, plan=Plan.premium, is_visible=True, phone="031-000-0009"))
db.commit()
db.query(School).filter(School.name == "하정지고등학교").update({"plan_paused": True})
db.commit()
db.close()
names = [x["name"] for x in c.get("/api/schools", params={"size": 50}).json()["items"]]
chk("정상 프리미엄이 맨 앞", names[:1] == ["가프리미엄고등학교"], str(names))
chk("정지된 프리미엄은 무료 학교들과 이름순(맨 뒤)", names[-1] == "하정지고등학교",
    str(names))
db = SessionLocal()
db.query(School).filter(School.name == "하정지고등학교").update({"plan_paused": False})
db.commit(); db.close()
names = [x["name"] for x in c.get("/api/schools", params={"size": 50}).json()["items"]]
chk("정지 풀면 다시 위로", names[:2] == ["가프리미엄고등학교", "하정지고등학교"], str(names))

print(f"===== {sum(OK)}/{len(OK)} 통과 =====")
sys.exit(0 if all(OK) else 1)
