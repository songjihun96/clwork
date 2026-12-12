"""기록해 영상 촬영용 계정 서버(UDJ) — 실제 backend/app 코드를 그대로 쓰되 DB 만 테스트 DB 로 바꿔 띄운다.

    ../../school-demo/.venv/Scripts/python.exe run_udj.py        # http://127.0.0.1:8801

기록해는 계정을 우리동네 직업계고 계정으로 쓰므로(partner API), 로그인하려면 이 서버가 있어야 한다.
- 운영 DB·운영 서버와 무관하다. DB 파일: data/udj.db
- 메일은 보내지 않고 data/outbox 에 저장한다. 기사 크롤러는 끈다.
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[2] / "backend"
DB_FILE = HERE / "data" / "udj.db"
PORT = 8801

os.environ.setdefault("ARTICLE_CRAWL_HOURS", "0")
os.environ.setdefault("ENV", "development")
os.environ["SECRET_KEY"] = "recordhae-video-demo-only-udj-secret-000000"
# 테스트 기록해 서버와만 맞춘 연동 키(운영 키와 무관)
os.environ["PARTNER_SECRET"] = "recordhae-video-demo-partner-secret"
sys.path.insert(0, str(BACKEND))


def patch_engine():
    from sqlalchemy import create_engine
    import app.database as database

    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    database.engine = create_engine(f"sqlite:///{DB_FILE}", connect_args={"check_same_thread": False})
    database.SessionLocal.configure(bind=database.engine)
    return database


def patch_mailer():
    import app.mailer as mailer
    outbox = HERE / "data" / "outbox"
    outbox.mkdir(parents=True, exist_ok=True)
    mailer.send_email = lambda *a, **k: (True, "")


if __name__ == "__main__":
    patch_engine()
    patch_mailer()
    import uvicorn
    from app.main import app  # noqa: E402  (engine 교체 뒤에 불러야 한다)

    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
