"""장애(incident) 열고 닫기.

조건은 '출처'(source)마다 통째로 넘긴다. 예) 서버 A 보고가 오면 서버 A 에서 지금 참인
조건 전부를 sync("server:A", {...}) 로 넘긴다. 전에 열려 있었는데 이번에 없는 것은 닫는다.
열릴 때 한 번, 닫힐 때(복구) 한 번만 알린다 — 같은 문제로 문자가 계속 오지 않게.
"""

from __future__ import annotations

from typing import Dict, Optional

from . import notify
from .core import iso, kst_hm, platform_name, q, q1, tx, ex, val


def open_incidents(source: Optional[str] = None):
    if source:
        return q("SELECT * FROM incidents WHERE closed_at IS NULL AND source=?", source)
    return q("SELECT * FROM incidents WHERE closed_at IS NULL ORDER BY opened_at DESC")


def sync(source: str, active: Dict[str, dict], notify_on: bool = True) -> dict:
    """active = {key: {category, severity, platform, title, detail, sms}}"""
    now = iso()
    opened, closed = [], []
    with tx():
        current = {r["key"]: r for r in open_incidents(source)}
        for key, info in active.items():
            if key in current:
                ex("UPDATE incidents SET last_seen=?, detail=? WHERE id=?", now, info.get("detail", ""), current[key]["id"])
                continue
            iid = ex("INSERT INTO incidents(key, source, category, severity, platform, title, detail, opened_at, last_seen) "
                     "VALUES(?,?,?,?,?,?,?,?,?)", key, source, info["category"], info.get("severity", "critical"),
                     info.get("platform", ""), info["title"], info.get("detail", ""), now, now)
            opened.append({**info, "id": iid, "key": key})
        for key, row in current.items():
            if key not in active:
                ex("UPDATE incidents SET closed_at=? WHERE id=?", now, row["id"])
                closed.append(row)
    if notify_on:
        for inc in opened:
            pname = platform_name(inc.get("platform", "")) if inc.get("platform") else ""
            head = f"[{pname}] " if pname else ""
            notify.notify(inc["category"], f"{head}{inc['title']}", inc.get("detail", "") or inc["title"],
                          url=f"/incidents/{inc['id']}",
                          sms_text=inc.get("sms") or f"{head}{inc['title']} ({kst_hm()})")
        for row in closed:
            cat = notify.CAT.get(row["category"], {})
            if not cat.get("recovery"):
                continue
            pname = platform_name(row["platform"]) if row["platform"] else ""
            head = f"[{pname}] " if pname else ""
            mins = _minutes_between(row["opened_at"], now)
            notify.notify(row["category"], f"복구: {head}{row['title']}", f"{mins}분 만에 정상으로 돌아왔습니다.",
                          url=f"/incidents/{row['id']}", sms_text=f"복구: {head}{row['title']} ({mins}분, {kst_hm()})",
                          recovery=True)
    return {"opened": len(opened), "closed": len(closed)}


def _minutes_between(a: str, b: str) -> int:
    from .core import parse_iso
    da, db = parse_iso(a), parse_iso(b)
    if not da or not db:
        return 0
    return max(1, round((db - da).total_seconds() / 60))


def ack(incident_id: int, who: str) -> bool:
    return ex("UPDATE incidents SET acked_by=?, acked_at=? WHERE id=? AND acked_by IS NULL", who, iso(), incident_id) > 0


def counts() -> dict:
    rows = q("SELECT category, COUNT(*) n FROM incidents WHERE closed_at IS NULL GROUP BY category")
    return {r["category"]: r["n"] for r in rows}


def open_by_platform() -> Dict[str, int]:
    rows = q("SELECT platform, COUNT(*) n FROM incidents WHERE closed_at IS NULL GROUP BY platform")
    return {r["platform"] or "": r["n"] for r in rows}


def last_incident_for(key: str):
    return q1("SELECT * FROM incidents WHERE key=? ORDER BY id DESC LIMIT 1", key)


def total_open() -> int:
    return val("SELECT COUNT(*) FROM incidents WHERE closed_at IS NULL", default=0)
