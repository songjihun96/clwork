"""수집기 보고 받기 + 운영실이 스스로 하는 일(바깥 주소 찔러 보기, 오류 급증·연락 끊김 판단, 아침 요약, 청소)."""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Dict, List, Optional

from . import accounts, alerts, bridge, notify, sales
from .core import (PLATFORMS, ago, env, ex, iso, kst_now, kst_today, kv_get, kv_set, parse_iso, platform_name, q,
                   q1, tx, utcnow, val)

log = logging.getLogger("ops.ingest")

ERR_TRACE_THRESHOLD = int(env("OPS_ERR_TRACE_5MIN", "5"))
ERR_5XX_THRESHOLD = int(env("OPS_ERR_5XX_5MIN", "20"))
STALE_SECONDS = int(env("OPS_STALE_SECONDS", "180"))
SERVER_NAMES = {s["id"]: s for s in PLATFORMS["servers"]}


def _server_label(sid: str) -> str:
    s = SERVER_NAMES.get(sid)
    return f"{s['name']}({s['ip']})" if s else sid


# ─────────────────────────────────────────────────────────────────────────────
# 보고 처리
# ─────────────────────────────────────────────────────────────────────────────
def process_report(sid: str, rep: dict) -> dict:
    now = iso()
    prev_row = q1("SELECT * FROM servers WHERE id=?", sid)
    prev = json.loads(prev_row["snapshot"]) if prev_row and prev_row["snapshot"] else {}
    snap = dict(prev)
    for k in ("system", "units", "probes", "mailq", "label", "host", "agent_version", "agent_problems"):
        snap[k] = rep.get(k)
    for k in ("certs", "backups", "stats_problems"):
        if k in rep:
            snap[k] = rep[k]
            snap[f"{k}_at"] = now
    with tx():
        ex("INSERT INTO servers(id, label, host, last_seen, snapshot, agent_version) VALUES(?,?,?,?,?,?) "
           "ON CONFLICT(id) DO UPDATE SET label=excluded.label, host=excluded.host, last_seen=excluded.last_seen, "
           "snapshot=excluded.snapshot, agent_version=excluded.agent_version",
           sid, rep.get("label"), rep.get("host"), now, json.dumps(snap, ensure_ascii=False), rep.get("agent_version"))
        sysd = rep.get("system") or {}
        disk = max([d.get("pct", 0) for d in sysd.get("disks", [])] or [None]) if sysd.get("disks") else None
        ex("INSERT INTO samples(ts, server, cpu, mem, disk, load1, swap) VALUES(?,?,?,?,?,?,?)",
           now, sid, sysd.get("cpu"), sysd.get("mem_pct"), disk, sysd.get("load1"), sysd.get("swap_pct"))
        _traffic(rep.get("traffic") or {})
    new_errs = _errors(sid, rep.get("errors") or [])
    _mails(rep.get("mails") or [])
    if "stats" in rep:
        _stats(rep.get("stats") or [], rep.get("stats_problems") or [])
    if "tasks" in rep:
        _tasks(rep.get("tasks") or [])
    if "accounts" in rep:
        try:
            accounts.ingest(rep.get("accounts") or [], rep.get("accounts_problems") or [])
        except Exception:  # noqa: BLE001  회원 목록이 깨져도 나머지 보고는 받는다
            log.exception("회원 목록 받기 실패")
    if "sales" in rep:
        try:
            sales.ingest(rep.get("sales") or [], rep.get("sales_problems") or [])
        except Exception:  # noqa: BLE001
            log.exception("영업 지표 받기 실패")
    alerts.sync(f"server:{sid}", server_conditions(sid, snap))
    for e in new_errs[:5]:
        notify.notify("error_new", f"[{platform_name(e['platform'])}] 처음 보는 오류",
                      f"{e['title']}" + (f" — {e['where']}" if e.get("where") else ""),
                      url=f"/errors/{e['sig']}", sms_text=f"새 오류 {platform_name(e['platform'])}: {e['title'][:60]}")
    has_stats = val("SELECT COUNT(*) FROM stats_latest", default=0) > 0
    # 회원 목록을 아직 한 번도 못 받았으면(운영실을 막 새로 올림) 10분을 기다리지 않고 바로 다시 모으게 한다
    want_accounts = "accounts" not in rep and (val("SELECT COUNT(*) FROM acct_src WHERE at IS NOT NULL", default=0) == 0
                                               or (sid == "A" and val("SELECT COUNT(*) FROM sales_src WHERE at IS NOT NULL", default=0) == 0))
    return {"ok": True, "fallback_phones": notify.sms_phones_for("down"),
            "want_slow": not prev_row or not has_stats or want_accounts}


def _traffic(tr: dict):
    for day, sites in (tr.get("days") or {}).items():
        for site, c in sites.items():
            ex("INSERT INTO traffic_daily(day, site, requests, s5xx, s4xx, pageviews, visitors) VALUES(?,?,?,?,?,?,?) "
               "ON CONFLICT(day, site) DO UPDATE SET requests=excluded.requests, s5xx=excluded.s5xx, "
               "s4xx=excluded.s4xx, pageviews=excluded.pageviews, visitors=excluded.visitors",
               day, site, c.get("requests", 0), c.get("s5xx", 0), c.get("s4xx", 0), c.get("pageviews", 0),
               c.get("visitors", 0))
    now = iso()
    for site, r in (tr.get("recent") or {}).items():
        if r.get("s5"):
            ex("INSERT INTO error_hits(ts, sig, platform, kind, n) VALUES(?,?,?,?,?)",
               now, json.dumps(r.get("paths") or [], ensure_ascii=False)[:500], site, "5xx", int(r["s5"]))


def _errors(sid: str, events: List[dict]) -> List[dict]:
    new = []
    with tx():
        for e in events:
            sig = str(e.get("sig", ""))[:40]
            if not sig:
                continue
            row = q1("SELECT status FROM errors WHERE sig=?", sig)
            at = e.get("at") or iso()
            n = int(e.get("count", 1) or 1)
            if row is None:
                ex("INSERT INTO errors(sig, platform, unit, server, title, where_, sample, count, first_at, last_at, status) "
                   "VALUES(?,?,?,?,?,?,?,?,?,?, 'open')", sig, e.get("platform", ""), e.get("unit", ""), sid,
                   (e.get("title") or "")[:300], (e.get("where") or "")[:200], (e.get("sample") or "")[:10000], n, at, at)
                new.append(e)
            else:
                # 해결로 표시했던 오류가 다시 나면 다시 연다. 무시한 오류는 그대로 센다.
                ex("UPDATE errors SET count=count+?, last_at=?, sample=?, "
                   "status=CASE WHEN status='resolved' THEN 'open' ELSE status END WHERE sig=?",
                   n, at, (e.get("sample") or "")[:10000], sig)
            muted = row is not None and row["status"] == "muted"
            if not muted:
                ex("INSERT INTO error_hits(ts, sig, platform, kind, n) VALUES(?,?,?,?,?)",
                   at, sig, e.get("platform", ""), "trace", n)
    return new


def _mails(mails: List[dict]):
    fresh = []
    with tx():
        for m in mails:
            uid = str(m.get("uid", ""))[:40]
            if not uid or q1("SELECT 1 FROM mails WHERE uid=?", uid):
                continue
            ex("INSERT INTO mails(uid, box, from_, to_, subject, date, received, body, attachments, spam, auto, read, "
               "initial, size_kb) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               uid, m.get("box", ""), m.get("from", ""), m.get("to", ""), m.get("subject", ""), m.get("date"),
               m.get("received") or iso(), m.get("body", ""), json.dumps(m.get("attachments") or [], ensure_ascii=False),
               int(bool(m.get("spam"))), int(bool(m.get("auto"))), int(bool(m.get("read_in_box") or m.get("initial"))),
               int(bool(m.get("initial"))), m.get("size_kb"))
            rec = parse_iso(m.get("received"))
            if not m.get("initial") and not m.get("spam") and not m.get("auto") and rec and \
                    rec > utcnow() - timedelta(hours=2):
                fresh.append(m)
    if not fresh:
        return
    if len(fresh) <= 3:
        for m in fresh:
            who = _short_from(m.get("from", ""))
            notify.notify("mail", f"메일 · {m.get('box', '')}", f"{who}: {m.get('subject', '')}",
                          url=f"/mail/{m['uid']}", sms_text=f"메일 {m.get('box', '').split('@')[0]} ← {who}: {m.get('subject', '')[:40]}")
    else:
        boxes = sorted({m.get("box", "") for m in fresh})
        notify.notify("mail", f"새 메일 {len(fresh)}통", ", ".join(boxes), url="/mail",
                      sms_text=f"새 메일 {len(fresh)}통 ({', '.join(b.split('@')[0] for b in boxes)})")


def _short_from(f: str) -> str:
    import re
    m = re.match(r'\s*"?([^"<]+?)"?\s*<([^>]+)>', f or "")
    if m:
        return m.group(1).strip()[:30]
    return (f or "").strip()[:40]


def _stats(stats: List[dict], problems: List[dict]):
    today = kst_today()
    signups = []
    with tx():
        for s in stats:
            pid = s.get("platform", "")
            vals = s.get("values") or {}
            prev = q1("SELECT data, at FROM stats_latest WHERE platform=?", pid)
            prev_vals = json.loads(prev["data"]) if prev and prev["data"] else {}
            prev_day = (parse_iso(prev["at"]) + timedelta(hours=9)).strftime("%Y-%m-%d") if prev and prev["at"] else ""
            ex("INSERT INTO stats_latest(platform, data, at, problems) VALUES(?,?,?,?) ON CONFLICT(platform) DO UPDATE "
               "SET data=excluded.data, at=excluded.at, problems=excluded.problems",
               pid, json.dumps(vals, ensure_ascii=False), iso(),
               json.dumps([p for p in problems if p.get("platform") == pid], ensure_ascii=False))
            for k, v in vals.items():
                if isinstance(v, (int, float)):
                    ex("INSERT INTO stats_daily(day, platform, metric, value) VALUES(?,?,?,?) ON CONFLICT(day, platform, metric) "
                       "DO UPDATE SET value=excluded.value", today, pid, k, v)
            if prev and prev_day == today:
                a, b = prev_vals.get("users_today") or 0, vals.get("users_today") or 0
                if isinstance(b, (int, float)) and b > a:
                    signups.append((pid, int(b - a), int(b)))
    for pid, n, total in signups:
        notify.notify("signup", f"[{platform_name(pid)}] 새 가입 {n}명", f"오늘 {total}명 가입",
                      url=f"/p/{pid}", sms_text=f"{platform_name(pid)} 새 가입 {n}명 (오늘 {total}명)")


def _tasks(groups: List[dict]):
    now = iso()
    notes = []
    with tx():
        for g in groups:
            pid, kind = g.get("platform", ""), g.get("kind", "")
            seen_key = f"tasks_seen:{pid}:{kind}"
            first = not kv_get(seen_key)
            cat = g.get("category") or "request"
            ids = set()
            for r in g.get("rows") or []:
                ext = str(r.get("id"))
                ids.add(ext)
                row = q1("SELECT open FROM tasks WHERE platform=? AND kind=? AND ext_id=?", pid, kind, ext)
                title = str(r.get("title") or "")[:200]
                sub = str(r.get("sub") or "")[:300]
                if row is None:
                    ex("INSERT INTO tasks(platform, kind, ext_id, label, title, sub, created_at, link, alert, first_seen, open) "
                       "VALUES(?,?,?,?,?,?,?,?,?,?,1)", pid, kind, ext, g.get("label", ""), title, sub,
                       r.get("created_at"), r.get("link") or g.get("link", ""), 1 if cat == "request" else 0, now)
                    if not first:
                        notes.append((cat, pid, g.get("label", ""), title, kind, ext))
                else:
                    ex("UPDATE tasks SET title=?, sub=?, label=?, open=1, closed_at=NULL WHERE platform=? AND kind=? AND ext_id=?",
                       title, sub, g.get("label", ""), pid, kind, ext)
            open_rows = q("SELECT ext_id FROM tasks WHERE platform=? AND kind=? AND open=1", pid, kind)
            for r in open_rows:
                if r["ext_id"] not in ids:
                    ex("UPDATE tasks SET open=0, closed_at=? WHERE platform=? AND kind=? AND ext_id=?", now, pid, kind, r["ext_id"])
            if first:
                kv_set(seen_key, now)
    for cat, pid, label, title, kind, ext in notes[:10]:
        notify.notify(cat, f"[{platform_name(pid)}] {label}", title, url=_task_url(pid, kind, ext),
                      sms_text=f"{platform_name(pid)} {label}: {title[:50]}")
    if len(notes) > 10:
        notify.notify("request", f"새 문의·신청 {len(notes) - 10}건 더", "운영실에서 확인하세요", url="/tasks")


def _task_url(pid: str, kind: str, ext) -> str:
    """알림을 누르면 열 화면. 운영실에서 바로 답할 수 있는 문의면 그 문의로(2026-11-30)."""
    return f"/inquiry/{pid}/{ext}" if kind in bridge.KINDS and bridge.enabled(pid) else "/tasks"


EVENT_KINDS = {"contact"}      # 플랫폼 서버가 바로 알릴 수 있는 처리할 일 종류


def event_task(pid: str, ev: dict) -> dict:
    """플랫폼 서버가 새 문의를 바로 알린다(2026-11-29 '문의하기').
    수집기도 10분마다 같은 종류(kind)를 DB 에서 읽어 열고 닫으므로, 여기서는 새 줄만 넣고 한 번 알린다.
    이미 있는 줄이면(수집기가 먼저 봤으면) 다시 알리지 않는다."""
    kind = str(ev.get("kind") or "")
    ext = str(ev.get("id") or "")[:40]
    if kind not in EVENT_KINDS or not ext:
        return {"ok": False, "error": "kind/id"}
    label = str(ev.get("label") or "문의하기")[:60]
    title = str(ev.get("title") or "")[:200]
    sub = str(ev.get("sub") or "")[:300]
    with tx():
        if q1("SELECT 1 FROM tasks WHERE platform=? AND kind=? AND ext_id=?", pid, kind, ext):
            return {"ok": True, "new": False}
        ex("INSERT INTO tasks(platform, kind, ext_id, label, title, sub, created_at, link, alert, first_seen, open) "
           "VALUES(?,?,?,?,?,?,?,?,1,?,1)", pid, kind, ext, label, title, sub,
           ev.get("created_at") or iso(), str(ev.get("link") or "")[:300], iso())
    body = str(ev.get("body") or sub)
    notify.notify("request", f"[{platform_name(pid)}] {label}", f"{title}\n{body}"[:500], url=_task_url(pid, kind, ext),
                  sms_text=str(ev.get("sms") or f"{platform_name(pid)} {label}: {title[:50]}")[:80])
    return {"ok": True, "new": True}


# ─────────────────────────────────────────────────────────────────────────────
# 조건 판단
# ─────────────────────────────────────────────────────────────────────────────
def server_conditions(sid: str, snap: dict) -> Dict[str, dict]:
    act: Dict[str, dict] = {}
    label = _server_label(sid)
    for u in snap.get("units") or []:
        if not u.get("ok"):
            act[f"down:unit:{sid}:{u['unit']}"] = {
                "category": "down", "platform": u.get("platform", ""), "title": f"{u.get('name') or u['unit']} 꺼짐",
                "detail": f"{label} 의 서비스 {u['unit']} 상태: {u.get('state')}"}
    # 내부 주소는 두 번 연속 실패해야
    for p in snap.get("probes") or []:
        k = f"lp:{sid}:{p['name']}"
        fails = (kv_get(k, 0) + 1) if not p.get("ok") else 0
        kv_set(k, fails)
        if fails >= 2:
            act[f"down:local:{sid}:{p['name']}"] = {
                "category": "down", "platform": p.get("platform", ""), "title": f"{p['name']} 내부 응답 없음",
                "detail": f"{label} 안에서 확인: {p.get('code') or p.get('error') or '응답 없음'}"}
    sysd = snap.get("system") or {}
    for d in sysd.get("disks") or []:
        if (d.get("pct") or 0) >= float(env("OPS_DISK_PCT", "90")):
            act[f"infra:disk:{sid}:{d['mount']}"] = {
                "category": "infra", "severity": "warning", "platform": "",
                "title": f"{SERVER_NAMES.get(sid, {}).get('name', sid)} 디스크 {d['pct']}%",
                "detail": f"{label} {d['mount']} — {d.get('free_gb')}GB 남음"}
    for c in snap.get("certs") or []:
        if c.get("days_left") is not None and c["days_left"] <= float(env("OPS_CERT_DAYS", "7")):
            act[f"infra:cert:{c['name']}"] = {
                "category": "infra", "severity": "warning", "platform": _platform_of_host(c["name"]),
                "title": f"https 인증서 {c['name']} {max(0, int(c['days_left']))}일 남음",
                "detail": f"만료 {c.get('expires')} — certbot 자동 갱신 확인"}
    for b in snap.get("backups") or []:
        if not b.get("ok"):
            age = b.get("age_h")
            act[f"infra:backup:{sid}:{b['name']}"] = {
                "category": "infra", "severity": "warning", "platform": b.get("platform", ""),
                "title": f"{b['name']} 백업 안 됨",
                "detail": (f"마지막 백업 {age}시간 전 ({b.get('file')})" if age is not None else "백업 파일이 없습니다")}
    mq = snap.get("mailq") or {}
    if mq.get("deferred") is not None and mq["deferred"] >= int(env("OPS_MAILQ_DEFERRED", "20")):
        act[f"infra:mailq:{sid}"] = {"category": "infra", "severity": "warning", "platform": "mail",
                                     "title": f"메일 발송 밀림 {mq['deferred']}통",
                                     "detail": "postfix 대기열에 보내지 못한 메일이 쌓였습니다(postqueue -p)"}
    rows = q("SELECT cpu, mem, swap FROM samples WHERE server=? ORDER BY ts DESC LIMIT 10", sid)
    if len(rows) >= 10:
        for key, th, name in (("cpu", 90, "CPU"), ("mem", 92, "메모리"), ("swap", 80, "스왑")):
            if all((r[key] or 0) >= th for r in rows):
                act[f"resource:{key}:{sid}"] = {"category": "resource", "severity": "warning", "platform": "",
                                                "title": f"{SERVER_NAMES.get(sid, {}).get('name', sid)} {name} {rows[0][key]}%",
                                                "detail": f"{label} {name} {th}% 이상이 10분 넘게 이어짐"}
    return act


def _platform_of_host(host: str) -> str:
    for p in PLATFORMS["platforms"]:
        if host and host in p.get("url", ""):
            return p["id"]
    if host.startswith("udtschool"):
        return "udj"
    return ""


def error_conditions() -> Dict[str, dict]:
    act = {}
    t5, t15 = ago(minutes=5), ago(minutes=15)
    open_keys = {r["key"] for r in alerts.open_incidents("errors")}
    for pid in [p["id"] for p in PLATFORMS["platforms"]] + [""]:
        tr5 = val("SELECT SUM(n) FROM error_hits WHERE platform=? AND kind='trace' AND ts>=?", pid, t5, default=0)
        s5 = val("SELECT SUM(n) FROM error_hits WHERE platform=? AND kind='5xx' AND ts>=?", pid, t5, default=0)
        key = f"errors:{pid or 'server'}"
        hot = tr5 >= ERR_TRACE_THRESHOLD or s5 >= ERR_5XX_THRESHOLD
        if not hot and key in open_keys:
            any15 = val("SELECT SUM(n) FROM error_hits WHERE platform=? AND ts>=?", pid, t15, default=0)
            hot = any15 > 0
        if hot:
            top = q1("SELECT e.title FROM error_hits h JOIN errors e ON e.sig=h.sig WHERE h.platform=? AND h.ts>=? "
                     "GROUP BY h.sig ORDER BY SUM(h.n) DESC LIMIT 1", pid, t15)
            act[key] = {"category": "errors", "platform": pid,
                        "title": f"오류 급증 (5분 오류 {tr5}건 · 500 응답 {s5}건)",
                        "detail": (top or {}).get("title") or "서버 오류가 몰리고 있습니다",
                        "sms": f"{platform_name(pid)} 오류 급증: 5분 오류 {tr5}·500응답 {s5} ({kst_now():%H:%M})"}
    return act


def stale_conditions() -> Dict[str, dict]:
    act = {}
    cut = utcnow() - timedelta(seconds=STALE_SECONDS)
    for s in q("SELECT id, last_seen FROM servers"):
        ls = parse_iso(s["last_seen"])
        if ls and ls < cut:
            mins = round((utcnow() - ls).total_seconds() / 60)
            act[f"down:server:{s['id']}"] = {
                "category": "down", "platform": "", "title": f"{_server_label(s['id'])} 연락 끊김",
                "detail": f"{mins}분째 수집기 보고가 없습니다 — 서버가 꺼졌거나 수집기(ops-agent)가 멈췄습니다",
                "sms": f"{_server_label(s['id'])} 연락 끊김 {mins}분 ({kst_now():%H:%M})"}
    return act


# ─────────────────────────────────────────────────────────────────────────────
# 바깥 주소 찔러 보기
# ─────────────────────────────────────────────────────────────────────────────
def _probe(url: str, timeout: float = 10.0):
    t0 = time.time()
    req = urllib.request.Request(url, headers={"User-Agent": "ops-probe/1.0 (+ops.ggm.kr)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            r.read(2048)
            return r.status, round((time.time() - t0) * 1000), ""
    except urllib.error.HTTPError as e:
        return e.code, round((time.time() - t0) * 1000), ""
    except Exception as e:  # noqa: BLE001
        return None, round((time.time() - t0) * 1000), str(e)[:200]


def probe_all() -> Dict[str, dict]:
    jobs = [(p["id"], pr["name"], pr["url"]) for p in PLATFORMS["platforms"] for pr in p.get("probes", [])]
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda j: (j, _probe(j[2])), jobs))
    now = iso()
    act = {}
    with tx():
        for (pid, name, url), (code, ms, err) in results:
            ok = code is not None and code < 500
            row = q1("SELECT fails FROM probes WHERE name=?", name)
            fails = 0 if ok else ((row["fails"] if row else 0) + 1)
            ex("INSERT INTO probes(name, platform, url, ok, code, ms, at, fails, error, last_ok_at) VALUES(?,?,?,?,?,?,?,?,?,?) "
               "ON CONFLICT(name) DO UPDATE SET platform=excluded.platform, url=excluded.url, ok=excluded.ok, code=excluded.code, "
               "ms=excluded.ms, at=excluded.at, fails=excluded.fails, error=excluded.error, "
               "last_ok_at=COALESCE(excluded.last_ok_at, probes.last_ok_at)",
               name, pid, url, int(ok), code, ms, now, fails, err or None, now if ok else None)
            ex("INSERT INTO probe_samples(ts, name, ok, ms) VALUES(?,?,?,?)", now, name, int(ok), ms)
            if fails >= 2:
                act[f"down:site:{name}"] = {"category": "down", "platform": pid, "title": f"{name} 응답 없음",
                                            "detail": f"{url} → {code or err or '응답 없음'} ({fails}번 연속)",
                                            "sms": f"{name} 응답 없음 {code or ''} ({kst_now():%H:%M})"}
    return act


# ─────────────────────────────────────────────────────────────────────────────
# 아침 요약·청소
# ─────────────────────────────────────────────────────────────────────────────
def daily_summary(day: Optional[str] = None) -> str:
    day = day or (kst_now() - timedelta(days=1)).strftime("%Y-%m-%d")
    parts = []
    vis = []
    for p in PLATFORMS["platforms"]:
        v = val("SELECT visitors FROM traffic_daily WHERE day=? AND site=?", day, p["id"])
        if v:
            vis.append(f"{p['short']} {v}")
    if vis:
        parts.append("방문 " + "·".join(vis))
    sign = []
    for p in PLATFORMS["platforms"]:
        v = val("SELECT value FROM stats_daily WHERE day=? AND platform=? AND metric='users_today'", day, p["id"])
        if v:
            sign.append(f"{p['short']} {int(v)}")
    parts.append("가입 " + ("·".join(sign) if sign else "없음"))
    start = f"{day}T00:00:00+09:00"
    s_utc = iso(parse_iso(start))
    e_utc = iso(parse_iso(start) + timedelta(days=1))
    errs = val("SELECT SUM(n) FROM error_hits WHERE kind='trace' AND ts>=? AND ts<?", s_utc, e_utc, default=0)
    s5 = val("SELECT SUM(n) FROM error_hits WHERE kind='5xx' AND ts>=? AND ts<?", s_utc, e_utc, default=0)
    parts.append(f"오류 {errs}건·500응답 {s5}건")
    inc = val("SELECT COUNT(*) FROM incidents WHERE opened_at>=? AND opened_at<?", s_utc, e_utc, default=0)
    if inc:
        parts.append(f"장애 {inc}건")
    tasks = val("SELECT COUNT(*) FROM tasks WHERE open=1 AND alert=1", default=0)
    parts.append(f"남은 일 {tasks}건")
    unread = val("SELECT COUNT(*) FROM mails WHERE read=0 AND spam=0", default=0)
    if unread:
        parts.append(f"안 읽은 메일 {unread}통")
    return " / ".join(parts)


def cleanup():
    ex("DELETE FROM samples WHERE ts<?", ago(days=8))
    ex("DELETE FROM probe_samples WHERE ts<?", ago(days=8))
    ex("DELETE FROM error_hits WHERE ts<?", ago(days=31))
    ex("DELETE FROM notifications WHERE created_at<?", ago(days=90))
    ex("DELETE FROM rate WHERE ts<?", ago(days=1))
    ex("DELETE FROM login_codes WHERE created_at<?", ago(days=2))
    ex("DELETE FROM sessions WHERE expires_at<?", iso())
    ex("DELETE FROM mails WHERE received<? AND starred=0", ago(days=180))
    ex("DELETE FROM traffic_daily WHERE day<?", (kst_now() - timedelta(days=400)).strftime("%Y-%m-%d"))


def loop(stop: threading.Event):
    last_probe = 0.0
    last_clean = 0.0
    while not stop.is_set():
        t0 = time.time()
        try:
            if t0 - last_probe >= 60 and env("OPS_PROBES", "1") == "1":
                last_probe = t0
                alerts.sync("probe", probe_all())
            alerts.sync("errors", error_conditions())
            alerts.sync("stale", stale_conditions())
            now = kst_now()
            if now.strftime("%H:%M") >= env("OPS_DAILY_AT", "08:30") and kv_get("daily_sent") != now.strftime("%Y-%m-%d"):
                kv_set("daily_sent", now.strftime("%Y-%m-%d"))
                text = daily_summary()
                yday = (now - timedelta(days=1))
                notify.notify("daily", f"어제({yday:%m/%d}) 운영 요약", text, url="/", sms_text=f"어제({yday:%m/%d}) {text}")
            if t0 - last_clean >= 3600:
                last_clean = t0
                cleanup()
        except Exception:  # noqa: BLE001
            log.exception("운영실 주기 작업 실패")
        stop.wait(max(5.0, 30 - (time.time() - t0)))
