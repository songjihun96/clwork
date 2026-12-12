"""알림 종류·사람별 켜고 끄기·보내기(문자·앱 알림).

알림은 먼저 notifications 표에 '대기'로 쌓고, 보내는 일꾼이 15초마다 모아 보낸다.
같은 사람에게 문자가 여러 건 몰리면 한 통으로 묶는다(문자값·도배 방지).
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Dict, List, Optional

from . import push, sms
from .core import PUBLIC_URL, ex, iso, kst_now, q, q1, tx, val

log = logging.getLogger("ops.notify")

# id, 이름, 설명, 문자 기본값, 앱 알림 기본값, 복구 알림이 있는지
CATEGORIES: List[dict] = [
    {"id": "down", "name": "사이트·서버 멈춤", "desc": "사이트가 응답하지 않음, 서비스가 꺼짐, 서버 한 대와 연락이 끊김", "sms": True, "push": True, "recovery": True},
    {"id": "errors", "name": "오류 급증", "desc": "5분 동안 서버 오류(500·Traceback)가 몰릴 때 — 같은 문제는 한 번만", "sms": True, "push": True, "recovery": True},
    {"id": "infra", "name": "디스크·인증서·백업", "desc": "디스크 90% 넘음, https 인증서 7일 안에 만료, 밤 DB 백업 안 됨, 메일 발송 밀림", "sms": True, "push": True, "recovery": True},
    {"id": "request", "name": "새 문의·신청", "desc": "문의하기(누구나)·개발자에게 보내기·서비스 신청·학교 계정/이용권 신청·입금 대기·게시판 신고·교사 인증", "sms": True, "push": True, "recovery": False},
    {"id": "error_new", "name": "처음 보는 오류", "desc": "전에 없던 종류의 오류가 한 번이라도 나면", "sms": False, "push": True, "recovery": False},
    {"id": "resource", "name": "CPU·메모리 높음", "desc": "CPU 90%·메모리 92%·스왑 80%가 10분 넘게 이어질 때", "sms": False, "push": True, "recovery": True},
    {"id": "mail", "name": "받은 메일", "desc": "contact@·support@ 등 받은편지함에 새 메일(스팸·자동 회신 제외)", "sms": False, "push": True, "recovery": False},
    {"id": "signup", "name": "새 회원 가입", "desc": "플랫폼마다 오늘 가입 수가 늘 때(10분마다 한 번 묶어서)", "sms": False, "push": False, "recovery": False},
    {"id": "school_qna", "name": "학교 몫 문의", "desc": "학교·선생님이 답할 문의(UDJ 학교 문의, 준비해 질문·상담 신청)가 새로 들어올 때", "sms": False, "push": False, "recovery": False},
    {"id": "daily", "name": "아침 요약", "desc": "매일 08:30 어제 방문·가입·오류·남은 일 요약", "sms": False, "push": True, "recovery": False},
]
CAT: Dict[str, dict] = {c["id"]: c for c in CATEGORIES}

_wake = threading.Event()


def prefs_of(user_id: int) -> Dict[str, dict]:
    rows = {r["category"]: r for r in q("SELECT * FROM prefs WHERE user_id=?", user_id)}
    out = {}
    for c in CATEGORIES:
        r = rows.get(c["id"])
        out[c["id"]] = {"sms": bool(r["sms"]) if r else c["sms"], "push": bool(r["push"]) if r else c["push"]}
    return out


def set_pref(user_id: int, category: str, sms_on: bool, push_on: bool):
    if category not in CAT:
        raise ValueError("알 수 없는 알림 종류")
    ex("INSERT INTO prefs(user_id, category, sms, push) VALUES(?,?,?,?) "
       "ON CONFLICT(user_id, category) DO UPDATE SET sms=excluded.sms, push=excluded.push",
       user_id, category, int(sms_on), int(push_on))


def sms_phones_for(category: str) -> List[str]:
    """이 종류를 문자로 받는 사람 번호(수집기 비상 문자용)."""
    out = []
    for u in q("SELECT id, phone FROM users WHERE active=1"):
        if prefs_of(u["id"])[category]["sms"]:
            out.append(u["phone"])
    return out


def notify(category: str, title: str, body: str = "", url: str = "/", sms_text: Optional[str] = None,
           recovery: bool = False, only_user: Optional[int] = None) -> int:
    """알림을 대기열에 넣는다. 넣은 건수를 돌려준다."""
    n = 0
    users = q("SELECT * FROM users WHERE active=1" + (" AND id=?" if only_user else ""),
              *([only_user] if only_user else []))
    now = iso()
    with tx():
        for u in users:
            if recovery and not u["recovery"]:
                continue
            p = prefs_of(u["id"]).get(category, {"sms": False, "push": True})
            if p["push"]:
                ex("INSERT INTO notifications(created_at, user_id, channel, category, title, body, url) "
                   "VALUES(?,?,?,?,?,?,?)", now, u["id"], "push", category, title, body[:500], url)
                n += 1
            if p["sms"]:
                ex("INSERT INTO notifications(created_at, user_id, channel, category, title, body, url) "
                   "VALUES(?,?,?,?,?,?,?)", now, u["id"], "sms", category, title, (sms_text or title)[:300], url)
                n += 1
    if n:
        _wake.set()
    return n


def _night() -> bool:
    h = kst_now().hour
    return h >= 23 or h < 7


def _sms_sent_today(user_id: int) -> int:
    start = kst_now().replace(hour=0, minute=0, second=0, microsecond=0)
    return val("SELECT COUNT(*) FROM notifications WHERE user_id=? AND channel='sms' AND status='sent' AND sent_at>=?",
               user_id, iso(start), default=0)


def build_sms(items: List[dict]) -> str:
    if len(items) == 1:
        return f"[운영실] {items[0]['body']}"
    lines = [f"[운영실] 알림 {len(items)}건"]
    for it in items[:8]:
        lines.append(f"- {it['body']}")
    if len(items) > 8:
        lines.append(f"- 외 {len(items) - 8}건")
    lines.append(PUBLIC_URL)
    return "\n".join(lines)


def dispatch_once() -> dict:
    sent = {"push": 0, "sms": 0, "skipped": 0, "failed": 0}
    # 앱 알림: 한 건씩
    for n in q("SELECT * FROM notifications WHERE status='queued' AND channel='push' ORDER BY id LIMIT 200"):
        payload = {"title": n["title"], "body": n["body"] or "", "url": n["url"] or "/", "tag": f"{n['category']}-{n['id']}",
                   "urgent": n["category"] in ("down", "errors")}
        ok, err = push.send_to_user(n["user_id"], payload)
        ex("UPDATE notifications SET status=?, error=?, sent_at=? WHERE id=?",
           "sent" if ok else "failed", err[:300] if err else None, iso(), n["id"])
        sent["push" if ok else "failed"] += 1
    # 문자: 사람마다 묶어서
    rows = q("SELECT * FROM notifications WHERE status='queued' AND channel='sms' ORDER BY id LIMIT 500")
    by_user: Dict[int, List[dict]] = {}
    for n in rows:
        by_user.setdefault(n["user_id"], []).append(n)
    for uid, items in by_user.items():
        u = q1("SELECT * FROM users WHERE id=?", uid)
        if not u or not u["active"]:
            ex(f"UPDATE notifications SET status='skipped', error='사용자 없음' WHERE id IN ({','.join(str(i['id']) for i in items)})")
            continue
        send_items = []
        for it in items:
            if u["quiet_night"] and _night() and it["category"] != "down":
                ex("UPDATE notifications SET status='skipped', error='조용한 시간' WHERE id=?", it["id"])
                sent["skipped"] += 1
            else:
                send_items.append(it)
        if not send_items:
            continue
        cap = int(u["sms_daily_cap"] or 40)
        used = _sms_sent_today(uid)
        if used >= cap:
            ids = ",".join(str(i["id"]) for i in send_items)
            ex(f"UPDATE notifications SET status='skipped', error='오늘 문자 한도' WHERE id IN ({ids})")
            sent["skipped"] += len(send_items)
            continue
        text = build_sms(send_items)
        if used == cap - 1:
            text += f"\n(오늘 문자 한도 {cap}통 — 이후는 앱 알림만)"
        ok, err = sms.send([u["phone"]], text)
        ids = ",".join(str(i["id"]) for i in send_items)
        # 묶어 보낸 건 첫 줄에만 '보냄'을 세도록: 나머지는 grouped 로 적는다
        first = send_items[0]["id"]
        ex("UPDATE notifications SET status=?, error=?, sent_at=? WHERE id=?",
           "sent" if ok else "failed", (err or None) if not ok else None, iso(), first)
        if len(send_items) > 1:
            ex(f"UPDATE notifications SET status=?, error=?, sent_at=? WHERE id IN ({ids}) AND id<>?",
               "grouped" if ok else "failed", None if ok else err, iso(), first)
        sent["sms" if ok else "failed"] += 1
        if not ok:
            log.warning("문자 실패 %s: %s", uid, err)
    return sent


def dispatcher_loop(stop: threading.Event):
    while not stop.is_set():
        try:
            dispatch_once()
        except Exception:  # noqa: BLE001
            log.exception("알림 보내기 실패")
        _wake.wait(15)
        _wake.clear()
        # 문자를 묶을 틈을 조금 준다
        time.sleep(3)
