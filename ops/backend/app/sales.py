"""영업 지표(2026-11-30 사용자 요청: "UDJ·준비해·기록해 세 사이트에서 영업에 도움이 되는 자료/지표").

수집기가 10분마다 세 서비스 DB 에서 '학교 단위 집계'만 읽어 보낸다(학생 개인 정보는 오지 않는다).
  udj_schools       직업계고(와 신호가 있는 학교)별 UDJ 플랜·조회·노출·찜·문의·자료 받기·학교 계정
  diary_schools     UDJ 학교 번호별 기록해 학생 수·활동·일지·좌석·개인 결제
  readyhae_schools  준비해 학교별 이용권 기간·학생·활동
  readyhae_apps     아직 학교와 이어지지 않은 준비해 이용권 신청
  udj_demand        진로 테스트에서 지역·계열별로 원한 횟수

세 서비스는 UDJ 학교 번호로 한 학교로 묶는다. 화면은 학교마다
  · 계약 상태(서비스별 이용 중·무상·끝남·없음)
  · 영업 신호(연장 시기, 연장 안 함, 학생이 먼저 씀, 관심 많은 무료 학교, 추가 제안, 이용 저조)
  · 학교에 그대로 보낼 수 있는 '지표 문구'
를 보여 주고 CSV 로 내려받게 한다.
"""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional

from .core import KST, ex, iso, kst_now, parse_iso, q, tx, val

SOURCES = ("udj_schools", "diary_schools", "readyhae_schools", "readyhae_apps", "udj_demand")

RENEW_DAYS = 60      # 계약이 이 안에 끝나면 '연장 시기'
LAPSED_DAYS = 180    # 이 안에 끝났는데 다시 안 했으면 '연장 안 함'
ORGANIC_MIN = 3      # 계약 없이 쓰는 학생이 이만큼이면 '학생이 먼저 씀'

PLAN_NAME = {"free": "무료", "basic": "베이직", "premium": "프리미엄", "platinum": "프리미엄"}
READY_PLAN = {"flat": "학교 정액", "per_student": "인원제"}
AXIS = {"TECH": "제작·기계", "IT": "IT·소프트웨어", "DESIGN": "디자인·콘텐츠", "BIZ": "경영·비즈니스",
        "CARE": "서비스·보건", "AGRI": "농생명·바이오"}
SIDO = [("서울", "서울"), ("부산", "부산"), ("대구", "대구"), ("인천", "인천"), ("광주", "광주"), ("대전", "대전"),
        ("울산", "울산"), ("세종", "세종"), ("경기", "경기"), ("강원", "강원"), ("충청북", "충북"), ("충북", "충북"),
        ("충청남", "충남"), ("충남", "충남"), ("전라북", "전북"), ("전북", "전북"), ("전라남", "전남"), ("전남", "전남"),
        ("경상북", "경북"), ("경북", "경북"), ("경상남", "경남"), ("경남", "경남"), ("제주", "제주")]

SIGNALS = {
    "renew": "연장 시기",
    "lapsed": "연장 안 함",
    "organic": "학생이 먼저 씀",
    "interest": "관심 많은 무료 학교",
    "cross": "추가 제안",
    "idle": "이용 저조",
}
SIGNAL_HELP = {
    "renew": f"계약(UDJ 플랜·기록해 좌석·준비해 이용권, UDJ 무상 제공 포함)이 {RENEW_DAYS}일 안에 끝납니다.",
    "lapsed": f"최근 {LAPSED_DAYS}일 안에 계약이 끝났는데 다시 하지 않았습니다.",
    "organic": f"학교 계약은 없는데 그 학교 학생이 기록해·준비해를 {ORGANIC_MIN}명 넘게 쓰거나 개인 결제를 했습니다.",
    "interest": "UDJ 무료 학교인데 최근 30일 조회·찜·문의·자료 받기 신청이 많습니다.",
    "cross": "한 서비스는 계약했는데 다른 서비스는 아직입니다.",
    "idle": "계약은 있는데 학생 배정·활동이 적거나 학교 문의에 답하지 않습니다.",
}


# ─────────────────────────────────────────────────────────────────────────────
# 받기
# ─────────────────────────────────────────────────────────────────────────────
def ingest(blocks: List[dict], problems: List[dict]) -> None:
    now = iso()
    with tx():
        for b in blocks:
            src = str(b.get("source") or "")
            rows = b.get("rows")
            if src not in SOURCES or not isinstance(rows, list):
                continue
            ex("INSERT INTO sales_src(source, rows, n, at, error) VALUES(?,?,?,?, '') ON CONFLICT(source) DO UPDATE "
               "SET rows=excluded.rows, n=excluded.n, at=excluded.at, error=''",
               src, json.dumps(rows, ensure_ascii=False), len(rows), now)
        for p in problems:
            src = str(p.get("source") or "")
            if src in SOURCES:
                ex("INSERT INTO sales_src(source, rows, n, at, error) VALUES(?, '[]', 0, NULL, ?) "
                   "ON CONFLICT(source) DO UPDATE SET error=excluded.error", src, str(p.get("error") or "")[:300])
    _cache.clear()


def _src(name: str) -> List[dict]:
    v = val("SELECT rows FROM sales_src WHERE source=?", name)
    try:
        return json.loads(v) if v else []
    except ValueError:
        return []


# ─────────────────────────────────────────────────────────────────────────────
# 날짜
# ─────────────────────────────────────────────────────────────────────────────
_FRAC = re.compile(r"\.\d+")


def _day(v) -> Optional[date]:
    """'2027-03-03' 또는 '2027-03-03T…Z' → 한국 날짜."""
    if not v or not isinstance(v, str):
        return None
    if len(v) == 10:
        try:
            return date.fromisoformat(v)
        except ValueError:
            return None
    d = parse_iso(_FRAC.sub("", v, 1))
    return d.astimezone(KST).date() if d else None


def _md(d: Optional[date]) -> str:
    return f"{d.year % 100:02d}.{d.month}.{d.day}" if d else ""


def _n(v) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def sido(region: str) -> str:
    r = (region or "").strip()
    for prefix, short in SIDO:
        if r.startswith(prefix):
            return short
    return ""


# ─────────────────────────────────────────────────────────────────────────────
# 합치기
# ─────────────────────────────────────────────────────────────────────────────
_cache: Dict[str, dict] = {}


def build(today: Optional[date] = None) -> dict:
    """학교 목록과 요약. 수집기 보고가 바뀌기 전까지는 같은 값을 다시 쓴다."""
    today = today or kst_now().date()
    stamp = val("SELECT group_concat(source || at) FROM sales_src", default="") + str(today)
    if _cache.get("stamp") == stamp:
        return _cache["data"]
    data = _build(today)
    _cache.clear()
    _cache.update(stamp=stamp, data=data)
    return data


def _udj_state(u: dict, today: date) -> dict:
    plan = u.get("plan") or "free"
    exp = _day(u.get("plan_expires"))
    if plan != "free" and (exp is None or exp >= today):
        st = "trial" if u.get("plan_free") else "active"
    elif _day(u.get("plan_expired")) or (plan != "free" and exp and exp < today):
        st = "expired"
    else:
        st = "none"
    return {"state": st, "plan": plan, "plan_name": PLAN_NAME.get(plan, plan), "ends": exp,
            "ended": _day(u.get("plan_expired")) or (exp if st == "expired" else None),
            "ended_plan": PLAN_NAME.get(u.get("plan_expired_from") or "", u.get("plan_expired_from") or "")}


def _diary_state(d: dict, today: date) -> dict:
    ends = _day(d.get("seat_expires_at"))
    if _n(d.get("seats_active")) > 0:
        st = "active"
    elif _n(d.get("seats_total")) > 0:
        st = "expired"
    else:
        st = "none"
    return {"state": st, "ends": ends if st == "active" else None, "ended": ends if st == "expired" else None}


def _ready_state(r: dict, today: date) -> dict:
    start, end = _day(r.get("period_start")), _day(r.get("period_end"))
    if not end:
        st = "none"
    elif end < today:
        st = "expired"
    elif start and start > today:
        st = "scheduled"
    else:
        st = "active"
    return {"state": st, "starts": start, "ends": end if st in ("active", "scheduled") else None,
            "ended": end if st == "expired" else None}


def _signals(s: dict, today: date, interest_cut: int) -> List[dict]:
    out = []
    u, d, r = s["udj"], s["diary"], s["readyhae"]
    us, ds, rs = s["udj_c"], s["diary_c"], s["ready_c"]

    def add(key, text, score):
        out.append({"key": key, "name": SIGNALS[key], "text": text, "score": score})

    # 연장 시기
    for name, c, what in (("UDJ", us, f"{us['plan_name']} 플랜" + (" 무상 제공" if us["state"] == "trial" else "")),
                          ("기록해", ds, "좌석"), ("준비해", rs, "이용권")):
        if c["state"] in ("active", "trial", "scheduled") and c.get("ends"):
            left = (c["ends"] - today).days
            if 0 <= left <= RENEW_DAYS:
                add("renew", f"{name} {what} {_md(c['ends'])} 끝남(D-{left})", 200 - left)
    # 연장 안 함
    for name, c, what in (("UDJ", us, (us.get("ended_plan") or "유료") + " 플랜"), ("기록해", ds, "좌석"), ("준비해", rs, "이용권")):
        if c["state"] == "expired" and c.get("ended") and (today - c["ended"]).days <= LAPSED_DAYS:
            add("lapsed", f"{name} {what} {_md(c['ended'])}에 끝난 뒤 연장 안 함", 120 - (today - c["ended"]).days // 6)
    # 학생이 먼저 씀
    if d and ds["state"] != "active":
        n, paid = _n(d.get("students")), _n(d.get("personal_paid"))
        if n >= ORGANIC_MIN or paid:
            add("organic", f"기록해 학생 {n}명 가입" + (f"·개인 결제 {paid}명" if paid else "") + " — 학교 좌석 없음", 80 + n + paid * 10)
    if r and rs["state"] not in ("active", "scheduled") and _n(r.get("students")) >= ORGANIC_MIN:
        add("organic", f"준비해 학생 {_n(r['students'])}명 가입 — 학교 이용권 없음", 80 + _n(r["students"]))
    # 관심 많은 무료 학교
    if u and us["state"] != "active":
        v, f30, i30, ms = _n(u.get("views30")), _n(u.get("favs30")), _n(u.get("inq30")), _n(u.get("material_subs"))
        if (v and v >= interest_cut) or f30 or i30 or ms:
            bits = [f"조회 {v}"] + ([f"찜 {f30}"] if f30 else []) + ([f"문의 {i30}"] if i30 else []) + \
                   ([f"자료 받기 {ms}"] if ms else [])
            add("interest", "UDJ 최근 30일 " + " · ".join(bits), 40 + v // 10 + f30 * 5 + i30 * 10 + ms * 5)
    # 추가 제안
    has = {"UDJ": us["state"] == "active", "기록해": ds["state"] == "active", "준비해": rs["state"] in ("active", "scheduled")}
    if any(has.values()) and not all(has.values()):
        on = [k for k, v in has.items() if v]
        off = [k for k, v in has.items() if not v]
        add("cross", f"{'·'.join(on)} 이용 중 → {'·'.join(off)} 제안", 20)
    # 이용 저조
    if ds["state"] == "active":
        seats, holders, act = _n(d.get("seats_active")), _n(d.get("holders")), _n(d.get("active30"))
        if seats and holders < seats * 0.3:
            add("idle", f"기록해 좌석 {seats}석 중 {holders}명만 배정", 30)
        elif holders and act == 0:
            add("idle", f"기록해 최근 30일 활동 학생 없음(배정 {holders}명)", 30)
    if rs["state"] == "active" and r:
        started = rs.get("starts")
        if _n(r.get("students")) == 0 and (not started or (today - started).days >= 30):
            add("idle", "준비해 이용권은 있는데 가입한 학생 없음", 30)
        elif _n(r.get("students")) and _n(r.get("active30")) == 0:
            add("idle", f"준비해 최근 30일 활동 학생 없음(가입 {_n(r['students'])}명)", 30)
    if us["state"] in ("active", "trial") and _n(u.get("inq_open")) >= 3:
        add("idle", f"UDJ 학교 문의 {_n(u['inq_open'])}건 답변 안 함", 25)
    return out


def _build(today: date) -> dict:
    udj = {int(x["sid"]): x for x in _src("udj_schools") if x.get("sid") is not None}
    diary = {int(x["sid"]): x for x in _src("diary_schools") if x.get("sid") is not None}
    ready = {}
    for x in _src("readyhae_schools"):
        key = int(x["sid"]) if x.get("sid") is not None else f"r{x.get('rid')}"
        ready[key] = x
    views = sorted(_n(x.get("views30")) for x in udj.values() if _n(x.get("views30")) > 0)
    # 조회가 있는 학교 가운데 위 10%(최소 30회)를 '관심 많음' 기준으로
    interest_cut = max(30, views[int(len(views) * 0.9)] if views else 30)

    schools = []
    for key in set(udj) | set(diary) | set(ready):
        u, d, r = udj.get(key) or {}, diary.get(key) or {}, ready.get(key) or {}
        name = u.get("name") or r.get("name") or d.get("name") or f"학교 #{key}"
        s = {"id": str(key), "name": name, "region": u.get("region") or "", "category": u.get("category") or "",
             "phone": u.get("phone") or "", "website": u.get("website") or "",
             "udj": u, "diary": d, "readyhae": r,
             "udj_c": _udj_state(u, today), "diary_c": _diary_state(d, today), "ready_c": _ready_state(r, today)}
        s["signals"] = _signals(s, today, interest_cut)
        s["score"] = max([x["score"] for x in s["signals"]] or [0])
        s["contracts"] = sum(1 for c in (s["udj_c"], s["diary_c"], s["ready_c"])
                             if c["state"] in ("active", "scheduled"))
        schools.append(s)
    schools.sort(key=lambda s: (-s["score"], -_n(s["udj"].get("views30")), s["name"]))

    voc = [s for s in schools if s["category"] in ("특성화고", "마이스터고", "종합고")]
    summary = {
        "vocational": len(voc),
        "udj_accounts": sum(1 for s in voc if _n(s["udj"].get("accounts"))),
        "udj_paid": sum(1 for s in schools if s["udj_c"]["state"] == "active"),
        "udj_trial": sum(1 for s in schools if s["udj_c"]["state"] == "trial"),
        "diary_schools": sum(1 for s in schools if s["diary_c"]["state"] == "active"),
        "diary_seats": sum(_n(s["diary"].get("seats_active")) for s in schools),
        "diary_holders": sum(_n(s["diary"].get("holders")) for s in schools if s["diary_c"]["state"] == "active"),
        "diary_personal_paid": sum(_n(s["diary"].get("personal_paid")) for s in schools),
        "ready_schools": sum(1 for s in schools if s["ready_c"]["state"] in ("active", "scheduled")),
        "all_three": sum(1 for s in schools if s["contracts"] == 3),
        "two": sum(1 for s in schools if s["contracts"] == 2),
        "views30": sum(_n(s["udj"].get("views30")) for s in schools),
        "views_prev30": sum(_n(s["udj"].get("views_prev30")) for s in schools),
        "search30": sum(_n(s["udj"].get("search30")) for s in schools),
        "quiz30": sum(_n(s["udj"].get("quiz30")) for s in schools),
        "inq30": sum(_n(s["udj"].get("inq30")) for s in schools),
        "material_subs": sum(_n(s["udj"].get("material_subs")) for s in schools),
        "interest_cut": interest_cut,
    }
    counts = {k: sum(1 for s in schools if any(x["key"] == k for x in s["signals"])) for k in SIGNALS}

    # 지역별
    regions: Dict[str, dict] = {}
    for s in schools:
        reg = s["region"] or "기타"
        g = regions.setdefault(reg, {"region": reg, "vocational": 0, "udj_paid": 0, "diary": 0, "ready": 0,
                                     "views30": 0, "students": 0, "demand30": 0, "demand90": 0})
        g["vocational"] += s["category"] in ("특성화고", "마이스터고", "종합고")
        g["udj_paid"] += s["udj_c"]["state"] == "active"
        g["diary"] += s["diary_c"]["state"] == "active"
        g["ready"] += s["ready_c"]["state"] in ("active", "scheduled")
        g["views30"] += _n(s["udj"].get("views30"))
        g["students"] += _n(s["diary"].get("students")) + _n(s["readyhae"].get("students"))
    demand: Dict[tuple, dict] = {}
    for x in _src("udj_demand"):
        reg = sido(x.get("region") or "") or "지역 모름"
        k = (reg, x.get("axis") or "")
        g = demand.setdefault(k, {"region": reg, "axis": k[1], "axis_name": AXIS.get(k[1], k[1]), "n30": 0, "n90": 0})
        g["n30"] += _n(x.get("n30"))
        g["n90"] += _n(x.get("n90"))
        if reg in regions:
            regions[reg]["demand30"] += _n(x.get("n30"))
            regions[reg]["demand90"] += _n(x.get("n90"))
    srcs = {r["source"]: {"n": r["n"], "at": r["at"], "error": r["error"] or ""}
            for r in q("SELECT source, n, at, error FROM sales_src")}
    return {
        "today": today.isoformat(), "schools": schools, "summary": summary, "counts": counts,
        "regions": sorted(regions.values(), key=lambda g: (-g["views30"], -g["vocational"])),
        "demand": sorted(demand.values(), key=lambda g: -g["n90"])[:30],
        "apps": _src("readyhae_apps"), "sources": srcs,
        "updated_at": max([v["at"] for v in srcs.values() if v["at"]] or [None]),
    }


# ─────────────────────────────────────────────────────────────────────────────
# 화면용
# ─────────────────────────────────────────────────────────────────────────────
STATE_NAME = {"active": "이용 중", "trial": "무상 제공", "scheduled": "시작 전", "expired": "끝남", "none": "없음"}


def _contract_text(s: dict) -> Dict[str, str]:
    us, ds, rs = s["udj_c"], s["diary_c"], s["ready_c"]
    u = {"active": f"{us['plan_name']} ~{_md(us['ends'])}" if us["ends"] else us["plan_name"],
         "trial": f"{us['plan_name']} 무상 ~{_md(us['ends'])}", "expired": f"{us.get('ended_plan') or '유료'} {_md(us['ended'])} 끝남",
         "none": "무료"}[us["state"]]
    d = {"active": f"좌석 {_n(s['diary'].get('seats_active'))} ~{_md(ds['ends'])}", "expired": f"좌석 {_md(ds['ended'])} 끝남",
         "none": "없음"}[ds["state"]]
    r = {"active": f"이용권 ~{_md(rs['ends'])}", "scheduled": f"이용권 {_md(rs['starts'])}부터",
         "expired": f"이용권 {_md(rs['ended'])} 끝남", "none": "없음"}[rs["state"]]
    return {"udj": u, "diary": d, "readyhae": r}


def _row(s: dict) -> dict:
    u, d, r = s["udj"], s["diary"], s["readyhae"]
    return {"id": s["id"], "name": s["name"], "region": s["region"], "category": s["category"],
            "signals": [{k: x[k] for k in ("key", "name", "text")} for x in s["signals"]],
            "contract": _contract_text(s),
            "state": {"udj": s["udj_c"]["state"], "diary": s["diary_c"]["state"], "readyhae": s["ready_c"]["state"]},
            "views30": _n(u.get("views30")), "students": _n(d.get("students")) + _n(r.get("students"))}


def listing(signal: str = "", region: str = "", search: str = "", contract: str = "", offset: int = 0,
            limit: int = 50) -> dict:
    data = build()
    rows = _filter(data["schools"], signal, region, search, contract)
    limit = max(1, min(200, int(limit)))
    offset = max(0, int(offset))
    return {"total": len(rows), "items": [_row(s) for s in rows[offset:offset + limit]],
            "summary": data["summary"], "counts": data["counts"],
            "signals": [{"key": k, "name": v, "help": SIGNAL_HELP[k], "count": data["counts"][k]} for k, v in SIGNALS.items()],
            "regions_list": sorted({s["region"] for s in data["schools"] if s["region"]}),
            "sources": data["sources"], "updated_at": data["updated_at"]}


def _filter(schools, signal="", region="", search="", contract=""):
    out = schools
    if signal in SIGNALS:
        out = [s for s in out if any(x["key"] == signal for x in s["signals"])]
    elif signal == "none":
        out = [s for s in out if not s["signals"]]
    if region:
        out = [s for s in out if s["region"] == region]
    if contract == "any":
        out = [s for s in out if s["contracts"]]
    elif contract == "none":
        out = [s for s in out if not s["contracts"]]
    t = (search or "").strip()
    if t:
        out = [s for s in out if t in s["name"]]
    return out


def overview() -> dict:
    data = build()
    from .core import q as _q
    # 월별 가입(회원 목록 표에서) — 공용 계정은 가입한 곳별로
    months = []
    now = kst_now()
    y, m = now.year, now.month
    for _ in range(12):
        months.append(f"{y:04d}-{m:02d}")
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    months.reverse()
    first = datetime(int(months[0][:4]), int(months[0][5:]), 1, tzinfo=KST)
    by = {}
    for r in _q("SELECT signup, created_at FROM accounts WHERE grp='shared' AND created_at >= ?", iso(first)):
        d = parse_iso(r["created_at"])
        if d:
            mk = d.astimezone(KST).strftime("%Y-%m")
            by.setdefault(mk, {}).setdefault(r["signup"], 0)
            by[mk][r["signup"]] += 1
    trend = [{"month": mk, "udj": by.get(mk, {}).get("udj", 0), "diary": by.get(mk, {}).get("diary", 0),
              "readyhae": by.get(mk, {}).get("readyhae", 0), "issued": by.get(mk, {}).get("issued", 0)} for mk in months]
    a30 = iso(datetime.now(KST) - timedelta(days=30))
    active = {"diary": 0, "readyhae": 0}
    for r in _q("SELECT detail FROM accounts WHERE grp='shared' AND last_login_at >= ?", a30):
        try:
            det = json.loads(r["detail"] or "{}")
        except ValueError:
            continue
        for k in active:
            ll = (det.get(k) or {}).get("last_login_at")
            if ll and (parse_iso(_FRAC.sub("", ll, 1)) or datetime.min.replace(tzinfo=KST)) >= parse_iso(a30):
                active[k] += 1
    return {"summary": data["summary"], "counts": data["counts"],
            "signals": [{"key": k, "name": v, "help": SIGNAL_HELP[k], "count": data["counts"][k]} for k, v in SIGNALS.items()],
            "top": [_row(s) for s in data["schools"] if s["signals"]][:8],
            "regions": data["regions"][:20], "demand": data["demand"][:12], "apps": data["apps"],
            "trend": trend, "active30": active, "sources": data["sources"], "updated_at": data["updated_at"],
            "today": data["today"]}


def pitch(s: dict) -> str:
    """학교에 보내거나 통화 때 읽을 지표 문구. 0 인 줄은 뺀다."""
    u, d, r = s["udj"], s["diary"], s["readyhae"]
    lines = [f"[{s['name']}] 최근 30일 지표"]
    v, pv = _n(u.get("views30")), _n(u.get("views_prev30"))
    udj = []
    if v:
        ch = f"(그 전 30일 {pv}회, {round((v - pv) / pv * 100):+d}%)" if pv else ""
        udj.append(f"학교 소개 페이지 조회 {v}회{ch}")
    if _n(u.get("search30")):
        udj.append(f"학교 찾기 검색 결과에 {_n(u['search30'])}번 노출")
    if _n(u.get("quiz30")):
        udj.append(f"진로 적성 테스트에서 {_n(u['quiz30'])}번 추천")
    if _n(u.get("favs")):
        udj.append(f"관심 학교로 등록한 학생·학부모 {_n(u['favs'])}명")
    if _n(u.get("material_subs")):
        udj.append(f"학교 안내 자료 받기 신청 {_n(u['material_subs'])}명")
    if _n(u.get("inq30")):
        udj.append(f"학교로 들어온 문의 {_n(u['inq30'])}건")
    if udj:
        lines.append("우리동네 직업계고")
        lines += [f"- {x}" for x in udj]
    dl = []
    if _n(d.get("students")):
        dl.append(f"이 학교 학생 {_n(d['students'])}명 가입" + (f", 최근 30일 {_n(d['active30'])}명 활동" if _n(d.get("active30")) else ""))
    if _n(d.get("journals30")):
        dl.append(f"최근 30일 일지 {_n(d['journals30'])}편 작성")
    if _n(d.get("personal_paid")):
        dl.append(f"개인 이용권을 직접 결제한 학생 {_n(d['personal_paid'])}명")
    if dl:
        lines.append("기록해")
        lines += [f"- {x}" for x in dl]
    rl = []
    if _n(r.get("students")):
        rl.append(f"예비 신입생·재학생 {_n(r['students'])}명 가입" + (f", 최근 30일 {_n(r['active30'])}명 활동" if _n(r.get("active30")) else ""))
    if rl:
        lines.append("준비해")
        lines += [f"- {x}" for x in rl]
    if len(lines) == 1:
        lines.append("- 아직 쌓인 지표가 없습니다")
    return "\n".join(lines)


def detail(sid: str) -> Optional[dict]:
    data = build()
    s = next((x for x in data["schools"] if x["id"] == sid), None)
    if not s:
        return None
    out = _row(s)
    out.update({"phone": s["phone"], "website": s["website"], "pitch": pitch(s),
                "contract_state": {k: STATE_NAME[v] for k, v in out["state"].items()},
                "udj": s["udj"], "diary": s["diary"], "readyhae": s["readyhae"],
                "signals": [{k: x[k] for k in ("key", "name", "text")} for x in s["signals"]],
                "signal_help": SIGNAL_HELP})
    return out


CSV_COLS = [
    ("학교", lambda s: s["name"]), ("지역", lambda s: s["region"]), ("계열", lambda s: s["category"]),
    ("영업 신호", lambda s: " / ".join(f"{x['name']}: {x['text']}" for x in s["signals"])),
    ("UDJ", lambda s: _contract_text(s)["udj"]), ("기록해", lambda s: _contract_text(s)["diary"]),
    ("준비해", lambda s: _contract_text(s)["readyhae"]),
    ("UDJ 조회 30일", lambda s: _n(s["udj"].get("views30"))), ("UDJ 조회 그 전 30일", lambda s: _n(s["udj"].get("views_prev30"))),
    ("검색 노출 30일", lambda s: _n(s["udj"].get("search30"))), ("진로 테스트 추천 30일", lambda s: _n(s["udj"].get("quiz30"))),
    ("찜", lambda s: _n(s["udj"].get("favs"))), ("문의 30일", lambda s: _n(s["udj"].get("inq30"))),
    ("답 안 한 문의", lambda s: _n(s["udj"].get("inq_open"))), ("자료 받기 신청", lambda s: _n(s["udj"].get("material_subs"))),
    ("UDJ 학교 계정", lambda s: "있음" if _n(s["udj"].get("accounts")) else "없음"),
    ("재학생 인증", lambda s: _n(s["udj"].get("verified"))),
    ("기록해 학생", lambda s: _n(s["diary"].get("students"))), ("기록해 30일 활동", lambda s: _n(s["diary"].get("active30"))),
    ("기록해 일지 30일", lambda s: _n(s["diary"].get("journals30"))), ("기록해 좌석", lambda s: _n(s["diary"].get("seats_active"))),
    ("기록해 좌석 배정", lambda s: _n(s["diary"].get("holders"))), ("기록해 개인 결제", lambda s: _n(s["diary"].get("personal_paid"))),
    ("준비해 학생", lambda s: _n(s["readyhae"].get("students"))), ("준비해 30일 활동", lambda s: _n(s["readyhae"].get("active30"))),
    ("대표 전화", lambda s: s["phone"]), ("홈페이지", lambda s: s["website"]),
]


def export_csv(signal: str = "", region: str = "", search: str = "", contract: str = "") -> str:
    data = build()
    rows = _filter(data["schools"], signal, region, search, contract)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([c[0] for c in CSV_COLS])
    for s in rows:
        w.writerow([c[1](s) for c in CSV_COLS])
    return "﻿" + buf.getvalue()
