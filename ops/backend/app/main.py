"""운영실 API — ops.ggm.kr

화면(frontend/dist)도 이 서버가 같이 내준다. nginx 는 모든 요청을 127.0.0.1:8600 으로 넘기기만 한다.
"""

from __future__ import annotations

import gzip
import json
import logging
import os
import threading
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Optional

from fastapi import Body, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse

from . import accounts, alerts, auth, bridge, guardian, ingest, notify, push, sales, sms
from .core import (BASE_DIR, PLATFORMS, PUBLIC_URL, agent_tokens, ago, env, event_tokens, ex, fmt_phone, iso, kst_now, kst_today,
                   mask_phone, norm_phone, parse_iso, phone_ok, platform_name, q, q1, utcnow, val)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("ops")

_stop = threading.Event()


@asynccontextmanager
async def lifespan(app: FastAPI):
    if env("OPS_WORKERS", "1") == "1":
        threading.Thread(target=ingest.loop, args=(_stop,), daemon=True, name="ops-loop").start()
        threading.Thread(target=notify.dispatcher_loop, args=(_stop,), daemon=True, name="ops-notify").start()
    try:
        push.public_key()
    except Exception:  # noqa: BLE001
        log.exception("VAPID 키 준비 실패")
    yield
    _stop.set()


app = FastAPI(title="운영실", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    if request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


def me_out(u: dict) -> dict:
    return {"id": u["id"], "name": u["name"], "phone": fmt_phone(u["phone"]), "role": u["role"],
            "quiet_night": bool(u["quiet_night"]), "sms_daily_cap": u["sms_daily_cap"], "recovery": bool(u["recovery"]),
            "prefs": notify.prefs_of(u["id"]),
            "push_devices": val("SELECT COUNT(*) FROM push_subs WHERE user_id=?", u["id"], default=0)}


# ─────────────────────────────────────────────────────────────────────────────
# 수집기
# ─────────────────────────────────────────────────────────────────────────────
@app.get("/api/health")
def health():
    return {"ok": True, "at": iso()}


@app.post("/api/agent/report")
async def agent_report(request: Request):
    a = request.headers.get("authorization", "")
    tok = a[7:].strip() if a.lower().startswith("bearer ") else ""
    sid = agent_tokens().get(tok) if tok else None
    if not sid:
        raise HTTPException(401, "수집기 토큰이 맞지 않습니다")
    raw = await request.body()
    if request.headers.get("content-encoding", "").lower() == "gzip":
        raw = gzip.decompress(raw)
    if len(raw) > 30 * 1024 * 1024:
        raise HTTPException(413, "너무 큼")
    rep = json.loads(raw)
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(ingest.process_report, sid, rep)


@app.post("/api/event/task")
async def event_task(request: Request):
    """플랫폼 서버(기록해·UDJ)가 새 '문의하기'를 바로 알린다. 토큰이 정한 플랫폼으로만 들어간다."""
    a = request.headers.get("authorization", "")
    tok = a[7:].strip() if a.lower().startswith("bearer ") else ""
    pid = event_tokens().get(tok) if tok else None
    if not pid:
        raise HTTPException(401, "토큰이 맞지 않습니다")
    raw = await request.body()
    if len(raw) > 64 * 1024:
        raise HTTPException(413, "너무 큼")
    try:
        ev = json.loads(raw)
    except ValueError:
        raise HTTPException(400, "JSON 아님")
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(ingest.event_task, pid, ev)


# UDS AI Guardian 읽기 전용 오류 창구(설정 없으면 404) — guardian.py
app.include_router(guardian.router)


# ─────────────────────────────────────────────────────────────────────────────
# 로그인
# ─────────────────────────────────────────────────────────────────────────────
@app.post("/api/auth/code")
def auth_code(request: Request, data: dict = Body(...)):
    phone = norm_phone(data.get("phone", ""))
    if not phone_ok(phone):
        raise HTTPException(400, "휴대폰 번호를 확인해 주세요")
    u = q1("SELECT id FROM users WHERE phone=? AND active=1", phone)
    if not u:
        # 쓰는 사람이 몇 명뿐이라 '안 왔다'로 헤매지 않게 분명히 알린다(시도 횟수는 IP 로 제한)
        if not auth.hit(f"code:ip:{auth.client_ip(request)}", 20, 60):
            raise HTTPException(429, "잠시 뒤에 다시 해 주세요")
        raise HTTPException(404, "등록되지 않은 번호입니다. 받은 초대 링크를 먼저 열어 이 번호를 등록해 주세요.")
    auth.send_code(phone, "login", "", auth.client_ip(request))
    return {"ok": True, "message": "인증번호 문자를 보냈습니다. 1분 안에 옵니다."}


@app.post("/api/auth/verify")
def auth_verify(request: Request, response: Response, data: dict = Body(...)):
    phone = norm_phone(data.get("phone", ""))
    if not auth.hit(f"verify:{phone}", 10, 30):
        raise HTTPException(429, "너무 많이 틀렸습니다. 30분 뒤에 다시 해 주세요")
    u = q1("SELECT * FROM users WHERE phone=? AND active=1", phone)
    if not u or not auth.check_code(phone, "login", "", data.get("code", "")):
        raise HTTPException(400, "인증번호가 맞지 않거나 시간이 지났습니다")
    tok = auth.new_session(u["id"], request.headers.get("user-agent", ""))
    auth.set_cookie(response, tok)
    return {"ok": True, "me": me_out(u)}


@app.post("/api/auth/logout")
def auth_logout(request: Request, response: Response):
    auth.logout(request)
    response.delete_cookie(auth.SESSION_COOKIE, path="/")
    return {"ok": True}


@app.get("/api/me")
def me(u: dict = Depends(auth.current_user)):
    out = me_out(u)
    out["categories"] = notify.CATEGORIES
    out["push_key"] = push.public_key()
    out["sms_ready"] = sms.ready()
    out["sms_today"] = notify._sms_sent_today(u["id"])
    return out


@app.put("/api/me/settings")
def me_settings(data: dict = Body(...), u: dict = Depends(auth.current_user)):
    if "quiet_night" in data:
        ex("UPDATE users SET quiet_night=? WHERE id=?", int(bool(data["quiet_night"])), u["id"])
    if "recovery" in data:
        ex("UPDATE users SET recovery=? WHERE id=?", int(bool(data["recovery"])), u["id"])
    if "sms_daily_cap" in data:
        cap = int(data["sms_daily_cap"])
        if not 5 <= cap <= 300:
            raise HTTPException(400, "하루 문자 한도는 5~300통")
        ex("UPDATE users SET sms_daily_cap=? WHERE id=?", cap, u["id"])
    return me_out(q1("SELECT * FROM users WHERE id=?", u["id"]))


@app.put("/api/me/prefs")
def me_prefs(data: dict = Body(...), u: dict = Depends(auth.current_user)):
    items = data.get("items") or [data]
    for it in items:
        try:
            notify.set_pref(u["id"], it["category"], bool(it.get("sms")), bool(it.get("push")))
        except (KeyError, ValueError) as e:
            raise HTTPException(400, str(e))
    return {"prefs": notify.prefs_of(u["id"])}


@app.post("/api/me/phone/code")
def me_phone_code(request: Request, data: dict = Body(...), u: dict = Depends(auth.current_user)):
    phone = norm_phone(data.get("phone", ""))
    if not phone_ok(phone):
        raise HTTPException(400, "휴대폰 번호를 확인해 주세요")
    if q1("SELECT 1 FROM users WHERE phone=? AND id<>?", phone, u["id"]):
        raise HTTPException(400, "다른 사람이 쓰는 번호입니다")
    auth.send_code(phone, "phone", str(u["id"]), auth.client_ip(request))
    return {"ok": True}


@app.post("/api/me/phone/verify")
def me_phone_verify(data: dict = Body(...), u: dict = Depends(auth.current_user)):
    phone = norm_phone(data.get("phone", ""))
    if not auth.check_code(phone, "phone", str(u["id"]), data.get("code", "")):
        raise HTTPException(400, "인증번호가 맞지 않거나 시간이 지났습니다")
    ex("UPDATE users SET phone=? WHERE id=?", phone, u["id"])
    return me_out(q1("SELECT * FROM users WHERE id=?", u["id"]))


@app.get("/api/me/notifications")
def me_notifications(limit: int = 80, u: dict = Depends(auth.current_user)):
    rows = q("SELECT id, created_at, channel, category, title, body, url, status, error, sent_at FROM notifications "
             "WHERE user_id=? ORDER BY id DESC LIMIT ?", u["id"], min(limit, 300))
    return {"items": rows}


@app.post("/api/me/test-sms")
def me_test_sms(u: dict = Depends(auth.current_user)):
    if not auth.hit(f"testsms:{u['id']}", 3, 60):
        raise HTTPException(429, "시험 문자는 1시간에 3번까지")
    ok, err = sms.send([u["phone"]], f"[운영실] 시험 문자입니다 ({kst_now():%H:%M}). 이 번호로 중요한 알림이 옵니다.")
    if not ok:
        raise HTTPException(502, f"문자 실패: {err}")
    ex("INSERT INTO notifications(created_at, user_id, channel, category, title, body, status, sent_at) "
       "VALUES(?,?,?,?,?,?,?,?)", iso(), u["id"], "sms", "test", "시험 문자", "시험 문자", "sent", iso())
    return {"ok": True}


@app.post("/api/me/test-push")
def me_test_push(u: dict = Depends(auth.current_user)):
    ok, err = push.send_to_user(u["id"], {"title": "운영실 시험 알림", "body": f"알림이 잘 옵니다 ({kst_now():%H:%M})",
                                          "url": "/settings", "tag": "test"})
    if not ok:
        raise HTTPException(400, err or "알림을 보내지 못했습니다")
    return {"ok": True}


# ─── 앱 알림 기기 ───────────────────────────────────────────────────────────
@app.get("/api/push/key")
def push_key():
    return {"key": push.public_key(), "available": push.available()}


@app.post("/api/push/subscribe")
def push_subscribe(request: Request, data: dict = Body(...), u: dict = Depends(auth.current_user)):
    ep = data.get("endpoint", "")
    keys = data.get("keys") or {}
    if not ep.startswith("https://") or not keys.get("p256dh") or not keys.get("auth"):
        raise HTTPException(400, "알림 구독 정보가 올바르지 않습니다")
    ex("INSERT INTO push_subs(user_id, endpoint, p256dh, auth, ua, created_at) VALUES(?,?,?,?,?,?) "
       "ON CONFLICT(endpoint) DO UPDATE SET user_id=excluded.user_id, p256dh=excluded.p256dh, auth=excluded.auth, "
       "ua=excluded.ua, fails=0", u["id"], ep, keys["p256dh"], keys["auth"],
       request.headers.get("user-agent", "")[:200], iso())
    return {"ok": True, "devices": val("SELECT COUNT(*) FROM push_subs WHERE user_id=?", u["id"], default=0)}


@app.post("/api/push/unsubscribe")
def push_unsubscribe(data: dict = Body(...), u: dict = Depends(auth.current_user)):
    ex("DELETE FROM push_subs WHERE endpoint=? AND user_id=?", data.get("endpoint", ""), u["id"])
    return {"ok": True}


# ─────────────────────────────────────────────────────────────────────────────
# 사람·초대
# ─────────────────────────────────────────────────────────────────────────────
@app.get("/api/members")
def members(u: dict = Depends(auth.current_user)):
    rows = q("SELECT id, name, phone, role, active, created_at, last_login_at FROM users ORDER BY id")
    for r in rows:
        r["phone"] = fmt_phone(r["phone"]) if u["role"] == "owner" or r["id"] == u["id"] else mask_phone(r["phone"])
        r["devices"] = val("SELECT COUNT(*) FROM push_subs WHERE user_id=?", r["id"], default=0)
    inv = []
    if u["role"] == "owner":
        inv = q("SELECT substr(token_hash,1,12) id, name, role, created_at, expires_at FROM invites "
                "WHERE used_at IS NULL AND expires_at>? ORDER BY created_at DESC", iso())
    return {"members": rows, "invites": inv}


@app.post("/api/invites")
def make_invite(data: dict = Body(...), u: dict = Depends(auth.require_owner)):
    name = (data.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "이름을 적어 주세요")
    tok = auth.create_invite(name, data.get("role", "member"), u["id"])
    return {"url": f"{PUBLIC_URL}/join/{tok}", "hours": 72}


@app.delete("/api/invites/{iid}")
def drop_invite(iid: str, u: dict = Depends(auth.require_owner)):
    ex("DELETE FROM invites WHERE substr(token_hash,1,12)=? AND used_at IS NULL", iid[:12])
    return {"ok": True}


@app.put("/api/members/{mid}")
def edit_member(mid: int, data: dict = Body(...), u: dict = Depends(auth.require_owner)):
    if mid == u["id"] and ("role" in data or "active" in data):
        raise HTTPException(400, "자기 자신의 권한은 바꿀 수 없습니다")
    if "role" in data and data["role"] in ("owner", "member"):
        ex("UPDATE users SET role=? WHERE id=?", data["role"], mid)
    if "active" in data:
        ex("UPDATE users SET active=? WHERE id=?", int(bool(data["active"])), mid)
        if not data["active"]:
            ex("DELETE FROM sessions WHERE user_id=?", mid)
    if "name" in data and data["name"].strip():
        ex("UPDATE users SET name=? WHERE id=?", data["name"].strip()[:40], mid)
    return {"ok": True}


@app.delete("/api/members/{mid}")
def delete_member(mid: int, u: dict = Depends(auth.require_owner)):
    if mid == u["id"]:
        raise HTTPException(400, "자기 자신은 지울 수 없습니다")
    ex("DELETE FROM users WHERE id=?", mid)
    return {"ok": True}


@app.get("/api/join/{tok}")
def join_info(tok: str):
    inv = auth.invite_of(tok)
    if not inv:
        raise HTTPException(404, "초대 링크가 없거나 시간이 지났습니다")
    return {"name": inv["name"], "role": inv["role"], "expires_at": inv["expires_at"]}


@app.post("/api/join/{tok}/code")
def join_code(tok: str, request: Request, data: dict = Body(...)):
    inv = auth.invite_of(tok)
    if not inv:
        raise HTTPException(404, "초대 링크가 없거나 시간이 지났습니다")
    phone = norm_phone(data.get("phone", ""))
    if not phone_ok(phone):
        raise HTTPException(400, "휴대폰 번호를 확인해 주세요")
    if q1("SELECT 1 FROM users WHERE phone=?", phone):
        raise HTTPException(400, "이미 등록된 번호입니다. 로그인 화면에서 들어오세요")
    auth.send_code(phone, "join", inv["token_hash"], auth.client_ip(request))
    return {"ok": True}


@app.post("/api/join/{tok}/verify")
def join_verify(tok: str, request: Request, response: Response, data: dict = Body(...)):
    inv = auth.invite_of(tok)
    if not inv:
        raise HTTPException(404, "초대 링크가 없거나 시간이 지났습니다")
    phone = norm_phone(data.get("phone", ""))
    if not auth.hit(f"verify:{phone}", 10, 30):
        raise HTTPException(429, "너무 많이 틀렸습니다. 30분 뒤에 다시 해 주세요")
    if not auth.check_code(phone, "join", inv["token_hash"], data.get("code", "")):
        raise HTTPException(400, "인증번호가 맞지 않거나 시간이 지났습니다")
    name = (data.get("name") or inv["name"]).strip()[:40]
    uid = ex("INSERT INTO users(name, phone, role, created_at) VALUES(?,?,?,?)", name, phone, inv["role"], iso())
    ex("UPDATE invites SET used_at=?, used_by=? WHERE token_hash=?", iso(), uid, inv["token_hash"])
    tok2 = auth.new_session(uid, request.headers.get("user-agent", ""))
    auth.set_cookie(response, tok2)
    return {"ok": True, "me": me_out(q1("SELECT * FROM users WHERE id=?", uid))}


# ─────────────────────────────────────────────────────────────────────────────
# 화면 데이터
# ─────────────────────────────────────────────────────────────────────────────
def _snapshots() -> dict:
    out = {}
    for s in q("SELECT * FROM servers"):
        snap = json.loads(s["snapshot"]) if s["snapshot"] else {}
        snap["last_seen"] = s["last_seen"]
        ls = parse_iso(s["last_seen"])
        snap["stale"] = not ls or ls < utcnow() - timedelta(seconds=ingest.STALE_SECONDS)
        out[s["id"]] = snap
    return out


def _platform_level(pid: str, open_inc: list, probes: list) -> str:
    cats = {i["category"] for i in open_inc if i["platform"] == pid}
    if "down" in cats:
        return "down"
    if cats:
        return "warn"
    if not probes:
        return "unknown"
    return "ok" if all(p["ok"] for p in probes) else "warn"


@app.get("/api/overview")
def overview(u: dict = Depends(auth.current_user)):
    today = kst_today()
    open_inc = alerts.open_incidents()
    snaps = _snapshots()
    probes = q("SELECT * FROM probes")
    stats = {r["platform"]: json.loads(r["data"] or "{}") for r in q("SELECT * FROM stats_latest")}
    since24 = ago(hours=24)
    plats = []
    for p in PLATFORMS["platforms"]:
        pp = [x for x in probes if x["platform"] == p["id"]]
        st = stats.get(p["id"], {})
        tr = q1("SELECT * FROM traffic_daily WHERE day=? AND site=?", today, p["id"]) or {}
        plats.append({
            "id": p["id"], "name": p["name"], "short": p["short"], "color": p["color"], "server": p["server"],
            "url": p["url"], "level": _platform_level(p["id"], open_inc, pp),
            "probes": [{"name": x["name"], "ok": bool(x["ok"]), "ms": x["ms"], "code": x["code"]} for x in pp],
            "visitors": tr.get("visitors"), "pageviews": tr.get("pageviews"), "s5xx": tr.get("s5xx"),
            "users_total": st.get("users_total"), "users_today": st.get("users_today"),
            "errors_24h": val("SELECT SUM(n) FROM error_hits WHERE platform=? AND kind='trace' AND ts>=?", p["id"], since24, default=0),
            "tasks": val("SELECT COUNT(*) FROM tasks WHERE platform=? AND open=1 AND alert=1", p["id"], default=0),
            "incidents": len([i for i in open_inc if i["platform"] == p["id"]]),
        })
    servers = []
    for s in PLATFORMS["servers"]:
        sn = snaps.get(s["id"], {})
        sysd = sn.get("system") or {}
        servers.append({"id": s["id"], "name": s["name"], "ip": s["ip"], "last_seen": sn.get("last_seen"),
                        "stale": sn.get("stale", True), "installed": s["id"] in snaps,
                        "cpu": sysd.get("cpu"), "mem": sysd.get("mem_pct"),
                        "disk": max([d["pct"] for d in sysd.get("disks", [])] or [None]) if sysd.get("disks") else None,
                        "units_down": len([x for x in sn.get("units") or [] if not x.get("ok")])})
    worst = "ok"
    if any(i["category"] == "down" for i in open_inc):
        worst = "down"
    elif open_inc:
        worst = "warn"
    return {
        "now": iso(), "level": worst, "incidents": open_inc[:20], "platforms": plats, "servers": servers,
        "tasks_open": val("SELECT COUNT(*) FROM tasks WHERE open=1 AND alert=1", default=0),
        "school_tasks_open": val("SELECT COUNT(*) FROM tasks WHERE open=1 AND alert=0", default=0),
        "mails_unread": val("SELECT COUNT(*) FROM mails WHERE read=0 AND spam=0", default=0),
        "errors_open": val("SELECT COUNT(*) FROM errors WHERE status='open' AND last_at>=?", ago(days=7), default=0),
        "visitors_today": val("SELECT SUM(visitors) FROM traffic_daily WHERE day=?", today, default=0),
        "users_today": sum((s.get("users_today") or 0) for s in stats.values()),
        "sms_ready": sms.ready(), "push_ready": push.available(),
    }


def _series(pid: str, days: int = 14) -> dict:
    start = (kst_now() - timedelta(days=days - 1)).strftime("%Y-%m-%d")
    dates = [(kst_now() - timedelta(days=days - 1 - i)).strftime("%Y-%m-%d") for i in range(days)]
    tr = {r["day"]: r for r in q("SELECT * FROM traffic_daily WHERE site=? AND day>=?", pid, start)}
    st: dict = {}
    for r in q("SELECT day, metric, value FROM stats_daily WHERE platform=? AND day>=?", pid, start):
        st.setdefault(r["metric"], {})[r["day"]] = r["value"]
    return {"days": dates,
            "visitors": [tr.get(d, {}).get("visitors") for d in dates],
            "pageviews": [tr.get(d, {}).get("pageviews") for d in dates],
            "s5xx": [tr.get(d, {}).get("s5xx") for d in dates],
            "metrics": {k: [v.get(d) for d in dates] for k, v in st.items()}}


@app.get("/api/platforms/{pid}")
def platform_detail(pid: str, u: dict = Depends(auth.current_user)):
    p = next((x for x in PLATFORMS["platforms"] if x["id"] == pid), None)
    if not p:
        raise HTTPException(404, "없는 플랫폼")
    snaps = _snapshots()
    sn = snaps.get(p["server"], {})
    st = q1("SELECT * FROM stats_latest WHERE platform=?", pid)
    labels = PLATFORMS.get("metric_labels", {})
    stats = []
    if st:
        for k, v in json.loads(st["data"] or "{}").items():
            stats.append({"key": k, "label": labels.get(k, k), "value": v})
    return {
        "platform": p,
        "level": _platform_level(pid, alerts.open_incidents(), q("SELECT * FROM probes WHERE platform=?", pid)),
        "probes": q("SELECT * FROM probes WHERE platform=?", pid),
        "units": [x for x in sn.get("units") or [] if x.get("platform") == pid],
        "local_probes": [x for x in sn.get("probes") or [] if x.get("platform") == pid],
        "backups": [x for x in sn.get("backups") or [] if x.get("platform") == pid],
        "stats": stats, "stats_at": st["at"] if st else None,
        "stats_problems": json.loads(st["problems"] or "[]") if st else [],
        "series": _series(pid),
        "errors": q("SELECT sig, title, where_, count, first_at, last_at, status, unit FROM errors WHERE platform=? "
                    "AND last_at>=? ORDER BY last_at DESC LIMIT 30", pid, ago(days=14)),
        "tasks": q("SELECT * FROM tasks WHERE platform=? AND open=1 ORDER BY alert DESC, created_at DESC", pid),
        "incidents": q("SELECT * FROM incidents WHERE platform=? ORDER BY id DESC LIMIT 20", pid),
        "server": next((s for s in PLATFORMS["servers"] if s["id"] == p["server"]), None),
        "server_stale": sn.get("stale", True),
    }


@app.get("/api/servers")
def servers(u: dict = Depends(auth.current_user)):
    snaps = _snapshots()
    out = []
    for s in PLATFORMS["servers"]:
        sn = snaps.get(s["id"], {})
        rows = q("SELECT ts, cpu, mem, disk, load1, swap FROM samples WHERE server=? AND ts>=? ORDER BY ts",
                 s["id"], ago(hours=24))
        step = max(1, len(rows) // 144)
        out.append({**s, "snapshot": sn, "samples": rows[::step]})
    return {"servers": out}


@app.get("/api/errors")
def errors(status: str = "open", platform: str = "", days: int = 14, u: dict = Depends(auth.current_user)):
    sql = "SELECT sig, platform, unit, server, title, where_, count, first_at, last_at, status FROM errors WHERE last_at>=?"
    args: list = [ago(days=days)]
    if status != "all":
        sql += " AND status=?"
        args.append(status)
    if platform:
        sql += " AND platform=?"
        args.append(platform)
    rows = q(sql + " ORDER BY last_at DESC LIMIT 200", *args)
    since = ago(hours=24)
    for r in rows:
        r["n24"] = val("SELECT SUM(n) FROM error_hits WHERE sig=? AND ts>=?", r["sig"], since, default=0)
        r["platform_name"] = platform_name(r["platform"])
    fivexx = q("SELECT platform, SUM(n) n FROM error_hits WHERE kind='5xx' AND ts>=? GROUP BY platform", since)
    return {"items": rows, "s5xx_24h": {r["platform"]: r["n"] for r in fivexx}}


@app.get("/api/errors/{sig}")
def error_detail(sig: str, u: dict = Depends(auth.current_user)):
    e = q1("SELECT * FROM errors WHERE sig=?", sig)
    if not e:
        raise HTTPException(404, "없는 오류")
    hits = q("SELECT substr(ts,1,13) h, SUM(n) n FROM error_hits WHERE sig=? AND ts>=? GROUP BY h ORDER BY h",
             sig, ago(hours=72))
    e["platform_name"] = platform_name(e["platform"])
    return {"error": e, "hits": hits}


@app.post("/api/errors/{sig}")
def error_status(sig: str, data: dict = Body(...), u: dict = Depends(auth.current_user)):
    st = data.get("status")
    if st not in ("open", "resolved", "muted"):
        raise HTTPException(400, "상태는 open/resolved/muted")
    ex("UPDATE errors SET status=?, status_by=?, status_at=? WHERE sig=?", st, u["name"], iso(), sig)
    return {"ok": True}


@app.get("/api/incidents")
def incidents(state: str = "recent", u: dict = Depends(auth.current_user)):
    if state == "open":
        rows = alerts.open_incidents()
    else:
        rows = q("SELECT * FROM incidents WHERE closed_at IS NULL OR opened_at>=? ORDER BY closed_at IS NOT NULL, id DESC LIMIT 200",
                 ago(days=14))
    for r in rows:
        r["platform_name"] = platform_name(r["platform"]) if r["platform"] else ""
    return {"items": rows}


@app.get("/api/incidents/{iid}")
def incident(iid: int, u: dict = Depends(auth.current_user)):
    r = q1("SELECT * FROM incidents WHERE id=?", iid)
    if not r:
        raise HTTPException(404, "없는 장애")
    r["platform_name"] = platform_name(r["platform"]) if r["platform"] else ""
    sent = q("SELECT n.channel, n.status, n.sent_at, u.name FROM notifications n LEFT JOIN users u ON u.id=n.user_id "
             "WHERE n.url=? ORDER BY n.id", f"/incidents/{iid}")
    return {"incident": r, "sent": sent}


@app.post("/api/incidents/{iid}/ack")
def incident_ack(iid: int, u: dict = Depends(auth.current_user)):
    alerts.ack(iid, u["name"])
    return {"ok": True}


@app.get("/api/tasks")
def tasks(u: dict = Depends(auth.current_user)):
    rows = q("SELECT * FROM tasks WHERE open=1 ORDER BY alert DESC, created_at DESC LIMIT 400")
    links = {p["id"]: p.get("admin") for p in PLATFORMS["platforms"]}
    can = bridge.targets()
    for r in rows:
        r["platform_name"] = platform_name(r["platform"])
        r["link"] = r["link"] or links.get(r["platform"])
        # 운영실에서 바로 답하고 처리할 수 있는 문의(2026-11-30)
        r["inapp"] = r["kind"] in bridge.KINDS and r["platform"] in can
    done = q("SELECT * FROM tasks WHERE open=0 AND closed_at>=? ORDER BY closed_at DESC LIMIT 50", ago(days=7))
    for r in done:
        r["platform_name"] = platform_name(r["platform"])
    return {"items": rows, "done": done}


# ─────────────────────────────────────────────────────────────────────────────
# 문의 처리(2026-11-30) — 각 플랫폼의 운영실 전용 창구를 부른다
# ─────────────────────────────────────────────────────────────────────────────
INQ_STATUS = ("new", "answered", "closed")


def _bridge(fn):
    try:
        return fn()
    except bridge.BridgeError as e:
        raise HTTPException(e.status, e.msg)


def _inq_out(pid: str, iid: int, d: dict) -> dict:
    # 세 서비스는 UTC 시각을 시간대 표시 없이 준다. 화면이 한국 시각으로 잘못 읽지 않게 Z 를 붙인다.
    for k in ("created_at", "replied_at"):
        v = d.get(k)
        if isinstance(v, str) and len(v) >= 19 and v[10] == "T" and not v.endswith("Z") and "+" not in v[19:]:
            d[k] = v + "Z"
    t = bridge.task_of(pid, iid)
    logs = q("SELECT action, by_name, text, at FROM inquiry_log WHERE platform=? AND ext_id=? ORDER BY id DESC LIMIT 20",
             pid, str(iid))
    links = {p["id"]: p.get("admin") for p in PLATFORMS["platforms"]}
    return {"platform": pid, "platform_name": platform_name(pid), "inquiry": d, "task": t, "log": logs,
            "admin_link": (t or {}).get("link") or links.get(pid)}


@app.get("/api/inquiries/{pid}/{iid}")
def inquiry_get(pid: str, iid: int, u: dict = Depends(auth.current_user)):
    d = _bridge(lambda: bridge.call(pid, "GET", f"/inquiries/{iid}"))
    return _inq_out(pid, iid, d)


@app.post("/api/inquiries/{pid}/{iid}/reply")
def inquiry_reply(pid: str, iid: int, data: dict = Body(...), u: dict = Depends(auth.current_user)):
    text = str(data.get("reply") or "").strip()
    if not text:
        raise HTTPException(400, "답변을 적어 주세요")
    if len(text) > 5000:
        raise HTTPException(400, "답변이 너무 깁니다(5,000자까지)")
    d = _bridge(lambda: bridge.call(pid, "POST", f"/inquiries/{iid}/reply", {"reply": text, "by": u["name"]}))
    bridge.set_task_open(pid, iid, False)
    ex("INSERT INTO inquiry_log(platform, ext_id, action, by_name, text, at) VALUES(?,?,?,?,?,?)",
       pid, str(iid), "reply_mail" if d.get("mail_will_send") else "reply_memo", u["name"], text[:500], iso())
    return _inq_out(pid, iid, d)


@app.post("/api/inquiries/{pid}/{iid}/status")
def inquiry_status(pid: str, iid: int, data: dict = Body(...), u: dict = Depends(auth.current_user)):
    st = str(data.get("status") or "")
    if st not in INQ_STATUS:
        raise HTTPException(400, "상태가 맞지 않습니다")
    d = _bridge(lambda: bridge.call(pid, "PATCH", f"/inquiries/{iid}", {"status": st}))
    bridge.set_task_open(pid, iid, st == "new")
    ex("INSERT INTO inquiry_log(platform, ext_id, action, by_name, text, at) VALUES(?,?,?,?,?,?)",
       pid, str(iid), f"status_{st}", u["name"], "", iso())
    return _inq_out(pid, iid, d)


@app.get("/api/mail/boxes")
def mail_boxes(u: dict = Depends(auth.current_user)):
    rows = q("SELECT box, COUNT(*) total, SUM(CASE WHEN read=0 AND spam=0 THEN 1 ELSE 0 END) unread, "
             "MAX(received) last FROM mails GROUP BY box ORDER BY box")
    return {"boxes": rows, "webmail": "https://webmail.udjschool.ggm.kr"}


@app.get("/api/mails")
def mails(box: str = "", filter: str = "inbox", search: str = "", before: str = "", limit: int = 40,
          u: dict = Depends(auth.current_user)):
    sql = "SELECT uid, box, from_, subject, date, received, read, starred, spam, auto, attachments, substr(body,1,160) preview FROM mails WHERE 1=1"
    args: list = []
    if box:
        sql += " AND box=?"
        args.append(box)
    if filter == "unread":
        sql += " AND read=0 AND spam=0"
    elif filter == "starred":
        sql += " AND starred=1"
    elif filter == "spam":
        sql += " AND spam=1"
    elif filter == "inbox":
        sql += " AND spam=0"
    if search:
        sql += " AND (subject LIKE ? OR from_ LIKE ? OR body LIKE ?)"
        args += [f"%{search}%"] * 3
    if before:
        sql += " AND received<?"
        args.append(before)
    rows = q(sql + " ORDER BY received DESC LIMIT ?", *args, min(limit, 100))
    for r in rows:
        r["attachments"] = json.loads(r["attachments"] or "[]")
    return {"items": rows}


@app.get("/api/mails/{uid}")
def mail(uid: str, u: dict = Depends(auth.current_user)):
    m = q1("SELECT * FROM mails WHERE uid=?", uid)
    if not m:
        raise HTTPException(404, "없는 메일")
    if not m["read"]:
        ex("UPDATE mails SET read=1 WHERE uid=?", uid)
        m["read"] = 1
    m["attachments"] = json.loads(m["attachments"] or "[]")
    return {"mail": m}


@app.post("/api/mails/{uid}")
def mail_edit(uid: str, data: dict = Body(...), u: dict = Depends(auth.current_user)):
    if "read" in data:
        ex("UPDATE mails SET read=? WHERE uid=?", int(bool(data["read"])), uid)
    if "starred" in data:
        ex("UPDATE mails SET starred=? WHERE uid=?", int(bool(data["starred"])), uid)
    return {"ok": True}


@app.post("/api/mail/read-all")
def mail_read_all(data: dict = Body(...), u: dict = Depends(auth.current_user)):
    if data.get("box"):
        ex("UPDATE mails SET read=1 WHERE box=? AND read=0", data["box"])
    else:
        ex("UPDATE mails SET read=1 WHERE read=0")
    return {"ok": True}


@app.get("/api/accounts")
def accounts_list(signup: str = "", uses: str = "", search: str = "", status: str = "", offset: int = 0,
                  limit: int = 50, u: dict = Depends(auth.current_user)):
    """회원 목록(2026-11-30). 가입한 곳·쓰는 곳·상태로 거르고 이름·이메일·학교로 찾는다."""
    return accounts.listing(signup=signup, uses=uses, search=search[:60], status=status, offset=offset, limit=limit)


@app.get("/api/accounts/{key}")
def account_detail(key: str, u: dict = Depends(auth.current_user)):
    d = accounts.detail(key)
    if not d:
        raise HTTPException(404, "계정을 찾을 수 없습니다(다음 집계 때 지워졌을 수 있습니다)")
    return d


@app.get("/api/sales")
def sales_overview(u: dict = Depends(auth.current_user)):
    """영업 지표(2026-11-30). UDJ·기록해·준비해를 학교 단위로 합친 요약."""
    return sales.overview()


@app.get("/api/sales/schools")
def sales_schools(signal: str = "", region: str = "", search: str = "", contract: str = "", offset: int = 0,
                  limit: int = 50, u: dict = Depends(auth.current_user)):
    return sales.listing(signal=signal, region=region, search=search[:40], contract=contract, offset=offset, limit=limit)


@app.get("/api/sales/schools/{sid}")
def sales_school(sid: str, u: dict = Depends(auth.current_user)):
    d = sales.detail(sid)
    if not d:
        raise HTTPException(404, "학교를 찾을 수 없습니다")
    return d


@app.get("/api/sales/export.csv")
def sales_export(signal: str = "", region: str = "", search: str = "", contract: str = "",
                 u: dict = Depends(auth.current_user)):
    from urllib.parse import quote
    name = f"영업자료-{kst_today()}.csv"
    return Response(sales.export_csv(signal=signal, region=region, search=search[:40], contract=contract),
                    media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename=\"sales-{kst_today()}.csv\"; filename*=UTF-8''{quote(name)}"})


@app.get("/api/traffic")
def traffic(days: int = 14, u: dict = Depends(auth.current_user)):
    days = max(1, min(days, 90))
    return {"platforms": [{"id": p["id"], "name": p["name"], "short": p["short"], "color": p["color"],
                           **_series(p["id"], days)} for p in PLATFORMS["platforms"]]}


@app.get("/api/summary/yesterday")
def summary_yesterday(u: dict = Depends(auth.current_user)):
    return {"text": ingest.daily_summary()}


# ─────────────────────────────────────────────────────────────────────────────
# 견적서·영수증(2026-12-03 사용자 "UDJ처럼 기록해 준비해에서도 견적서, 영수증을 운영실이랑 우리업무에서도")
# 번호·기록·PDF 는 우리업무 서버가 만든다. 여기서는 그 창구(work)를 부르기만 한다.
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/billing/access")
def billing_access(u: dict = Depends(auth.current_user)):
    return {"ok": bridge.enabled("work")}


@app.get("/api/billing/docs")
def billing_docs(kind: str = "", search: str = "", u: dict = Depends(auth.current_user)):
    from urllib.parse import urlencode
    qs = urlencode({"kind": kind if kind in ("quote", "receipt") else "", "q": search[:60]})
    return _bridge(lambda: bridge.call("work", "GET", f"/billing/docs?{qs}", who=u["name"]))


@app.post("/api/billing/docs")
def billing_create(data: dict = Body(...), u: dict = Depends(auth.current_user)):
    return _bridge(lambda: bridge.call("work", "POST", "/billing/docs", data, who=u["name"]))


@app.get("/api/billing/docs/{did}/pdf")
def billing_pdf(did: int, u: dict = Depends(auth.current_user)):
    raw, h = _bridge(lambda: bridge.call_raw("work", "GET", f"/billing/docs/{did}/pdf", who=u["name"]))
    cd = next((v for k, v in h.items() if k.lower() == "content-disposition"), "inline; filename=\"billing.pdf\"")
    return Response(raw, media_type="application/pdf", headers={"Content-Disposition": cd, "Cache-Control": "no-store"})


@app.post("/api/billing/docs/{did}/cancel")
def billing_cancel(did: int, data: dict = Body(...), u: dict = Depends(auth.current_user)):
    reason = str(data.get("reason") or "").strip()
    if len(reason) < 2:
        raise HTTPException(400, "취소 사유를 두 글자 이상 적어 주세요")
    return _bridge(lambda: bridge.call("work", "POST", f"/billing/docs/{did}/cancel", {"reason": reason[:200]},
                                       who=u["name"]))


@app.get("/api/billing/sources")
def billing_sources(search: str = "", u: dict = Depends(auth.current_user)):
    from urllib.parse import quote
    return _bridge(lambda: bridge.call("work", "GET", f"/billing/sources?q={quote(search[:60])}", who=u["name"]))


@app.get("/api/billing/schools")
def billing_schools(search: str = "", u: dict = Depends(auth.current_user)):
    from urllib.parse import quote
    return _bridge(lambda: bridge.call("work", "GET", f"/billing/schools?q={quote(search[:60])}", who=u["name"]))


# ─────────────────────────────────────────────────────────────────────────────
# 화면 파일
# ─────────────────────────────────────────────────────────────────────────────
DIST = env("OPS_DIST", os.path.join(os.path.dirname(BASE_DIR), "frontend", "dist"))


@app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "DELETE"])
def api_404(rest: str):
    raise HTTPException(404, "없는 주소")


@app.get("/{path:path}")
def spa(path: str):
    full = os.path.normpath(os.path.join(DIST, path))
    if path and full.startswith(os.path.normpath(DIST)) and os.path.isfile(full):
        headers = {}
        if path in ("sw.js", "index.html", "manifest.webmanifest"):
            headers["Cache-Control"] = "no-cache"
        elif path.startswith("assets/"):
            headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return FileResponse(full, headers=headers)
    index = os.path.join(DIST, "index.html")
    if os.path.exists(index):
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    return JSONResponse({"detail": "화면이 아직 빌드되지 않았습니다"}, status_code=404)
