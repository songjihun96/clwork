"""운영실에서 문의 처리(2026-11-30 사용자 요청: "운영실 앱에서도 문의 처리를 쉽게").

UDJ·기록해·준비해 서버에 붙인 운영실 전용 창구(/api/ops-bridge/…)를 같은 서버 안에서 부른다.
  OPS_BRIDGE=udj|http://127.0.0.1:8000|토큰;diary|http://127.0.0.1:8100|토큰;readyhae|http://127.0.0.1:8400|토큰
토큰은 각 서비스 .env 의 OPS_BRIDGE_TOKEN 과 짝이다.
우리업무(work|http://127.0.0.1:8300|토큰)는 세 서비스 견적서·영수증 발행에 쓴다(2026-12-03). 설정이 없는 플랫폼은 예전처럼 관리 화면 링크만 쓴다.

다루는 처리할 일: '문의하기'(contact)와 '개발자에게 보내기'(dev_inquiry). 둘 다 서비스 DB 의 같은 문의 표 번호를 쓴다.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Dict, Optional, Tuple

from .core import env, ex, iso, q, tx

KINDS = ("contact", "dev_inquiry")


def targets() -> Dict[str, Tuple[str, str]]:
    out = {}
    for part in env("OPS_BRIDGE").split(";"):
        bits = [b.strip() for b in part.split("|")]
        if len(bits) == 3 and bits[0] and bits[1].startswith("http") and len(bits[2]) >= 24:
            out[bits[0]] = (bits[1].rstrip("/"), bits[2])
    return out


def enabled(pid: str) -> bool:
    return pid in targets()


class BridgeError(Exception):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status, self.msg = status, msg


def call(pid: str, method: str, path: str, body: Optional[dict] = None, who: str = "") -> dict:
    raw, _ = call_raw(pid, method, path, body, who)
    return json.loads(raw or b"{}")


def call_raw(pid: str, method: str, path: str, body: Optional[dict] = None, who: str = "") -> Tuple[bytes, dict]:
    """본문을 바이트 그대로 돌려준다(PDF 같은 것). who 는 처리한 운영실 사람 이름(X-Ops-User)."""
    t = targets().get(pid)
    if not t:
        raise BridgeError(404, "이 플랫폼은 운영실에서 처리할 수 없습니다(관리 화면을 쓰세요)")
    url, token = t
    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json", "User-Agent": "ops-hub"}
    if who:
        headers["X-Ops-User"] = urllib.parse.quote(who[:40])
    req = urllib.request.Request(f"{url}/api/ops-bridge{path}", data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read(), dict(r.headers.items())
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read() or b"{}").get("detail")
        except ValueError:
            detail = None
        raise BridgeError(e.code if e.code in (400, 403, 404, 409, 422) else 502,
                          detail if isinstance(detail, str) else f"플랫폼 응답 {e.code}")
    except Exception as e:  # noqa: BLE001
        raise BridgeError(502, f"플랫폼에 연결하지 못했습니다: {str(e)[:80]}")


def set_task_open(pid: str, ext_id, is_open: bool) -> None:
    """처리하면 '남은 일'에서 바로 뺀다(수집기를 10분 기다리지 않게). 다시 '접수'로 돌리면 다시 연다."""
    with tx():
        for kind in KINDS:
            if is_open:
                ex("UPDATE tasks SET open=1, closed_at=NULL WHERE platform=? AND kind=? AND ext_id=?", pid, kind, str(ext_id))
            else:
                ex("UPDATE tasks SET open=0, closed_at=? WHERE platform=? AND kind=? AND ext_id=? AND open=1",
                   iso(), pid, kind, str(ext_id))


def task_of(pid: str, ext_id) -> Optional[dict]:
    rows = q("SELECT * FROM tasks WHERE platform=? AND ext_id=? AND kind IN ('contact','dev_inquiry')", pid, str(ext_id))
    return rows[0] if rows else None
