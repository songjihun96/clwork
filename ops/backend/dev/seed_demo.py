"""개발용 예시 데이터. 실제 서버 데이터가 아니다(이름·메일은 지어낸 것).

  set OPS_DATA_DIR=data-dev & set OPS_SMS_DRY=1 & .venv\\Scripts\\python dev\\seed_demo.py
대표 관리자 번호 01000000001 — 로그인 인증번호는 data-dev/sms-dry.log 에 찍힌다.
"""
import os
import random
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("OPS_DATA_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data-dev"))
os.environ.setdefault("OPS_SMS_DRY", "1")
os.environ.setdefault("OPS_PUSH_DRY", "1")

from app import core, ingest  # noqa: E402

random.seed(3)
now = datetime.now(timezone.utc)
iso = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731

if not core.q1("SELECT 1 FROM users WHERE phone='01000000001'"):
    core.ex("INSERT INTO users(name, phone, role, created_at) VALUES('시험 대표', '01000000001', 'owner', ?)", core.iso())
    core.ex("INSERT INTO users(name, phone, role, created_at) VALUES('시험 선생님', '01000000002', 'member', ?)", core.iso())

# 14일 방문·가입
for i in range(14):
    day = (datetime.now(core.KST) - timedelta(days=13 - i)).strftime("%Y-%m-%d")
    for pid, base in (("udj", 120), ("diary", 60), ("readyhae", 40), ("udlms", 25), ("gangsa", 15), ("work", 8), ("cs", 5), ("univ", 30), ("mail", 3)):
        v = int(base * random.uniform(0.6, 1.4))
        core.ex("INSERT OR REPLACE INTO traffic_daily VALUES(?,?,?,?,?,?,?)", day, pid, v * 12, random.randint(0, 3), v, v * 3, v)
        core.ex("INSERT OR REPLACE INTO stats_daily VALUES(?,?,?,?)", day, pid, "users_today", random.randint(0, 6))

# 지난 24시간 서버 샘플
for k in range(144):
    t = iso(now - timedelta(minutes=10 * (143 - k)))
    for sid in ("A", "B"):
        core.ex("INSERT INTO samples VALUES(?,?,?,?,?,?,?)", t, sid, round(random.uniform(5, 35) + (20 if 60 < k < 70 else 0), 1),
                round(random.uniform(38, 48), 1), 73 if sid == "A" else 15, round(random.uniform(0.1, 1.2), 2), 1)


def rep(sid, units, extra):
    r = {"server": sid, "label": sid, "host": "demo", "agent_version": "1.0", "at": iso(now),
         "system": {"cpu": 14.2, "mem_pct": 43.1, "swap_pct": 2, "load1": 0.4, "load5": 0.5, "cores": 2, "uptime_h": 900,
                    "disks": [{"mount": "/", "pct": 73.0 if sid == "A" else 15.0, "free_gb": 14 if sid == "A" else 41, "total_gb": 50}]},
         "units": units, "probes": [], "mailq": {"ok": True, "count": 1, "deferred": 0} if sid == "A" else None,
         "errors": [], "mails": [], "traffic": {"days": {}, "recent": {}}}
    r.update(extra)
    return r


A_units = [{"unit": u, "name": n, "platform": p, "state": "active", "ok": True} for u, n, p in (
    ("udt-backend", "UDJ 서버", "udj"), ("diary-backend", "기록해 서버", "diary"), ("readyhae-backend", "준비해 서버", "readyhae"),
    ("work-backend", "우리업무 서버", "work"), ("nginx", "nginx(웹 입구)", ""), ("postgresql@14-main", "PostgreSQL(DB)", ""))]
B_units = [{"unit": "lms-api", "name": "udlms 서버", "platform": "udlms", "state": "active", "ok": True},
           {"unit": "gangsa-api", "name": "강사잇다 서버", "platform": "gangsa", "state": "active", "ok": True}]
certs = [{"name": "diary.ggm.kr", "expires": iso(now + timedelta(days=61)), "days_left": 61.2},
         {"name": "readyhae.ggm.kr", "expires": iso(now + timedelta(days=12)), "days_left": 12.4}]
mails = [
    {"uid": "demo1", "box": "contact@diary.ggm.kr", "from": "\"예시 선생님\" <teacher@example.com>", "to": "contact@diary.ggm.kr",
     "subject": "학교 이용권 견적 문의", "date": iso(now - timedelta(minutes=30)), "received": iso(now - timedelta(minutes=29)),
     "body": "안녕하세요. (예시 메일) 내년 2학년 120명 기준 견적을 받고 싶습니다.\n\n감사합니다.", "attachments": [], "spam": False,
     "auto": False, "read_in_box": False, "initial": True},
    {"uid": "demo2", "box": "contact@udjschool.ggm.kr", "from": "예시 <noreply@example.com>", "to": "contact@udjschool.ggm.kr",
     "subject": "회의 자료 보내드립니다", "date": iso(now - timedelta(hours=5)), "received": iso(now - timedelta(hours=5)),
     "body": "(예시) 첨부 확인 부탁드립니다.", "attachments": ["자료.pdf"], "spam": False, "auto": False, "read_in_box": False, "initial": True},
]
errs = [{"sig": "demo-keyerror", "unit": "diary-backend", "platform": "diary", "title": "KeyError: 'school_id'",
         "where": "main.py:5120 export_journals", "at": iso(now - timedelta(minutes=12)), "count": 3,
         "sample": "Traceback (most recent call last):\n  File \"/root/hs-portal/diary-backend/app/main.py\", line 5120, in export_journals\n    sid = row['school_id']\nKeyError: 'school_id'"}]
stats_a = [{"platform": "udj", "values": {"users_total": 89, "users_today": 2, "students": 64, "posts_today": 3}},
           {"platform": "diary", "values": {"users_total": 32, "users_today": 1, "logins_today": 9, "journals_today": 14, "journals_total": 480, "posts_today": 2}},
           {"platform": "readyhae", "values": {"users_total": 27, "users_today": 0, "logins_today": 6, "questions_today": 1, "posts_today": 0}}]
tasks_a = [{"platform": "diary", "kind": "dev_inquiry", "label": "개발자에게 보내기", "category": "request", "link": "https://diary.ggm.kr/admin",
            "rows": [{"id": 1, "title": "(예시) 일지 PDF가 안 받아져요", "sub": "예시 선생님 · 예시고", "created_at": iso(now - timedelta(hours=3))}]},
           {"platform": "diary", "kind": "contact", "label": "문의하기", "category": "request", "link": "https://diary.ggm.kr/admin",
            "rows": [{"id": 2, "title": "[이용권·결제] (예시)박학부모(비회원)", "sub": "010-0000-0000 · (예시) 1년권 환불 되나요?", "created_at": iso(now - timedelta(minutes=40))}]},
           {"platform": "readyhae", "kind": "license_app", "label": "이용권 신청", "category": "request", "link": "",
            "rows": [{"id": 9, "title": "(예시) 예시공업고 · 담당자", "sub": "인원제 · 80명", "created_at": iso(now - timedelta(days=1))}]},
           {"platform": "udj", "kind": "school_inquiry", "label": "학교 문의(학교가 답함)", "category": "school_qna", "link": "",
            "rows": [{"id": 4, "title": "(예시) 예시고 · 학부모", "sub": "기숙사 있나요?", "created_at": iso(now - timedelta(days=2))}]}]
ingest.process_report("A", rep("A", A_units, {"certs": certs, "backups": [
    {"name": "UDJ DB", "platform": "udj", "age_h": 9.1, "max_age_h": 26, "size_kb": 5120, "file": "udt_demo.sql.gz", "ok": True}],
    "mails": mails, "errors": errs, "stats": stats_a, "tasks": tasks_a, "stats_problems": []}))
ingest.process_report("B", rep("B", B_units, {"certs": [], "backups": [
    {"name": "udlms DB", "platform": "udlms", "age_h": 170.5, "max_age_h": 26, "size_kb": 1180, "file": "pre-deploy.dump", "ok": False}],
    "stats": [{"platform": "udlms", "values": {"users_total": 41, "users_today": 0, "tenants_active": 4}}], "tasks": [], "stats_problems": []}))
# 회원 목록(2026-11-30) — 지어낸 예시 계정
FN = "김이박최정강조윤장임한오서신권황안송류전"
GN = ["민준", "서연", "도윤", "하은", "시우", "지유", "예준", "수아", "주원", "지아", "하준", "윤서"]
SCH = ["(예시)한빛공고", "(예시)바다마이스터고", "(예시)푸른디자인고", ""]
udj_rows, diary_rows, ready_rows = [], [], []
for i in range(1, 61):
    made = now - timedelta(days=random.uniform(0, 60), minutes=random.randint(0, 600))
    name = random.choice(FN) + random.choice(GN)
    kind = random.choice(["udj", "udj", "diary", "diary", "readyhae", "readyhae", "school"])
    role = "school" if kind == "school" else "student"
    school = random.choice(SCH[:3]) if role == "school" else random.choice(SCH)
    udj_rows.append({"uid": i, "email": f"user{i}@example.com", "name": name if role != "school" else school.replace("(예시)", "") + " 담당",
                     "role": role, "school": school, "active": i % 23 != 0, "suspended_until": None,
                     "created_at": iso(made), "consent_at": None, "wait_guardian": i % 29 == 0})
    if kind in ("diary", "readyhae"):
        row = {"uid": i, "role": "student", "school": school, "created_at": iso(made + timedelta(seconds=2)),
               "last_login_at": iso(now - timedelta(hours=random.uniform(1, 200)))}
        (diary_rows if kind == "diary" else ready_rows).append(row)
    elif kind == "udj" and random.random() < 0.4:
        diary_rows.append({"uid": i, "role": "student", "school": school, "created_at": iso(made + timedelta(days=3)),
                           "last_login_at": iso(now - timedelta(hours=5))})
lms_rows = [{"uid": 100 + i, "login_id": f"lms{i}", "email": f"lms{i}@example.com", "name": random.choice(FN) + random.choice(GN),
             "status": "active", "platform_admin": False, "tenant": random.choice(["(예시)우리 아카데미", "(예시)코딩 교실"]),
             "roles": "학습자", "created_at": iso(now - timedelta(days=random.uniform(0, 30))), "last_login_at": None,
             "withdrawn_at": None} for i in range(8)]
gangsa_rows = [{"uid": 200 + i, "email": f"gs{i}@example.com", "role": random.choice(["teacher", "instructor"]),
                "name": random.choice(FN) + random.choice(GN), "school": "", "verify": "pending", "email_verified": True,
                "suspended": False, "deleted": False, "created_at": iso(now - timedelta(days=random.uniform(0, 10))),
                "last_login_at": None} for i in range(5)]
from app import accounts  # noqa: E402
accounts.ingest([{"source": "udj", "rows": udj_rows}, {"source": "diary", "rows": diary_rows},
                 {"source": "readyhae", "rows": ready_rows}, {"source": "udlms", "rows": lms_rows},
                 {"source": "gangsa", "rows": gangsa_rows}], [])
# 영업 지표(2026-11-30) — 지어낸 예시 학교
from app import sales  # noqa: E402
REG = ["경기", "서울", "부산", "경북", "전남", "충남"]
CAT = ["특성화고", "특성화고", "특성화고", "마이스터고", "종합고"]
today = datetime.now(core.KST).date()
dd = lambda n: (today + timedelta(days=n)).isoformat()  # noqa: E731
udj_s, diary_s, ready_s = [], [], []
for i in range(1, 41):
    plan = "premium" if i in (1, 2, 3) else ("basic" if i in (4, 5) else "free")
    v30 = int(random.expovariate(1 / 40)) if i % 3 else 0
    udj_s.append({"sid": i, "name": f"(예시){random.choice(['한빛', '푸른', '바다', '새솔', '가온', '누리', '미래', '한결'])}{i}고",
                  "region": random.choice(REG), "category": random.choice(CAT), "phone": f"031-000-{i:04d}", "website": "",
                  "visible": True, "plan": plan, "plan_expires": dd(random.choice([20, 45, 200])) if plan != "free" else None,
                  "plan_expired": dd(-50) if i in (6, 7) else None, "plan_expired_from": "basic" if i in (6, 7) else "",
                  "plan_free": i == 5, "plan_paused": False, "views_total": v30 * 6, "views30": v30,
                  "views_prev30": int(v30 * random.uniform(0.5, 1.2)), "search30": v30 * 4, "quiz30": v30 // 8,
                  "favs": random.randint(0, 4), "favs30": random.randint(0, 1), "inq30": 1 if i in (9, 12) else 0,
                  "inq365": 2, "inq_open": 3 if i == 2 else 0, "material_subs": random.randint(0, 2),
                  "accounts": 1 if i <= 10 else 0, "verified": random.randint(0, 8), "paid_total": 0,
                  "last_paid_at": None, "has_intro": i % 4 != 0, "has_depts": True})
    if i in (1, 2, 8, 11, 14):
        seats = 60 if i in (1, 2) else 0
        diary_s.append({"sid": i, "name": udj_s[-1]["name"], "students": random.randint(3, 40), "active30": random.randint(0, 20),
                        "staff": 1, "journals30": random.randint(0, 80), "seats_active": seats, "seats_total": seats or (30 if i == 8 else 0),
                        "seat_expires_at": iso(now + timedelta(days=150 if seats else -30)), "holders": 50 if i == 1 else (8 if seats else 0),
                        "paid_total": 0, "personal_paid": 1 if i == 11 else 0})
    if i in (1, 3, 15):
        ready_s.append({"rid": i, "sid": i, "name": udj_s[-1]["name"], "field": "공업", "period_start": dd(-100),
                        "period_end": dd(30 if i == 3 else (-20 if i == 15 else 250)), "plan": "flat", "seats": None,
                        "students": random.randint(4, 30), "active30": random.randint(0, 10), "teachers": 2,
                        "paid_total": 0, "apps_open": 0})
demand = [{"region": f"{r}도 예시시" if r in ("경기", "경북", "전남", "충남") else f"{r}특별시", "axis": ax,
           "n30": random.randint(0, 9), "n90": random.randint(10, 40)} for r in REG for ax in ("IT", "TECH", "DESIGN")]
sales.ingest([{"source": "udj_schools", "rows": udj_s}, {"source": "diary_schools", "rows": diary_s},
              {"source": "readyhae_schools", "rows": ready_s},
              {"source": "readyhae_apps", "rows": [{"id": 1, "sid": None, "name": "(예시)새솔중", "region": "경기",
                                                    "plan": "per_student", "students": 80, "amount": 400000,
                                                    "status": "received", "created_at": iso(now - timedelta(days=1))}]},
              {"source": "udj_demand", "rows": demand}], [])
print("예시 데이터 넣음:", core.DB_PATH)
