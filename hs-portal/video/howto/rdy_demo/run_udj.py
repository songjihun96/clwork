"""준비해 사용법 영상 촬영용 계정 서버(8810) — readyhae-backend/dev/run_udj.py 를 그대로 쓰되 DB 만 이 폴더의 복사본(data/)을 쓴다.
개발 DB(readyhae-backend/dev/data)는 건드리지 않는다. capture_howto.mjs 가 찍을 때마다 개발 DB 를 새로 복사한다."""
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[2] / "readyhae-backend" / "dev" / "run_udj.py"
os.environ["UDJ_DEV_PORT"] = "8810"
code = SRC.read_text(encoding="utf-8").replace('DATA = HERE / "data"', f'DATA = Path(r"{HERE / "data"}")', 1)
assert f'DATA = Path(r"{HERE / "data"}")' in code
exec(compile(code, str(SRC), "exec"), {"__file__": str(SRC), "__name__": "__main__"})
