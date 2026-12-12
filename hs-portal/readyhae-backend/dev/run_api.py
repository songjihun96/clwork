"""준비해 API 개발 실행 — dev/run_udj.py(8010)와 짝을 이룬다.

    ..\..\video\school-demo\.venv\Scripts\python.exe dev\run_api.py      # http://127.0.0.1:8400
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = HERE / "data"
DATA.mkdir(parents=True, exist_ok=True)

os.environ.setdefault("ENV", "development")
os.environ.setdefault("SECRET_KEY", "readyhae-dev-api-only-secret-key-0000000000")
os.environ.setdefault("PARTNER_SECRET", "readyhae-dev-partner-secret")
os.environ.setdefault("UDJ_API_BASE", "http://127.0.0.1:" + os.getenv("UDJ_DEV_PORT", "8010"))
os.environ.setdefault("READYHAE_DB_FILE", str(DATA / "readyhae-dev.db"))
os.environ.setdefault("MEDIA_ROOT", str(DATA / "media"))
os.environ.setdefault("MAIL_OUTBOX_DIR", str(DATA / "outbox"))
# FCM_SERVICE_ACCOUNT_FILE 을 주면 실제 푸시를 보내고, 아니면 dev/data/push/push.jsonl 에 적는다
if not os.getenv("FCM_SERVICE_ACCOUNT_FILE"):
    os.environ.setdefault("PUSH_OUTBOX_DIR", str(DATA / "push"))
os.environ.setdefault("READYHAE_SITE_URL", "http://localhost:5177")
sys.path.insert(0, str(ROOT))

if __name__ == "__main__":
    import uvicorn
    from app.main import app  # noqa: E402

    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("READYHAE_DEV_PORT", "8400")), log_level="info")
