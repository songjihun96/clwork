# -*- coding: utf-8 -*-
"""플랜 세 가지로 줄이기(2026-11-29) 검사.

예전 플래티넘이 이름만 '프리미엄'이 되고 예전 프리미엄은 없어진다.
  (1) 플래티넘 학교·주문·지급 기록·끝난 흔적이 프리미엄으로 옮겨진다
  (2) 예전 프리미엄 학교는 그대로 프리미엄(= 새 혜택)이다
  (3) 관리자가 저장한 플래티넘 가격·혜택이 프리미엄 것이 되고, 예전 프리미엄 설정은 사라진다
  (4) 두 번 돌려도 새 프리미엄 설정이 지워지지 않는다
  (5) 플랜 목록 API 에 무료·베이직·프리미엄 세 가지만 나온다
실행:  cd backend && python tests/plan_merge.py
"""
import json
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "udj_plan_merge_test.db")
os.environ["UDJ_FREE_ALL_UNTIL"] = "off"   # 플랜별 동작 시험(2027-12-31까지 모두 무료는 preview.py (18)에서 따로)
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ.setdefault("PARTNER_SECRET", "test-partner-secret")
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from datetime import date, timedelta  # noqa: E402

from sqlalchemy import text  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app import models  # noqa: E402,F401

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


# ── 운영 DB 흉내: 서버가 새 코드로 뜨기 전, 'platinum' 이 남아 있는 상태 ──
Base.metadata.create_all(bind=engine)
end = date.today() + timedelta(days=90)
from app.database import SessionLocal as _S  # noqa: E402
from app.models import Coed as _C, Plan as _P, PlanGrant as _G, PlanOrder as _O, School as _Sc  # noqa: E402
_db = _S()


def school(name, plan_text, expired_from=""):
    s = _Sc(name=name, category="특성화고", region="경기", address="수원", coed=_C.coed, phone="031",
            plan=_P.basic, plan_expires_at=end if plan_text != "free" else None,
            is_visible=True, plan_expired_from=expired_from)
    _db.add(s)
    _db.commit()
    return s.id


PT = school("플래티넘고", "platinum")
PR = school("프리미엄고", "premium")
FR = school("끝난학교", "free", expired_from="platinum")
_db.add(_O(school_id=PT, plan=_P.basic, months=12, amount=3588000))
_db.add(_G(school_id=PT, plan=_P.basic, months=6, starts_on=date.today(), expires_on=end, reason="시범"))
_db.commit()
_db.close()
end = end.isoformat()
# Plan 에 platinum 이 없으니 글자로 바로 넣어 옛 DB 를 흉내 낸다.
with engine.begin() as conn:
    conn.execute(text("UPDATE schools SET plan = 'platinum' WHERE id = :i"), {"i": PT})
    conn.execute(text("UPDATE schools SET plan = 'premium' WHERE id = :i"), {"i": PR})
    conn.execute(text("UPDATE schools SET plan = 'free' WHERE id = :i"), {"i": FR})
    conn.execute(text("UPDATE plan_orders SET plan = 'platinum'"))
    conn.execute(text("UPDATE plan_grants SET plan = 'platinum'"))
    for k, v in {
        "plan_price_premium": "249000",
        "plan_price_platinum": "310000",
        "plan_price_year_premium": "2400000",
        "plan_perks_premium": json.dumps(["events"]),
        "plan_perks_platinum": json.dumps(["search_top", "events", "briefing", "admission_stats"]),
    }.items():
        conn.execute(text("INSERT INTO settings (key, value) VALUES (:k, :v)"), {"k": k, "v": v})

# ── 새 코드로 서버가 뜬다(가져오기만으로 옮기기가 돈다) ──
from fastapi.testclient import TestClient  # noqa: E402

from app import main  # noqa: E402
from app.auth import create_access_token, hash_password  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.models import Plan, PlanGrant, PlanOrder, Role, School, Setting, User  # noqa: E402

print("=== 1~2. 플랜 값 옮기기 ===")
db = SessionLocal()
chk("Plan 은 세 가지", [p.value for p in Plan] == ["free", "basic", "premium"])
chk("플래티넘 학교 → 프리미엄", db.get(School, PT).plan == Plan.premium)
chk("남은 기간 그대로", str(db.get(School, PT).plan_expires_at) == end)
chk("예전 프리미엄 학교 → 프리미엄", db.get(School, PR).plan == Plan.premium)
chk("끝난 흔적도 프리미엄", db.get(School, FR).plan_expired_from == "premium")
chk("주문 기록 → 프리미엄", db.query(PlanOrder).one().plan == Plan.premium)
chk("지급 기록 → 프리미엄", db.query(PlanGrant).one().plan == Plan.premium)

print("=== 3. 설정 옮기기 ===")


def setting(k):
    row = db.query(Setting).filter(Setting.key == k).first()
    return row.value if row else None


chk("월 가격 = 예전 플래티넘 저장값", main.get_plan_price(db, Plan.premium) == 310000,
    str(main.get_plan_price(db, Plan.premium)))
chk("예전 프리미엄 연 가격은 사라짐 → 월 × 12",
    main.get_plan_price_year(db, Plan.premium) == 310000 * 12,
    str(main.get_plan_price_year(db, Plan.premium)))
chk("플래티넘 설정 키는 남지 않음", setting("plan_price_platinum") is None
    and setting("plan_perks_platinum") is None)
keys = set(main.get_plan_perk_keys(db, Plan.premium))
# briefing 은 2026-11-29 events 로 합쳐져 읽을 때 events 가 된다.
chk("혜택 = 예전 플래티넘 저장값", {"search_top", "events", "admission_stats"} <= keys
    and "briefing" not in keys, str(keys))
chk("옮겼다는 표시", setting(main.PLAN_MERGE_MARK) is not None)
db.close()

print("=== 4. 두 번 돌려도 그대로 ===")
db = SessionLocal()
db.query(Setting).filter(Setting.key == "plan_price_premium").one().value = "320000"
db.commit()
db.close()
main._merge_platinum_into_premium()
db = SessionLocal()
chk("관리자가 새로 정한 프리미엄 가격이 남음", main.get_plan_price(db, Plan.premium) == 320000,
    str(main.get_plan_price(db, Plan.premium)))
db.close()

print("=== 5. 플랜 목록 ===")
db = SessionLocal()
adm = User(email="a@t.kr", password_hash=hash_password("p1234567"), name="관리자", role=Role.admin)
sco = User(email="s@t.kr", password_hash=hash_password("p1234567"), name="학교",
           role=Role.school, school_id=PT)
db.add_all([adm, sco])
db.commit()
AH = {"Authorization": "Bearer " + create_access_token(adm)}
c = TestClient(main.app)
r = c.get("/api/admin/plan-prices", headers=AH)
chk("관리자 플랜 가격 목록 세 가지", r.status_code == 200 and [p["plan"] for p in r.json()] ==
    ["free", "basic", "premium"], r.text[:200])
r = c.get(f"/api/admin/schools/{PT}/plan-status", headers=AH)
chk("학교 플랜 상태 = 프리미엄", r.status_code == 200 and r.json()["plan_label"] == "프리미엄", r.text[:200])
r = c.patch("/api/admin/plan-perks/platinum", headers=AH, json={"reset": True})
chk("platinum 주소는 이제 없음(422)", r.status_code == 422, str(r.status_code))
db.close()

print(f"\n===== {sum(OK)}/{len(OK)} 통과 =====")
if sum(OK) != len(OK):
    sys.exit(1)
