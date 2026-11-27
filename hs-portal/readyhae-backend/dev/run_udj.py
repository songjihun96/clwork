"""준비해 개발용 UDJ 계정 서버 — 실제 backend/app 코드를 그대로 쓰고 DB 만 개발용 SQLite 로 바꾼다.

    ..\..\video\school-demo\.venv\Scripts\python.exe dev\run_udj.py      # http://127.0.0.1:8010

- 운영 DB·운영 서버와 무관하다. DB: readyhae-backend/dev/data/udj-dev.db
- 메일은 보내지 않고 dev/data/outbox 에 .eml 로 저장한다.
- 처음 켤 때 가상 학교 3곳과 운영자 계정(admin@readyhae.test)을 만든다.
  비밀번호는 dev/data/dev_accounts.json 에 적힌다(개발용 값).
"""
import json
import os
import secrets
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
BACKEND = HERE.parents[1] / "backend"
DB_FILE = DATA / "udj-dev.db"
PORT = int(os.getenv("UDJ_DEV_PORT", "8010"))

os.environ.setdefault("ARTICLE_CRAWL_HOURS", "0")
os.environ.setdefault("ENV", "development")
os.environ.setdefault("SECRET_KEY", "readyhae-dev-udj-only-secret-key-000000000")
os.environ.setdefault("PARTNER_SECRET", "readyhae-dev-partner-secret")
sys.path.insert(0, str(BACKEND))

SCHOOLS = [
    # 실제 학교가 아닌 가상 학교(개발용). 학과 이름은 흔한 직업계고 학과로 채웠다.
    {"name": "가상공업고등학교", "category": "특성화고", "region": "경기", "address": "경기도 가상시 가상로 12",
     "phone": "031-000-1234", "website": "https://example.com/virtual-tech", "foundation": "공립",
     "departments": "기계과\n전기과\n전자과\n컴퓨터소프트웨어과", "student_count": 612, "employment_rate": 41.0},
    {"name": "가상마이스터고등학교", "category": "마이스터고", "region": "충남", "address": "충청남도 가상군 가상길 7",
     "phone": "041-000-5678", "website": "https://example.com/virtual-meister", "foundation": "국립",
     "departments": "스마트전기과\n에너지설비과", "student_count": 288, "employment_rate": 87.0, "dormitory": True},
    {"name": "가상정보산업고등학교", "category": "특성화고", "region": "부산", "address": "부산광역시 가상구 가상대로 301",
     "phone": "051-000-2468", "website": "https://example.com/virtual-info", "foundation": "사립",
     "departments": "컴퓨터소프트웨어과\n회계금융과\n디자인과", "student_count": 534, "employment_rate": 46.0},
]


def patch_engine():
    from sqlalchemy import create_engine
    import app.database as database

    DATA.mkdir(parents=True, exist_ok=True)
    database.engine = create_engine(f"sqlite:///{DB_FILE}", connect_args={"check_same_thread": False})
    database.SessionLocal.configure(bind=database.engine)


def patch_mailer():
    from email.message import EmailMessage
    from datetime import datetime
    import app.mailer as mailer

    for k, v in {"SMTP_HOST": "outbox.local", "SMTP_FROM": "noreply@example.com", "SMTP_PASSWORD": "x"}.items():
        os.environ.setdefault(k, v)
    outbox = DATA / "outbox"
    outbox.mkdir(parents=True, exist_ok=True)

    def save(cfg, to_addr, subject, body, from_name="", attachments=None, reply_to=None):
        m = EmailMessage()
        m["From"], m["To"], m["Subject"] = f"{from_name} <{cfg.sender}>", to_addr, subject
        m.set_content(body)
        (outbox / (datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".eml")).write_bytes(bytes(m))
        return True, ""

    mailer.send_email = save


def seed():
    from app.auth import hash_password
    from app.database import SessionLocal
    from app.models import Role, School, User

    db = SessionLocal()
    try:
        if db.query(School).filter(School.name == SCHOOLS[0]["name"]).first():
            return
        for i, s in enumerate(SCHOOLS):
            db.add(School(atpt_code="", school_code=f"DEV{i + 1:04d}", **s))
        accounts = {}
        pw = secrets.token_urlsafe(10)
        db.add(User(email="admin@readyhae.test", password_hash=hash_password(pw), name="준비해 운영자",
                    role=Role.admin, is_active=True))
        accounts["admin"] = {"email": "admin@readyhae.test", "password": pw}
        db.commit()
        (DATA / "dev_accounts.json").write_text(json.dumps(accounts, ensure_ascii=False, indent=1), encoding="utf-8")
    finally:
        db.close()


if __name__ == "__main__":
    patch_engine()
    patch_mailer()
    import uvicorn
    from app.main import app  # noqa: E402

    seed()
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
