"""python -m guardian_monitor check  — 서비스 서버에서 연결 시험(환경 변수 그대로 사용, 비밀값은 출력하지 않음)."""
import json
import sys

from . import send_test_event
from .config import Config

if __name__ == "__main__":
    if (sys.argv[1:] or ["check"])[0] != "check":
        print("사용: python -m guardian_monitor check")
        sys.exit(2)
    cfg = Config.from_env()
    res = send_test_event()
    print(json.dumps({"ingest_url": cfg.ingest_url or None, "key_id_set": bool(cfg.key_id),
                      "secret_set": bool(cfg.key_secret), **res}, ensure_ascii=False))
    sys.exit(0 if res["ok"] else 1)
