"""설정·DB·시간 도우미.

DB 는 SQLite 한 파일이다. 감시하는 쪽(PostgreSQL·nginx)이 죽어도 운영실은 살아서
문자를 보내야 하므로 일부러 PostgreSQL 에 기대지 않는다.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

KST = timezone(timedelta(hours=9))
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_dotenv(path: str):
    """KEY=VALUE 파일을 환경변수로(이미 있으면 그대로). 값 뒤 ' #' 은 주석."""
    try:
        with open(path, encoding="utf-8") as f:
            for ln in f:
                ln = ln.strip()
                if not ln or ln.startswith("#") or "=" not in ln:
                    continue
                k, _, v = ln.partition("=")
                k, v = k.strip(), v.strip()
                if v[:1] in "\"'" and v[-1:] == v[:1]:
                    v = v[1:-1]
                else:
                    v = re.split(r"\s+#", v, 1)[0].strip()
                os.environ.setdefault(k, v)
    except OSError:
        pass


_load_dotenv(os.path.join(BASE_DIR, ".env"))


def env(name: str, default: str = "") -> str:
    return (os.environ.get(name, default) or default).strip()


DATA_DIR = env("OPS_DATA_DIR", os.path.join(BASE_DIR, "data"))
os.makedirs(DATA_DIR, exist_ok=True)
DB_PATH = os.path.join(DATA_DIR, "ops.db")
PUBLIC_URL = env("OPS_PUBLIC_URL", "http://localhost:5310").rstrip("/")
DEV = env("OPS_DEV") == "1"


def agent_tokens() -> Dict[str, str]:
    """OPS_AGENT_TOKENS=A:토큰,B:토큰 → {토큰: 서버}"""
    out = {}
    for part in env("OPS_AGENT_TOKENS").split(","):
        sid, _, tok = part.strip().partition(":")
        if sid and len(tok) >= 24:
            out[tok] = sid
    return out


def event_tokens() -> Dict[str, str]:
    """OPS_EVENT_TOKENS=diary:토큰,udj:토큰 → {토큰: 플랫폼}. 각 플랫폼 서버가 새 문의를 바로 알릴 때 쓴다(2026-11-29)."""
    out = {}
    for part in env("OPS_EVENT_TOKENS").split(","):
        pid, _, tok = part.strip().partition(":")
        if pid and len(tok) >= 24:
            out[tok] = pid
    return out


def load_platforms() -> dict:
    path = env("OPS_PLATFORMS", os.path.join(BASE_DIR, "app", "platforms.json"))
    with open(path, encoding="utf-8") as f:
        return json.load(f)


PLATFORMS = load_platforms()
PLATFORM_IDS = [p["id"] for p in PLATFORMS["platforms"]]


def platform_name(pid: str) -> str:
    for p in PLATFORMS["platforms"]:
        if p["id"] == pid:
            return p["name"]
    return pid or "서버"


# ─── 시간 ───────────────────────────────────────────────────────────────────
def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt: Optional[datetime] = None) -> str:
    dt = dt or utcnow()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    try:
        s = s.replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def kst_now() -> datetime:
    return datetime.now(KST)


def kst_today() -> str:
    return kst_now().strftime("%Y-%m-%d")


def kst_hm(s: Optional[str] = None) -> str:
    dt = parse_iso(s) if s else utcnow()
    return dt.astimezone(KST).strftime("%H:%M") if dt else ""


def ago(minutes: float = 0, hours: float = 0, days: float = 0) -> str:
    return iso(utcnow() - timedelta(minutes=minutes, hours=hours, days=days))


# ─── DB ─────────────────────────────────────────────────────────────────────
_local = threading.local()
_schema_lock = threading.Lock()
_schema_done = False

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT NOT NULL UNIQUE,
  role TEXT NOT NULL DEFAULT 'member', active INTEGER NOT NULL DEFAULT 1,
  quiet_night INTEGER NOT NULL DEFAULT 0, sms_daily_cap INTEGER NOT NULL DEFAULT 40,
  recovery INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, last_login_at TEXT);
CREATE TABLE IF NOT EXISTS sessions(
  token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at TEXT NOT NULL, last_used_at TEXT NOT NULL, expires_at TEXT NOT NULL, ua TEXT);
CREATE TABLE IF NOT EXISTS invites(
  token_hash TEXT PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'member',
  created_by INTEGER, created_at TEXT NOT NULL, expires_at TEXT NOT NULL, used_at TEXT, used_by INTEGER);
CREATE TABLE IF NOT EXISTS login_codes(
  id INTEGER PRIMARY KEY, phone TEXT NOT NULL, code_hash TEXT NOT NULL, purpose TEXT NOT NULL,
  ref TEXT, created_at TEXT NOT NULL, expires_at TEXT NOT NULL, tries INTEGER NOT NULL DEFAULT 0,
  used INTEGER NOT NULL DEFAULT 0, ip TEXT);
CREATE INDEX IF NOT EXISTS ix_codes_phone ON login_codes(phone, created_at);
CREATE TABLE IF NOT EXISTS prefs(
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, category TEXT NOT NULL,
  sms INTEGER NOT NULL, push INTEGER NOT NULL, PRIMARY KEY(user_id, category));
CREATE TABLE IF NOT EXISTS push_subs(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  endpoint TEXT NOT NULL UNIQUE, p256dh TEXT NOT NULL, auth TEXT NOT NULL, ua TEXT,
  created_at TEXT NOT NULL, last_ok_at TEXT, fails INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS servers(
  id TEXT PRIMARY KEY, label TEXT, host TEXT, last_seen TEXT, snapshot TEXT, agent_version TEXT);
CREATE TABLE IF NOT EXISTS samples(
  ts TEXT NOT NULL, server TEXT NOT NULL, cpu REAL, mem REAL, disk REAL, load1 REAL, swap REAL);
CREATE INDEX IF NOT EXISTS ix_samples ON samples(server, ts);
CREATE TABLE IF NOT EXISTS traffic_daily(
  day TEXT NOT NULL, site TEXT NOT NULL, requests INTEGER, s5xx INTEGER, s4xx INTEGER,
  pageviews INTEGER, visitors INTEGER, PRIMARY KEY(day, site));
CREATE TABLE IF NOT EXISTS probes(
  name TEXT PRIMARY KEY, platform TEXT, url TEXT, ok INTEGER, code INTEGER, ms INTEGER,
  at TEXT, fails INTEGER NOT NULL DEFAULT 0, error TEXT, last_ok_at TEXT);
CREATE TABLE IF NOT EXISTS probe_samples(ts TEXT NOT NULL, name TEXT NOT NULL, ok INTEGER, ms INTEGER);
CREATE INDEX IF NOT EXISTS ix_probe_samples ON probe_samples(name, ts);
CREATE TABLE IF NOT EXISTS errors(
  sig TEXT PRIMARY KEY, platform TEXT, unit TEXT, server TEXT, title TEXT, where_ TEXT, sample TEXT,
  count INTEGER NOT NULL DEFAULT 0, first_at TEXT, last_at TEXT, status TEXT NOT NULL DEFAULT 'open',
  status_by TEXT, status_at TEXT);
CREATE TABLE IF NOT EXISTS error_hits(ts TEXT NOT NULL, sig TEXT, platform TEXT, kind TEXT NOT NULL, n INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS ix_error_hits ON error_hits(platform, ts);
CREATE TABLE IF NOT EXISTS mails(
  uid TEXT PRIMARY KEY, box TEXT NOT NULL, from_ TEXT, to_ TEXT, subject TEXT, date TEXT, received TEXT,
  body TEXT, attachments TEXT, spam INTEGER, auto INTEGER, read INTEGER NOT NULL DEFAULT 0,
  starred INTEGER NOT NULL DEFAULT 0, initial INTEGER NOT NULL DEFAULT 0, size_kb INTEGER);
CREATE INDEX IF NOT EXISTS ix_mails ON mails(box, received);
CREATE TABLE IF NOT EXISTS stats_daily(
  day TEXT NOT NULL, platform TEXT NOT NULL, metric TEXT NOT NULL, value REAL, PRIMARY KEY(day, platform, metric));
CREATE TABLE IF NOT EXISTS stats_latest(platform TEXT PRIMARY KEY, data TEXT, at TEXT, problems TEXT);
CREATE TABLE IF NOT EXISTS tasks(
  platform TEXT NOT NULL, kind TEXT NOT NULL, ext_id TEXT NOT NULL, label TEXT, title TEXT, sub TEXT,
  created_at TEXT, link TEXT, alert INTEGER NOT NULL DEFAULT 1, first_seen TEXT, open INTEGER NOT NULL DEFAULT 1,
  closed_at TEXT, PRIMARY KEY(platform, kind, ext_id));
CREATE TABLE IF NOT EXISTS incidents(
  id INTEGER PRIMARY KEY, key TEXT NOT NULL, source TEXT NOT NULL, category TEXT NOT NULL,
  severity TEXT NOT NULL, platform TEXT, title TEXT NOT NULL, detail TEXT, opened_at TEXT NOT NULL,
  closed_at TEXT, acked_by TEXT, acked_at TEXT, last_seen TEXT);
CREATE INDEX IF NOT EXISTS ix_incidents_open ON incidents(key, closed_at);
CREATE TABLE IF NOT EXISTS notifications(
  id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, user_id INTEGER, channel TEXT NOT NULL,
  category TEXT, title TEXT, body TEXT, url TEXT, status TEXT NOT NULL DEFAULT 'queued',
  error TEXT, sent_at TEXT);
CREATE INDEX IF NOT EXISTS ix_notifications ON notifications(status, channel);
CREATE INDEX IF NOT EXISTS ix_notifications_user ON notifications(user_id, created_at);
CREATE TABLE IF NOT EXISTS rate(key TEXT NOT NULL, ts TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_rate ON rate(key, ts);
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS acct_src(source TEXT PRIMARY KEY, rows TEXT NOT NULL, n INTEGER, at TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS accounts(
  key TEXT PRIMARY KEY, grp TEXT NOT NULL, name TEXT, email TEXT, role TEXT, school TEXT,
  signup TEXT NOT NULL, signup_note TEXT, uses TEXT, status TEXT, created_at TEXT, last_login_at TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS ix_accounts_signup ON accounts(signup, created_at);
CREATE INDEX IF NOT EXISTS ix_accounts_created ON accounts(created_at);
CREATE TABLE IF NOT EXISTS inquiry_log(
  id INTEGER PRIMARY KEY, platform TEXT NOT NULL, ext_id TEXT NOT NULL, action TEXT NOT NULL, by_name TEXT, text TEXT, at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_inquiry_log ON inquiry_log(platform, ext_id);
CREATE TABLE IF NOT EXISTS sales_src(source TEXT PRIMARY KEY, rows TEXT NOT NULL, n INTEGER, at TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS guardian_nonce(nonce TEXT PRIMARY KEY, at TEXT NOT NULL);
"""


def conn() -> sqlite3.Connection:
    global _schema_done
    c = getattr(_local, "c", None)
    if c is None:
        c = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA busy_timeout=15000")
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA synchronous=NORMAL")
        _local.c = c
        if not _schema_done:
            with _schema_lock:
                if not _schema_done:
                    c.executescript(SCHEMA)
                    _schema_done = True
    return c


def reset_connection():
    """시험용: DB 파일을 바꾼 뒤 연결을 새로."""
    global _schema_done
    c = getattr(_local, "c", None)
    if c is not None:
        c.close()
    _local.c = None
    _schema_done = False


def q(sql: str, *args) -> List[dict]:
    return [dict(r) for r in conn().execute(sql, args).fetchall()]


def q1(sql: str, *args) -> Optional[dict]:
    r = conn().execute(sql, args).fetchone()
    return dict(r) if r else None


def val(sql: str, *args, default=None):
    r = conn().execute(sql, args).fetchone()
    return r[0] if r and r[0] is not None else default


def ex(sql: str, *args) -> int:
    cur = conn().execute(sql, args)
    return cur.lastrowid if sql.lstrip().upper().startswith("INSERT") else cur.rowcount


def exmany(sql: str, rows: Iterable) -> None:
    conn().executemany(sql, rows)


_tx_lock = threading.RLock()


@contextmanager
def tx():
    """쓰기 묶음. SQLite 는 쓰기를 한 번에 하나만 하므로 프로세스 안에서도 줄을 세운다."""
    with _tx_lock:
        c = conn()
        c.execute("BEGIN IMMEDIATE")
        try:
            yield c
            c.execute("COMMIT")
        except BaseException:
            c.execute("ROLLBACK")
            raise


def kv_get(key: str, default: Any = None) -> Any:
    v = val("SELECT value FROM kv WHERE key=?", key)
    if v is None:
        return default
    try:
        return json.loads(v)
    except ValueError:
        return v


def kv_set(key: str, value: Any) -> None:
    ex("INSERT INTO kv(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
       key, json.dumps(value, ensure_ascii=False))


def norm_phone(p: str) -> str:
    d = re.sub(r"\D", "", p or "")
    if d.startswith("82") and len(d) >= 11:
        d = "0" + d[2:]
    return d


def phone_ok(p: str) -> bool:
    return bool(re.fullmatch(r"01[016789]\d{7,8}", p or ""))


def mask_phone(p: str) -> str:
    p = norm_phone(p)
    if len(p) < 10:
        return p
    return f"{p[:3]}-****-{p[-4:]}"


def fmt_phone(p: str) -> str:
    p = norm_phone(p)
    if len(p) == 11:
        return f"{p[:3]}-{p[3:7]}-{p[7:]}"
    if len(p) == 10:
        return f"{p[:3]}-{p[3:6]}-{p[6:]}"
    return p
