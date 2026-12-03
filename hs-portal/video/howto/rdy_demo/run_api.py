"""준비해 사용법 영상 촬영용 API(8410) — readyhae-backend/dev/run_api.py 를 그대로 쓰되 DB·파일은 이 폴더의 복사본(data/)."""
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
SRC = HERE.parents[2] / "readyhae-backend" / "dev" / "run_api.py"
os.environ.update({
    "UDJ_DEV_PORT": "8810", "READYHAE_DEV_PORT": "8410",
    "READYHAE_DB_FILE": str(DATA / "readyhae-dev.db"), "MEDIA_ROOT": str(DATA / "media"),
    "MAIL_OUTBOX_DIR": str(DATA / "outbox"), "PUSH_OUTBOX_DIR": str(DATA / "push"),
})
os.environ.pop("FCM_SERVICE_ACCOUNT_FILE", None)
exec(compile(SRC.read_text(encoding="utf-8"), str(SRC), "exec"), {"__file__": str(SRC), "__name__": "__main__"})
