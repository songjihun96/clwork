#!/usr/bin/env python3
"""운영실 수집기 — 서버마다 하나씩 돌며 1분마다 운영실(관제 서버)에 보고한다.

무엇을 모으나
  - 서버 상태: CPU·메모리·스왑·디스크·부하, systemd 서비스 생사, 내부 주소 응답
  - 접속: nginx 접근 로그에서 사이트별 오늘 방문자·요청·5xx
  - 오류: journalctl 에서 파이썬 Traceback·[ERROR]·WORKER TIMEOUT 등을 묶어 한 건으로
  - 10분마다: https 인증서 남은 날, 백업 파일 나이, 플랫폼별 통계·처리할 일(DB 읽기 전용)
  - 받은 메일: Maildir 받은편지함에 새로 들어온 메일(보낸 사람·제목·본문 앞부분)
  - 메일 대기열(postfix)

왜 이렇게 만들었나
  - 표준 라이브러리만 쓴다. 서버에 pip 설치 없이 python3 하나로 돈다.
  - 감시 대상(PostgreSQL·nginx)이 죽어도 수집기는 돈다. DB 는 psql 을 따로 불러 읽는다.
  - 관제 서버에 못 보내면 오류·메일을 쌓아 두었다가 다음에 보낸다.
  - 관제 서버가 3분 넘게 응답이 없으면(=관제 서버나 그 서버가 죽음) 수집기가 직접
    SENS 로 문자를 보낸다(watchdog). 받을 번호는 평소 관제 서버가 응답으로 알려 준다.

실행
  python3 ops_agent.py              # 1분마다 계속(systemd ops-agent.service)
  python3 ops_agent.py --once --dry # 한 번만 모아서 화면에 찍고 보내지 않음
"""

from __future__ import annotations

import base64
import glob
import gzip
import hashlib
import hmac
import html
import json
import os
import re
import socket
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
from email.utils import parsedate_to_datetime
from typing import Dict, List, Optional, Tuple

KST = timezone(timedelta(hours=9))
CONFIG_PATH = os.environ.get("OPS_AGENT_CONFIG", "/etc/ops-agent/config.json")
VERSION = "1.2"

# ─────────────────────────────────────────────────────────────────────────────
# 가리기: 오류 내용에 토큰·비밀번호가 섞여 휴대폰 화면에 뜨지 않게
# ─────────────────────────────────────────────────────────────────────────────
_MASKS = [
    (re.compile(r"eyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}"), "[토큰]"),
    (re.compile(r"(?i)\b(token|access_token|refresh_token|password|passwd|pw|secret|api_key|apikey|key|code|otp)=([^&\s\"']+)"), r"\1=[가림]"),
    (re.compile(r"(?i)(authorization['\"]?\s*[:=]\s*['\"]?(?:bearer|basic)\s+)[^\s'\"]+"), r"\1[가림]"),
    (re.compile(r"(?i)(postgres(?:ql)?(?:\+\w+)?://[^:/\s]+:)[^@\s]+@"), r"\1[가림]@"),
]


def mask(text: str) -> str:
    for rx, rep in _MASKS:
        text = rx.sub(rep, text)
    return text


def now_kst() -> datetime:
    return datetime.now(KST)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def log(*a):
    print(now_kst().strftime("%m-%d %H:%M:%S"), *a, flush=True)


def run(cmd: List[str], timeout: float = 15.0, input_text: Optional[str] = None) -> Tuple[int, str, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, input=input_text,
                           cwd="/tmp" if os.path.isdir("/tmp") else None)
        return p.returncode, p.stdout, p.stderr
    except FileNotFoundError:
        return 127, "", f"{cmd[0]} 없음"
    except subprocess.TimeoutExpired:
        return 124, "", "시간 초과"


# ─────────────────────────────────────────────────────────────────────────────
# 상태 저장(로그 위치·journal 커서·본 메일·보내지 못한 것)
# ─────────────────────────────────────────────────────────────────────────────
class State:
    def __init__(self, path: str):
        self.path = path
        self.d: dict = {}
        try:
            with open(path, encoding="utf-8") as f:
                self.d = json.load(f)
        except (OSError, ValueError):
            self.d = {}

    def get(self, k, default):
        if k not in self.d:
            self.d[k] = default
        return self.d[k]

    def save(self):
        tmp = self.path + ".tmp"
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.d, f, ensure_ascii=False)
        os.replace(tmp, self.path)


# ─────────────────────────────────────────────────────────────────────────────
# 서버 상태
# ─────────────────────────────────────────────────────────────────────────────
def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


_cpu_prev: Optional[Tuple[int, int]] = None


def cpu_percent() -> Optional[float]:
    global _cpu_prev
    line = _read("/proc/stat").splitlines()[:1]
    if not line:
        return None
    vals = [int(x) for x in line[0].split()[1:]]
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
    total = sum(vals)
    prev, _cpu_prev = _cpu_prev, (idle, total)
    if not prev or total == prev[1]:
        return None
    return round(100.0 * (1 - (idle - prev[0]) / (total - prev[1])), 1)


def system_section(cfg: dict) -> dict:
    mem = {}
    for ln in _read("/proc/meminfo").splitlines():
        k, _, v = ln.partition(":")
        try:
            mem[k] = int(v.strip().split()[0])
        except (ValueError, IndexError):
            pass
    mt, ma = mem.get("MemTotal", 0), mem.get("MemAvailable", 0)
    st, sf = mem.get("SwapTotal", 0), mem.get("SwapFree", 0)
    disks = []
    for mnt in cfg.get("disks", ["/"]):
        try:
            s = os.statvfs(mnt)
            total = s.f_blocks * s.f_frsize
            free = s.f_bavail * s.f_frsize
            disks.append({"mount": mnt, "total_gb": round(total / 1e9, 1),
                          "free_gb": round(free / 1e9, 1),
                          "pct": round(100.0 * (1 - free / total), 1) if total else 0})
        except OSError:
            pass
    load = _read("/proc/loadavg").split()
    up = _read("/proc/uptime").split()
    return {
        "cpu": cpu_percent(),
        "cores": os.cpu_count(),
        "mem_pct": round(100.0 * (1 - ma / mt), 1) if mt else None,
        "mem_total_mb": mt // 1024,
        "swap_pct": round(100.0 * (1 - sf / st), 1) if st else 0,
        "load1": float(load[0]) if load else None,
        "load5": float(load[1]) if len(load) > 1 else None,
        "uptime_h": round(float(up[0]) / 3600, 1) if up else None,
        "disks": disks,
    }


def units_section(cfg: dict) -> List[dict]:
    units = cfg.get("units", [])
    if not units:
        return []
    names = [u["unit"] for u in units]
    _, out, _ = run(["systemctl", "is-active", *names], timeout=10)
    states = out.split()
    res = []
    for i, u in enumerate(units):
        st = states[i] if i < len(states) else "unknown"
        res.append({"unit": u["unit"], "name": u.get("name", u["unit"]),
                    "platform": u.get("platform", ""), "state": st, "ok": st == "active"})
    return res


def probe(url: str, timeout: float = 6.0) -> Tuple[Optional[int], float, str]:
    t0 = time.time()
    req = urllib.request.Request(url, headers={"User-Agent": "ops-probe/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, round((time.time() - t0) * 1000), ""
    except urllib.error.HTTPError as e:
        return e.code, round((time.time() - t0) * 1000), ""
    except Exception as e:  # noqa: BLE001
        return None, round((time.time() - t0) * 1000), str(e)[:160]


def probes_section(cfg: dict) -> List[dict]:
    res = []
    for p in cfg.get("probes", []):
        code, ms, err = probe(p["url"])
        res.append({"name": p["name"], "platform": p.get("platform", ""), "code": code, "ms": ms,
                    "ok": code is not None and code < 500, "error": err})
    return res


def certs_section(cfg: dict) -> List[dict]:
    base = cfg.get("certs_dir", "/etc/letsencrypt/live")
    res = []
    for d in sorted(glob.glob(os.path.join(base, "*"))):
        pem = os.path.join(d, "cert.pem")
        if not os.path.exists(pem):
            continue
        _, out, _ = run(["openssl", "x509", "-enddate", "-noout", "-in", pem], timeout=5)
        m = re.search(r"notAfter=(.+)", out)
        if not m:
            continue
        try:
            end = datetime.strptime(m.group(1).strip(), "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        res.append({"name": os.path.basename(d), "expires": iso(end),
                    "days_left": round((end - datetime.now(timezone.utc)).total_seconds() / 86400, 1)})
    return res


def backups_section(cfg: dict) -> List[dict]:
    res = []
    for b in cfg.get("backups", []):
        files = [f for pat in (b["glob"] if isinstance(b["glob"], list) else [b["glob"]]) for f in glob.glob(pat)]
        newest = max(files, key=lambda f: os.path.getmtime(f)) if files else None
        if newest:
            mt = os.path.getmtime(newest)
            age_h = round((time.time() - mt) / 3600, 1)
            size = os.path.getsize(newest)
        else:
            age_h, size = None, 0
        res.append({"name": b["name"], "platform": b.get("platform", ""), "age_h": age_h,
                    "max_age_h": b.get("max_age_h", 26), "size_kb": size // 1024,
                    "file": os.path.basename(newest) if newest else "",
                    "ok": age_h is not None and age_h <= b.get("max_age_h", 26) and size >= b.get("min_kb", 1) * 1024})
    return res


def mailq_section(cfg: dict) -> Optional[dict]:
    if not cfg.get("postfix"):
        return None
    code, out, _ = run(["postqueue", "-j"], timeout=10)
    if code != 0:
        return {"ok": False, "count": None}
    n, deferred = 0, 0
    for ln in out.splitlines():
        if not ln.strip():
            continue
        n += 1
        try:
            if json.loads(ln).get("queue_name") == "deferred":
                deferred += 1
        except ValueError:
            pass
    return {"ok": True, "count": n, "deferred": deferred}


# ─────────────────────────────────────────────────────────────────────────────
# nginx 접근 로그
# ─────────────────────────────────────────────────────────────────────────────
LOG_RX = re.compile(
    r'^(?:(?P<host>\S+) )?(?P<ip>\S+) \S+ \S+ \[(?P<ts>[^\]]+)\] "(?P<req>[^"]*)" (?P<status>\d{3}) \S+'
    r'(?: "(?P<ref>[^"]*)" "(?P<ua>[^"]*)")?'
)
BOT_RX = re.compile(r"(?i)bot|spider|crawl|slurp|facebookexternalhit|curl|wget|python-|go-http|headless|ops-probe|scan|zgrab|masscan|nmap|uptime|monitor")
STATIC_RX = re.compile(r"\.(?:js|css|png|jpe?g|gif|svg|ico|webp|woff2?|ttf|map|mp4|webm|txt|xml)(?:\?|$)")


def parse_log_line(line: str) -> Optional[dict]:
    m = LOG_RX.match(line)
    if not m:
        return None
    try:
        ts = datetime.strptime(m.group("ts"), "%d/%b/%Y:%H:%M:%S %z")
    except ValueError:
        return None
    req = m.group("req").split()
    return {"host": (m.group("host") or "").lower(), "ip": m.group("ip"), "ts": ts,
            "method": req[0] if req else "", "path": req[1] if len(req) > 1 else "",
            "status": int(m.group("status")), "ua": m.group("ua") or ""}


def _read_new(path: str, st: dict, first_tail: int = 8 * 1024 * 1024) -> List[str]:
    """지난번 읽은 곳부터 새로 쌓인 줄만. 로그가 돌려지면(.1 로 이름이 바뀌면) 남은 부분도 읽는다."""
    lines: List[str] = []
    try:
        s = os.stat(path)
    except OSError:
        return lines
    rec = st.get(path)
    if rec is None:
        start = max(0, s.st_size - first_tail)
        rec = {"ino": s.st_ino, "pos": start, "first": True}
    if rec["ino"] != s.st_ino:
        old = path + ".1"
        try:
            if os.stat(old).st_ino == rec["ino"]:
                with open(old, "rb") as f:
                    f.seek(rec["pos"])
                    lines += f.read().decode("utf-8", "replace").splitlines()
        except OSError:
            pass
        rec = {"ino": s.st_ino, "pos": 0}
    if s.st_size < rec["pos"]:
        rec["pos"] = 0
    with open(path, "rb") as f:
        f.seek(rec["pos"])
        data = f.read(64 * 1024 * 1024)
    cut = data.rfind(b"\n")
    if cut >= 0:
        data = data[: cut + 1]
        rec["pos"] += len(data)
        text = data.decode("utf-8", "replace").splitlines()
        if rec.pop("first", False) and text:
            text = text[1:]  # 중간부터 읽었으니 첫 줄은 잘렸을 수 있다
        lines += text
    st[path] = rec
    return lines


_UNIQ: Dict[Tuple[str, str], set] = {}


def traffic_section(cfg: dict, state: State) -> dict:
    """사이트별 오늘(한국 시각) 누계와 최근 5xx. 누계는 상태 파일에 쌓아 재시작해도 이어진다."""
    offsets = state.get("log_offsets", {})
    days = state.get("traffic_days", {})  # {day: {site: {req, s5, s4, pv, uniq: [..]}}}
    today = now_kst().strftime("%Y-%m-%d")
    keep_from = (now_kst() - timedelta(days=1)).strftime("%Y-%m-%d")
    recent: Dict[str, dict] = {}
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=6)
    hosts = {k.lower(): v for k, v in cfg.get("log_hosts", {}).items()}
    for spec in cfg.get("logs", []):
        for line in _read_new(spec["path"], offsets):
            h = parse_log_line(line)
            if not h:
                continue
            site = spec.get("site") or hosts.get(h["host"]) or next(
                (v for k, v in hosts.items() if k.startswith(".") and h["host"].endswith(k)), "")
            if not site:
                continue
            day = h["ts"].astimezone(KST).strftime("%Y-%m-%d")
            c = days.setdefault(day, {}).setdefault(site, {"req": 0, "s5": 0, "s4": 0, "pv": 0, "uniq": []})
            uset = _UNIQ.get((day, site))
            if uset is None:
                uset = _UNIQ[(day, site)] = set(c["uniq"])
            c["req"] += 1
            bot = bool(BOT_RX.search(h["ua"])) or not h["ua"]
            if h["status"] >= 500:
                c["s5"] += 1
                if h["ts"] >= cutoff:
                    r = recent.setdefault(site, {"s5": 0, "paths": {}})
                    r["s5"] += 1
                    p = mask(h["path"].split("?")[0])[:120]
                    r["paths"][f"{h['status']} {h['method']} {p}"] = r["paths"].get(f"{h['status']} {h['method']} {p}", 0) + 1
            elif h["status"] >= 400:
                c["s4"] += 1
            if not bot and h["method"] == "GET" and h["status"] < 400 and not STATIC_RX.search(h["path"]) \
                    and not h["path"].startswith("/api/"):
                c["pv"] += 1
            if not bot and h["status"] < 400:
                key = hashlib.sha1(f"{h['ip']}|{h['ua']}".encode()).hexdigest()[:10]
                if key not in uset and len(uset) < 50000:
                    uset.add(key)
                    c["uniq"].append(key)
    for d in list(days):
        if d < keep_from:
            days.pop(d)
    for k in list(_UNIQ):
        if k[0] < keep_from:
            _UNIQ.pop(k)
    # 설정에서 뺀 사이트는 상태 파일에 남은 누계도 보내지 않는다
    known = {spec["site"] for spec in cfg.get("logs", []) if spec.get("site")} | set(hosts.values())
    for d in days.values():
        for s in [s for s in d if s not in known]:
            d.pop(s)
    out = {}
    for day in sorted(days):
        out[day] = {s: {"requests": c["req"], "s5xx": c["s5"], "s4xx": c["s4"], "pageviews": c["pv"],
                        "visitors": len(c["uniq"])} for s, c in days[day].items()}
    for r in recent.values():
        r["paths"] = sorted(r["paths"].items(), key=lambda kv: -kv[1])[:5]
    return {"days": out, "recent": recent}


# ─────────────────────────────────────────────────────────────────────────────
# journal 오류 묶기
# ─────────────────────────────────────────────────────────────────────────────
EXC_RX = re.compile(r"^([A-Za-z_][\w.]*(?:Error|Exception|Exit|Interrupt|Timeout|Warning|Failure|Fault|Denied|Refused)|[a-z_][\w]*(?:\.[a-z_]\w*)+\.[A-Z]\w*)(?::\s|:?$)")
HEADER_RX = re.compile(r"Exception in ASGI application|Error handling request|Exception in worker process|Exception in callback|Unhandled exception|Exception on /|Task exception was never retrieved")
SINGLE_RX = re.compile(r"\[(ERROR|CRITICAL)\]|^(ERROR|CRITICAL)[:\s]|\bWORKER TIMEOUT\b|was sent SIGKILL|Out of memory|Killed process|segfault|^FATAL:|Worker failed to boot", re.I)
LOGLINE_RX = re.compile(r"^(\[\d{4}-\d\d-\d\d|(?:INFO|WARNING|ERROR|DEBUG|CRITICAL)[:\s]|\d{4}-\d\d-\d\d[ T]\d\d:|\d{1,3}(?:\.\d{1,3}){3}[: -])")
# 재시작·배포 때 늘 나오는 정상 기록(오류로 세지 않음)
NOISE_RX = re.compile(r"was sent SIGTERM|Handling signal: (term|hup|int)|Worker exiting|Shutting down: Master")
NL = chr(10)
INDENT = (" ", chr(9))
STRIP_PREFIX_RX = re.compile(r"^\[\d{4}-\d\d-\d\d [\d:]+ [+-]\d{4}\] \[\d+\] ")


def _norm(s: str) -> str:
    s = re.sub(r"0x[0-9a-fA-F]+", "0x#", s)
    s = re.sub(r"\d+", "#", s)
    s = re.sub(r"'[^']{20,}'", "'…'", s)
    s = re.sub(r'"[^"]{20,}"', '"…"', s)
    return s[:200]


class TraceGrouper:
    """같은 서비스·같은 프로세스에서 나온 줄을 Traceback 한 덩어리로 묶는다.

    규칙: 'Traceback (most recent call last)' 로 시작해서, 다음 '로그 머리가 붙은 줄'
    (gunicorn [날짜] / uvicorn INFO: / IP 로 시작하는 접근 줄)이 나오기 전까지가 한 덩어리.
    'Exception in ASGI application' 같은 머리줄은 바로 뒤 Traceback 에 붙인다.
    """

    def __init__(self, unit_platform: Dict[str, str]):
        self.unit_platform = unit_platform
        self.open: Dict[Tuple[str, str], dict] = {}
        self.events: List[dict] = []

    def _emit(self, unit: str, lines: List[str], ts: float):
        lines = [mask(x) for x in lines]
        while lines and not lines[-1].strip():
            lines.pop()
        exc = ""
        for ln in reversed(lines):
            if not ln.startswith(INDENT) and EXC_RX.match(ln.strip()):
                exc = ln.strip()
                break
        loc = ""
        for ln in reversed(lines):
            m = re.search(r'File "([^"]+)", line (\d+), in (\S+)', ln)
            if m and "site-packages" not in m.group(1) and "/usr/lib/python" not in m.group(1) \
                    and not m.group(1).startswith("<"):
                loc = f"{m.group(1).split('/app/')[-1].split('/')[-1]}:{m.group(2)} {m.group(3)}"
                break
        first = next((STRIP_PREFIX_RX.sub("", x).strip() for x in lines if x.strip()), "오류")
        title = exc or first
        sig_src = f"{unit}|{_norm(title)}|{re.sub(r':[0-9]+ ', ' ', loc)}"
        sig = hashlib.sha1(sig_src.encode()).hexdigest()[:14]
        sample = NL.join(lines[-80:])[-8000:]
        self.events.append({"sig": sig, "unit": unit, "platform": self.unit_platform.get(unit, ""),
                            "title": title[:220], "where": loc[:160], "sample": sample,
                            "at": iso(datetime.fromtimestamp(ts, timezone.utc)), "count": 1})

    def feed(self, unit: str, pid: str, msg: str, ts: float, prio: int = 6):
        key = (unit, pid)
        s = msg.strip()
        blk = self.open.get(key)
        if blk is not None:
            if blk["tb"]:
                cont = not LOGLINE_RX.match(s) and (blk["after_exc"] < 12) and len(blk["lines"]) < 400
                if cont:
                    blk["lines"].append(msg)
                    blk["ts"] = ts
                    if s.startswith("Traceback (most recent") or msg.startswith(INDENT):
                        blk["after_exc"] = 0  # 이어지는 Traceback(원인 → 다음 오류)의 본문
                    elif EXC_RX.match(s):
                        blk["after_exc"] = 0
                        blk["seen_exc"] = True
                    elif blk["seen_exc"] and s:
                        blk["after_exc"] += 1
                    return
                self._close(key)
            else:
                if s.startswith("Traceback (most recent"):
                    blk.update({"tb": True, "ts": ts})
                    blk["lines"].append(msg)
                    return
                if not s:
                    return
                self._close(key)
        if s.startswith("Traceback (most recent"):
            self.open[key] = {"lines": [msg], "tb": True, "ts": ts, "unit": unit, "seen_exc": False, "after_exc": 0}
            return
        if HEADER_RX.search(s):
            self.open[key] = {"lines": [msg], "tb": False, "ts": ts, "unit": unit, "seen_exc": False, "after_exc": 0}
            return
        if NOISE_RX.search(s):
            return
        if prio <= 3 or SINGLE_RX.search(s):
            self._emit(unit, [msg], ts)

    def _close(self, key):
        blk = self.open.pop(key, None)
        if blk:
            self._emit(blk["unit"], blk["lines"], blk["ts"])

    def flush(self):
        for key in list(self.open):
            self._close(key)


def journal_errors(cfg: dict, state: State) -> List[dict]:
    units = cfg.get("journal_units") or [u["unit"] for u in cfg.get("units", []) if u.get("journal", True)]
    if not units:
        return []
    unit_platform = {u["unit"]: u.get("platform", "") for u in cfg.get("units", [])}
    for u in units:
        unit_platform.setdefault(u, "")
    cmd = ["journalctl", "--no-pager", "-q", "-o", "json"]
    for u in units:
        cmd += ["-u", u]
    cur = state.d.get("journal_cursor")
    if cur:
        cmd += ["--after-cursor", cur]
    else:
        cmd += ["--since", "-15min"]
    code, out, err = run(cmd, timeout=30)
    if code not in (0, 1):
        log("journalctl 실패", err[:200])
        return []
    g = TraceGrouper(unit_platform)
    last_cursor = cur
    for ln in out.splitlines():
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        last_cursor = e.get("__CURSOR", last_cursor)
        msg = e.get("MESSAGE", "")
        if isinstance(msg, list):
            msg = bytes(msg).decode("utf-8", "replace")
        if not isinstance(msg, str):
            continue
        unit = e.get("_SYSTEMD_UNIT", "") or e.get("UNIT", "")
        unit = unit[:-8] if unit.endswith(".service") else unit
        try:
            prio = int(e.get("PRIORITY", 6))
        except ValueError:
            prio = 6
        ts = int(e.get("__REALTIME_TIMESTAMP", time.time() * 1e6)) / 1e6
        for part in msg.split("\n"):
            g.feed(unit, str(e.get("_PID", "")), part, ts, prio)
    g.flush()
    if last_cursor:
        state.d["journal_cursor"] = last_cursor
    # 같은 묶음은 합친다
    merged: Dict[str, dict] = {}
    for ev in g.events:
        m = merged.get(ev["sig"])
        if m:
            m["count"] += 1
            m["at"] = ev["at"]
            m["sample"] = ev["sample"]
        else:
            merged[ev["sig"]] = ev
    return list(merged.values())


# ─────────────────────────────────────────────────────────────────────────────
# 받은 메일(Maildir 받은편지함)
# ─────────────────────────────────────────────────────────────────────────────
TAG_RX = re.compile(r"<[^>]+>")


def html_to_text(s: str) -> str:
    s = re.sub(r"(?is)<(script|style|head)[^>]*>.*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</li>|</h\d>", "\n", s)
    s = TAG_RX.sub("", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\n\s*\n\s*\n+", "\n\n", s)
    return s.strip()


def parse_mail(raw: bytes) -> dict:
    msg = BytesParser(policy=policy.default).parsebytes(raw)

    def h(name):
        try:
            v = msg.get(name)
            return str(v) if v is not None else ""
        except Exception:  # noqa: BLE001 — 깨진 머리글
            return ""

    body = ""
    try:
        part = msg.get_body(preferencelist=("plain", "html"))
        if part is not None:
            content = part.get_content()
            body = html_to_text(content) if part.get_content_subtype() == "html" else content
    except Exception:  # noqa: BLE001
        try:
            body = raw.decode("utf-8", "replace").split("\n\n", 1)[-1]
        except Exception:  # noqa: BLE001
            body = ""
    files = []
    try:
        for p in msg.iter_attachments():
            fn = p.get_filename()
            if fn:
                files.append(fn[:120])
    except Exception:  # noqa: BLE001
        pass
    date = None
    try:
        if h("Date"):
            date = parsedate_to_datetime(h("Date"))
            if date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        date = None
    spam_hdr = (h("X-Spam") + " " + h("X-Spam-Flag") + " " + h("X-Spam-Status")).lower()
    return {
        "from": h("From")[:300], "to": h("To")[:300], "subject": h("Subject")[:300] or "(제목 없음)",
        "date": iso(date) if date else None, "message_id": h("Message-ID")[:300],
        "spam": spam_hdr.strip().startswith("yes") or " yes" in spam_hdr,
        "body": (body or "").strip()[:20000], "attachments": files[:20],
        "auto": bool(h("Auto-Submitted") and h("Auto-Submitted").lower() != "no") or bool(h("X-Autoreply")),
    }


def mail_section(cfg: dict, state: State, limit: int = 40) -> List[dict]:
    seen_all = state.get("mail_seen", {})
    pending = state.get("mail_pending", [])
    if len(pending) >= limit:
        return pending
    for box in cfg.get("maildirs", []):
        root = box["path"]
        if not os.path.isdir(root):
            continue
        first = box["box"] not in seen_all
        seen = set(seen_all.get(box["box"], []))
        files = []
        for sub in ("new", "cur"):
            for fn in os.listdir(os.path.join(root, sub)) if os.path.isdir(os.path.join(root, sub)) else []:
                base = fn.split(":2,")[0]
                if base in seen:
                    continue
                full = os.path.join(root, sub, fn)
                try:
                    mt = os.path.getmtime(full)
                except OSError:
                    continue
                files.append((mt, base, full, fn))
        files.sort()
        recent_cut = time.time() - 14 * 86400
        for mt, base, full, fn in files:
            seen.add(base)
            if first and mt < recent_cut:
                continue
            if len(pending) >= limit:
                seen.discard(base)  # 다음 번에
                continue
            try:
                with open(full, "rb") as f:
                    raw = f.read(3 * 1024 * 1024)
                m = parse_mail(raw)
            except Exception as e:  # noqa: BLE001
                m = {"from": "", "to": "", "subject": f"(읽지 못한 메일: {e})"[:200], "date": None,
                     "message_id": "", "spam": False, "body": "", "attachments": [], "auto": False}
            flags = fn.split(":2,")[1] if ":2," in fn else ""
            m.update({"box": box["box"], "uid": hashlib.sha1(f"{box['box']}|{base}".encode()).hexdigest()[:20],
                      "received": iso(datetime.fromtimestamp(mt, timezone.utc)),
                      "read_in_box": "S" in flags, "initial": first, "size_kb": os.path.getsize(full) // 1024})
            pending.append(m)
        seen_all[box["box"]] = sorted(seen)[-5000:]
    state.d["mail_pending"] = pending
    return pending


# ─────────────────────────────────────────────────────────────────────────────
# 플랫폼별 통계·처리할 일(읽기 전용)
# ─────────────────────────────────────────────────────────────────────────────
def psql_json(db: str, sql: str):
    cmd = ["psql", "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1", "-d", db,
           "-c", "SET default_transaction_read_only = on; SET statement_timeout = '8s';", "-c", sql]
    kw = {}
    if os.geteuid() == 0:
        # runuser/sudo 는 부를 때마다 PAM 세션 기록을 남기므로 파이썬이 직접 postgres 로 바꿔 실행한다
        kw = {"user": "postgres", "group": "postgres", "extra_groups": [],
              "env": {"PATH": "/usr/bin:/bin", "HOME": "/tmp", "LANG": "C.UTF-8"}}
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=20, cwd="/tmp", **kw)
        code, out, err = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        raise RuntimeError("시간 초과")
    if code != 0:
        raise RuntimeError((err or out).strip()[:300])
    out = out.strip()
    return json.loads(out) if out else None


SQL_MACROS = {
    # DB 에 UTC 로 적는 앱(UDJ·기록해·준비해·LMS)의 '오늘 0시(한국)'
    "{TODAY}": "(date_trunc('day', now() at time zone 'Asia/Seoul') - interval '9 hours')",
    # DB 에 한국 시각으로 적는 앱(강사잇다)
    "{TODAY_KST}": "date_trunc('day', now() at time zone 'Asia/Seoul')",
    "{DAYS3}": "(now() at time zone 'UTC' - interval '3 days')",
}


def sql_expand(sql: str) -> str:
    for k, v in SQL_MACROS.items():
        sql = sql.replace(k, v)
    return sql


def stats_section(cfg: dict) -> Tuple[List[dict], List[dict], List[dict]]:
    metrics, tasks, problems = [], [], []
    for p in cfg.get("stats", []):
        if p.get("metrics"):
            sql = sql_expand("select json_build_object(" + ", ".join(
                f"'{k}', ({v})" for k, v in p["metrics"].items()) + ")")
            try:
                vals = psql_json(p["db"], sql) or {}
                metrics.append({"platform": p["platform"], "values": vals})
            except Exception as e:  # noqa: BLE001
                problems.append({"platform": p["platform"], "what": "통계", "error": str(e)})
        for t in p.get("tasks", []):
            sql = sql_expand(f"select coalesce(json_agg(t), '[]'::json) from ({t['sql']} limit 100) t")
            try:
                rows = psql_json(p["db"], sql) or []
                suffix = "+09:00" if p.get("tz") == "kst" else "Z"
                for r in rows:
                    ca = r.get("created_at")
                    if isinstance(ca, str) and not re.search(r"(Z|[+-]\d\d:?\d\d)$", ca):
                        r["created_at"] = ca + suffix
                tasks.append({"platform": p["platform"], "kind": t["kind"], "label": t["label"],
                              "link": t.get("link", ""), "category": t.get("category", "request"), "rows": rows})
            except Exception as e:  # noqa: BLE001
                problems.append({"platform": p["platform"], "what": t["label"], "error": str(e)})
    return metrics, tasks, problems


_TIME_KEY = re.compile(r"(_at|_until)$")
_NAIVE_TS = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?$")


def accounts_section(cfg: dict, key: str = "accounts") -> Tuple[List[dict], List[dict]]:
    """회원 목록(2026-11-30). 플랫폼 DB 마다 계정 한 줄씩 읽어 운영실로 보낸다.

    비밀번호·휴대폰 번호는 읽지 않는다(설정의 SQL 이 고르는 칸만 간다). 운영실이 공용 계정
    (UDJ·기록해·준비해)을 udj 계정 번호로 합쳐 어디서 가입했는지 판정한다.
    key="sales" 는 학교별 영업 지표(2026-11-30) — 같은 방식으로 학교 단위 집계만 읽는다.
    """
    out, problems = [], []
    for a in cfg.get(key, []):
        sql = sql_expand(f"select coalesce(json_agg(t), '[]'::json) from ({a['sql']}) t")
        try:
            rows = psql_json(a["db"], sql) or []
        except Exception as e:  # noqa: BLE001
            problems.append({"source": a["source"], "error": str(e)})
            continue
        suffix = "+09:00" if a.get("tz") == "kst" else "Z"
        for r in rows:
            for k, v in r.items():
                if isinstance(v, str) and _TIME_KEY.search(k) and _NAIVE_TS.match(v):
                    r[k] = v + suffix
        out.append({"source": a["source"], "rows": rows})
    return out, problems


# ─────────────────────────────────────────────────────────────────────────────
# 문자(관제 서버가 죽었을 때 수집기가 직접)
# ─────────────────────────────────────────────────────────────────────────────
def load_env_file(path: str, keys_prefix: Tuple[str, ...] = ("SENS_",)) -> Dict[str, str]:
    env = {}
    for ln in _read(path).splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("#") or "=" not in ln:
            continue
        k, _, v = ln.partition("=")
        k = k.strip()
        if not k.startswith(keys_prefix):
            continue
        v = v.strip()
        if v[:1] in "\"'" and v[-1:] == v[:1]:
            v = v[1:-1]
        else:
            v = re.split(r"\s+#", v, 1)[0].strip()
        env[k] = v
    return env


def sens_send(env: Dict[str, str], phones: List[str], text: str) -> Tuple[bool, str]:
    sid, ak, sk = env.get("SENS_SERVICE_ID", ""), env.get("SENS_ACCESS_KEY", ""), env.get("SENS_SECRET_KEY", "")
    frm = re.sub(r"\D", "", env.get("SENS_SEND_NUMBER", ""))
    if not (sid and ak and sk and frm and phones):
        return False, "SENS 설정 또는 받는 번호 없음"
    uri = f"/sms/v2/services/{sid}/messages"
    ts = str(int(time.time() * 1000))
    sig = base64.b64encode(hmac.new(sk.encode(), f"POST {uri}\n{ts}\n{ak}".encode(), hashlib.sha256).digest()).decode()
    long_ = len(text.encode("euc-kr", "replace")) > 90
    body = {"type": "LMS" if long_ else "SMS", "from": frm, "content": text,
            "messages": [{"to": re.sub(r"\D", "", p)} for p in phones]}
    if long_:
        body["subject"] = "[운영실]"
    req = urllib.request.Request("https://sens.apigw.ntruss.com" + uri, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json; charset=utf-8",
                                          "x-ncp-apigw-timestamp": ts, "x-ncp-iam-access-key": ak,
                                          "x-ncp-apigw-signature-v2": sig})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status in (200, 202), ""
    except urllib.error.HTTPError as e:
        return False, f"SENS {e.code}: {e.read()[:200]!r}"
    except Exception as e:  # noqa: BLE001
        return False, str(e)[:200]


def watchdog(cfg: dict, state: State, push_ok: bool):
    wd = cfg.get("watchdog") or {}
    if not wd.get("enabled"):
        return
    w = state.get("watchdog", {"fails": 0, "alerted": False})
    if push_ok:
        if w.get("alerted"):
            env = load_env_file(wd.get("sms_env", ""))
            ok, err = sens_send(env, state.d.get("fallback_phones", []),
                                f"[운영실] 복구: {wd.get('what', '관제 서버')} 다시 응답 {now_kst():%H:%M}")
            log("watchdog 복구 문자", ok, err)
        w.update({"fails": 0, "alerted": False})
        return
    w["fails"] = w.get("fails", 0) + 1
    if w["fails"] < int(wd.get("fail_after", 3)) or w.get("alerted"):
        return
    # 관제 서버만 죽고 그 서버는 살아 있는지 — 살아 있으면 그쪽 수집기가 알린다
    alive_url = wd.get("skip_if_alive")
    if alive_url:
        code, _, _ = probe(alive_url)
        if code is not None and code < 500:
            log("watchdog: 관제 서버만 응답 없음 — 그 서버 수집기가 알림")
            return
    env = load_env_file(wd.get("sms_env", ""))
    phones = state.d.get("fallback_phones", [])
    ok, err = sens_send(env, phones, f"[운영실] {wd.get('message', '관제 서버 응답 없음')} {now_kst():%H:%M}")
    log("watchdog 문자", ok, err, len(phones), "명")
    w["alerted"] = ok or w.get("alerted", False)


# ─────────────────────────────────────────────────────────────────────────────
# 한 번 모으기·보내기
# ─────────────────────────────────────────────────────────────────────────────
def collect(cfg: dict, state: State, slow: bool) -> dict:
    rep: dict = {"server": cfg["server"], "label": cfg.get("label", cfg["server"]),
                 "host": socket.gethostname(), "agent_version": VERSION, "at": iso(now_kst())}

    def safe(name, fn, *a):
        try:
            rep[name] = fn(*a)
        except Exception as e:  # noqa: BLE001
            rep.setdefault("agent_problems", []).append(f"{name}: {e}")
            log(name, "실패", traceback.format_exc()[-400:])

    safe("system", system_section, cfg)
    safe("units", units_section, cfg)
    safe("probes", probes_section, cfg)
    safe("traffic", traffic_section, cfg, state)
    safe("mailq", mailq_section, cfg)
    pend = state.get("errors_pending", [])
    try:
        pend.extend(journal_errors(cfg, state))
    except Exception as e:  # noqa: BLE001
        rep.setdefault("agent_problems", []).append(f"journal: {e}")
    rep["errors"] = pend[-300:]
    try:
        rep["mails"] = mail_section(cfg, state)
    except Exception as e:  # noqa: BLE001
        rep.setdefault("agent_problems", []).append(f"mail: {e}")
        rep["mails"] = []
    if slow:
        safe("certs", certs_section, cfg)
        safe("backups", backups_section, cfg)
        try:
            m, t, pr = stats_section(cfg)
            rep["stats"], rep["tasks"], rep["stats_problems"] = m, t, pr
        except Exception as e:  # noqa: BLE001
            rep.setdefault("agent_problems", []).append(f"stats: {e}")
        if cfg.get("accounts"):
            try:
                rep["accounts"], rep["accounts_problems"] = accounts_section(cfg)
            except Exception as e:  # noqa: BLE001
                rep.setdefault("agent_problems", []).append(f"accounts: {e}")
        if cfg.get("sales"):
            try:
                rep["sales"], rep["sales_problems"] = accounts_section(cfg, "sales")
            except Exception as e:  # noqa: BLE001
                rep.setdefault("agent_problems", []).append(f"sales: {e}")
    return rep


def push(cfg: dict, rep: dict) -> Tuple[bool, dict]:
    data = json.dumps(rep, ensure_ascii=False).encode()
    req = urllib.request.Request(cfg["hub_url"].rstrip("/") + "/api/agent/report", data=gzip.compress(data),
                                 method="POST",
                                 headers={"Content-Type": "application/json", "Content-Encoding": "gzip",
                                          "Authorization": f"Bearer {cfg['token']}",
                                          "User-Agent": f"ops-agent/{VERSION}"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return True, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return False, {"error": f"HTTP {e.code} {e.read()[:200]!r}"}
    except Exception as e:  # noqa: BLE001
        return False, {"error": str(e)[:200]}


def main():
    once = "--once" in sys.argv
    dry = "--dry" in sys.argv
    with open(CONFIG_PATH, encoding="utf-8") as f:
        cfg = json.load(f)
    state = State(cfg.get("state_file", "/var/lib/ops-agent/state.json"))
    interval = int(cfg.get("interval", 60))
    slow_every = int(cfg.get("slow_every", 600))
    last_slow = 0.0
    cpu_percent()
    time.sleep(1 if once else 0)
    while True:
        t0 = time.time()
        slow = t0 - last_slow >= slow_every or state.d.get("want_slow")
        rep = collect(cfg, state, slow)
        if dry:
            print(json.dumps(rep, ensure_ascii=False, indent=1)[:200000])
            ok, resp = True, {}
        else:
            ok, resp = push(cfg, rep)
        if ok:
            if slow:
                last_slow = t0
            state.d["errors_pending"] = []
            if not dry:
                state.d["mail_pending"] = []
            if "fallback_phones" in resp:
                state.d["fallback_phones"] = resp["fallback_phones"]
            state.d["want_slow"] = bool(resp.get("want_slow"))
        else:
            log("보내기 실패", resp.get("error"))
            state.d["errors_pending"] = state.d.get("errors_pending", [])[-300:]
        if not dry:
            watchdog(cfg, state, ok)
            state.save()
        if once:
            return
        time.sleep(max(5.0, interval - (time.time() - t0)))


if __name__ == "__main__":
    main()
