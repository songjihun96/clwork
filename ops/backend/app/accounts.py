"""회원 목록(2026-11-30 사용자 요청: "사용자들의 계정 목록과 각 계정이 어느 플랫폼을 통해 가입했는지").

수집기가 10분마다 플랫폼 DB 에서 계정을 한 줄씩 읽어 보낸다(source 별 통째 목록).
여기서는 source 별 마지막 목록을 그대로 두고(acct_src), 화면이 쓰는 표(accounts)를 다시 만든다.

계정은 세 갈래다.
  shared  우리동네 직업계고·기록해·준비해 공용 계정. 원본은 UDJ users, 기록해 users·준비해 members 는
          udj 계정 번호(udj_user_id)로 붙은 사본이다.
  udlms   udlms 자체 계정(기관별)
  gangsa  강사잇다 자체 계정

공용 계정의 '가입한 곳' 판정
  UDJ 에는 가입 경로를 적는 칸이 없다. 기록해·준비해 가입 화면은 UDJ 에 계정을 만든 바로 뒤에 자기 DB 에
  사본을 만들고, UDJ 에서 가입한 사람은 나중에 처음 로그인할 때 사본이 생긴다. 그래서
    - UDJ 계정이 생긴 시각과 사본이 생긴 시각이 SAME_WINDOW 안이면 그 플랫폼에서 가입한 것
    - 만 14세 미만(보호자 동의 뒤에야 로그인됨)은 동의 시각 뒤 CHILD_WINDOW 안에 생긴 사본으로 본다
    - 학교·운영자·상담 계정(role)은 직접 가입이 아니라 '발급'
    - 그 밖은 우리동네 직업계고에서 가입
  으로 판정하고, 화면에 판정 근거를 함께 보여 준다.
"""

from __future__ import annotations

import json
import logging
import re
from typing import List, Optional, Tuple

from .core import ex, iso, parse_iso as _parse_iso, q, q1, tx, utcnow, val

log = logging.getLogger("ops.accounts")

SAME_WINDOW = 180          # 초. 가입 화면이 UDJ 계정을 만들고 사본을 만드는 데 걸리는 시간보다 넉넉히
CHILD_WINDOW = 6 * 3600    # 초. 보호자 동의 뒤 처음 로그인하기까지

SOURCES = ("udj", "diary", "readyhae", "udlms", "gangsa")

# 가입한 곳(화면 칩 순서)
SIGNUP = {
    "udj": "우리동네 직업계고",
    "diary": "기록해",
    "readyhae": "준비해",
    "issued": "발급 계정",
    "udlms": "udlms",
    "gangsa": "강사잇다",
}
SIGNUP_ORDER = list(SIGNUP.keys())

UDJ_ROLE = {"student": "학생", "teacher": "선생님", "school": "학교", "cs": "상담 직원", "admin": "운영자"}
DIARY_ROLE = {"student": "학생", "teacher": "선생님", "school": "학교", "admin": "운영자"}
READY_ROLE = {"student": "학생", "teacher": "선생님", "super": "최종관리자"}
GANGSA_ROLE = {"teacher": "교사", "instructor": "강사", "admin": "관리자"}
ISSUED_NOTE = {"school": "운영자가 발급한 학교 계정", "admin": "운영자 계정", "cs": "상담 직원 계정",
               "teacher": "학교 계정이 만든 선생님 계정"}

# ─────────────────────────────────────────────────────────────────────────────
# 받기
# ─────────────────────────────────────────────────────────────────────────────
def ingest(blocks: List[dict], problems: List[dict]) -> None:
    now = iso()
    changed = False
    with tx():
        for b in blocks:
            src = str(b.get("source") or "")
            rows = b.get("rows")
            if src not in SOURCES or not isinstance(rows, list):
                continue
            ex("INSERT INTO acct_src(source, rows, n, at, error) VALUES(?,?,?,?, '') ON CONFLICT(source) DO UPDATE "
               "SET rows=excluded.rows, n=excluded.n, at=excluded.at, error=''",
               src, json.dumps(rows, ensure_ascii=False), len(rows), now)
            changed = True
        for p in problems:
            src = str(p.get("source") or "")
            if src in SOURCES:
                # 못 읽었으면 지난 목록은 그대로 두고 문제만 적는다
                ex("INSERT INTO acct_src(source, rows, n, at, error) VALUES(?, '[]', 0, NULL, ?) "
                   "ON CONFLICT(source) DO UPDATE SET error=excluded.error", src, str(p.get("error") or "")[:300])
    if changed:
        rebuild()


def _src_rows(src: str) -> List[dict]:
    v = val("SELECT rows FROM acct_src WHERE source=?", src)
    try:
        return json.loads(v) if v else []
    except ValueError:
        return []


# ─────────────────────────────────────────────────────────────────────────────
# 합치기
# ─────────────────────────────────────────────────────────────────────────────
_FRAC = re.compile(r"(\.\d+)")


def parse_iso(s):
    """PostgreSQL json 의 시각(소수 자리 수가 제각각)도 읽는다. 초 아래는 버린다."""
    return _parse_iso(_FRAC.sub("", s, 1)) if isinstance(s, str) else None


def t(s) -> Optional[str]:
    """시각을 운영실 형식(UTC ...Z)으로. 정렬·비교를 글자로 하므로 한 형식으로 맞춘다."""
    d = parse_iso(s)
    return iso(d) if d else None


def _secs(a: Optional[str], b: Optional[str]) -> Optional[float]:
    """b - a (초)"""
    da, db = parse_iso(a), parse_iso(b)
    if not da or not db:
        return None
    return (db - da).total_seconds()


def _later(*vals: Optional[str]) -> Optional[str]:
    ds = [(parse_iso(v), v) for v in vals if v]
    ds = [x for x in ds if x[0]]
    return iso(max(ds)[0]) if ds else None


def infer_signup(u: dict, d: Optional[dict], r: Optional[dict]) -> Tuple[str, str]:
    """공용 계정이 어디서 가입했는지(가입한 곳, 근거)."""
    role = u.get("role") or "student"
    if role in ISSUED_NOTE:
        return "issued", ISSUED_NOTE[role]
    cands = []
    for src, row in (("diary", d), ("readyhae", r)):
        if not row:
            continue
        gap = _secs(u.get("created_at"), row.get("created_at"))
        if gap is not None and -60 <= gap <= SAME_WINDOW:
            cands.append((abs(gap), src, "same"))
            continue
        cgap = _secs(u.get("consent_at"), row.get("created_at")) if u.get("consent_at") else None
        if cgap is not None and -60 <= cgap <= CHILD_WINDOW:
            cands.append((CHILD_WINDOW + abs(cgap), src, "child"))
    if cands:
        cands.sort()
        _, src, how = cands[0]
        name = SIGNUP[src]
        if src == "readyhae" and r and r.get("role") in ("teacher", "super"):
            return src, "준비해 학교 관리자가 선생님으로 초대해 만든 계정"
        if how == "child":
            return src, f"보호자 동의 뒤 {name}에 처음 들어와 {name} 가입으로 봄"
        return src, f"{name} 가입 화면에서 만든 계정(계정과 {name} 회원 정보가 함께 생김)"
    return "udj", "우리동네 직업계고에서 만든 계정" + (" — 기록해·준비해에는 나중에 로그인" if (d or r) else "")


def _shared_rows() -> List[tuple]:
    udj = _src_rows("udj")
    diary = {int(x["uid"]): x for x in _src_rows("diary") if x.get("uid") is not None}
    ready = {int(x["uid"]): x for x in _src_rows("readyhae") if x.get("uid") is not None}
    out = []
    for u in udj:
        uid = int(u["uid"])
        d, r = diary.get(uid), ready.get(uid)
        signup, note = infer_signup(u, d, r)
        uses = ["udj"] + (["diary"] if d else []) + (["readyhae"] if r else [])
        roles = [f"UDJ {UDJ_ROLE.get(u.get('role'), u.get('role') or '-')}"]
        if d:
            roles.append(f"기록해 {DIARY_ROLE.get(d.get('role'), d.get('role') or '-')}")
        if r:
            rr = READY_ROLE.get(r.get("role"), r.get("role") or "-")
            roles.append(f"준비해 {'총괄 ' if r.get('is_chief') else ''}{rr}")
        if u.get("wait_guardian"):
            status = "guardian"
        elif not u.get("active", True):
            status = "blocked"
        elif (parse_iso(u.get("suspended_until")) or utcnow()) > utcnow():
            status = "suspended"
        else:
            status = "active"
        school = u.get("school") or (d or {}).get("school") or (r or {}).get("school") or ""
        detail = {
            "udj": {k: u.get(k) for k in ("uid", "role", "created_at", "consent_at", "suspended_until", "active")},
            "diary": {k: d.get(k) for k in ("role", "school", "created_at", "last_login_at")} if d else None,
            "readyhae": {k: r.get(k) for k in ("role", "is_chief", "active", "school", "created_at", "last_login_at")} if r else None,
        }
        out.append((f"shared:{uid}", "shared", u.get("name") or "", u.get("email") or "", " · ".join(roles), school,
                    signup, note, json.dumps(uses), status, t(u.get("created_at")),
                    _later((d or {}).get("last_login_at"), (r or {}).get("last_login_at")),
                    json.dumps(detail, ensure_ascii=False)))
    return out


def _udlms_rows() -> List[tuple]:
    out = []
    for u in _src_rows("udlms"):
        st = u.get("status") or "active"
        status = "withdrawn" if st == "withdrawn" or u.get("withdrawn_at") else ("blocked" if st == "suspended" else "active")
        tenant = u.get("tenant") or ""
        role = "플랫폼 운영자" if u.get("platform_admin") else (u.get("roles") or "회원")
        note = f"{tenant} 사이트에서 만든 계정" if tenant else "udlms 플랫폼 계정(기관 없음)"
        detail = {k: u.get(k) for k in ("uid", "login_id", "tenant", "roles", "status", "created_at", "last_login_at", "withdrawn_at")}
        out.append((f"udlms:{u['uid']}", "udlms", u.get("name") or "", u.get("email") or u.get("login_id") or "", role,
                    tenant, "udlms", note, json.dumps(["udlms"]), status, t(u.get("created_at")), t(u.get("last_login_at")),
                    json.dumps(detail, ensure_ascii=False)))
    return out


def _gangsa_rows() -> List[tuple]:
    out = []
    for u in _src_rows("gangsa"):
        role = GANGSA_ROLE.get(u.get("role"), u.get("role") or "-")
        if u.get("role") == "teacher" and u.get("verify"):
            role += {"pending": "(인증 대기)", "approved": "(인증됨)", "rejected": "(인증 반려)"}.get(u["verify"], "")
        status = "withdrawn" if u.get("deleted") else ("blocked" if u.get("suspended") else "active")
        note = "강사잇다 관리자 계정" if u.get("role") == "admin" else f"강사잇다에서 {role.split('(')[0]}로 가입"
        detail = {k: u.get(k) for k in ("uid", "role", "verify", "email_verified", "created_at", "last_login_at")}
        out.append((f"gangsa:{u['uid']}", "gangsa", u.get("name") or "", u.get("email") or "", role, u.get("school") or "",
                    "gangsa", note, json.dumps(["gangsa"]), status, t(u.get("created_at")), t(u.get("last_login_at")),
                    json.dumps(detail, ensure_ascii=False)))
    return out


def rebuild() -> int:
    rows = _shared_rows() + _udlms_rows() + _gangsa_rows()
    with tx() as c:
        c.execute("DELETE FROM accounts")
        c.executemany("INSERT OR REPLACE INTO accounts(key, grp, name, email, role, school, signup, signup_note, uses, "
                      "status, created_at, last_login_at, detail) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    return len(rows)


# ─────────────────────────────────────────────────────────────────────────────
# 화면
# ─────────────────────────────────────────────────────────────────────────────
STATUS = {"active": "사용 중", "guardian": "보호자 동의 대기", "suspended": "기간 정지", "blocked": "정지", "withdrawn": "탈퇴"}


def _out(r: dict) -> dict:
    return {"key": r["key"], "group": r["grp"], "name": r["name"], "email": r["email"], "role": r["role"],
            "school": r["school"], "signup": r["signup"], "signup_name": SIGNUP.get(r["signup"], r["signup"]),
            "signup_note": r["signup_note"], "uses": json.loads(r["uses"] or "[]"), "status": r["status"],
            "status_name": STATUS.get(r["status"], r["status"]), "created_at": r["created_at"],
            "last_login_at": r["last_login_at"]}


def listing(signup: str = "", uses: str = "", search: str = "", status: str = "", offset: int = 0,
            limit: int = 50) -> dict:
    where, args = [], []
    if signup in SIGNUP:
        where.append("signup=?")
        args.append(signup)
    if uses in ("udj", "diary", "readyhae", "udlms", "gangsa"):
        where.append("uses LIKE ?")
        args.append(f'%"{uses}"%')
    if status in STATUS:
        where.append("status=?")
        args.append(status)
    s = (search or "").strip()
    if s:
        like = "%" + s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append("(name LIKE ? ESCAPE '\\' OR email LIKE ? ESCAPE '\\' OR school LIKE ? ESCAPE '\\')")
        args += [like, like, like]
    w = (" WHERE " + " AND ".join(where)) if where else ""
    limit = max(1, min(200, int(limit)))
    offset = max(0, int(offset))
    total = val(f"SELECT COUNT(*) FROM accounts{w}", *args, default=0)
    rows = q(f"SELECT * FROM accounts{w} ORDER BY created_at DESC, key LIMIT ? OFFSET ?", *args, limit, offset)
    counts = {r["signup"]: r["n"] for r in q("SELECT signup, COUNT(*) AS n FROM accounts GROUP BY signup")}
    from .core import kst_now
    today0 = kst_now().replace(hour=0, minute=0, second=0, microsecond=0)
    today = {r["signup"]: r["n"] for r in q("SELECT signup, COUNT(*) AS n FROM accounts WHERE created_at >= ? "
                                            "GROUP BY signup", iso(today0))}
    srcs = {r["source"]: {"n": r["n"], "at": r["at"], "error": r["error"] or ""} for r in q("SELECT source, n, at, error FROM acct_src")}
    return {
        "total": total, "offset": offset, "limit": limit, "items": [_out(r) for r in rows],
        "signups": [{"id": k, "name": v, "count": counts.get(k, 0), "today": today.get(k, 0)} for k, v in SIGNUP.items()],
        "all_count": sum(counts.values()),
        "sources": srcs,
        "updated_at": _later(*[x["at"] for x in srcs.values()]),
    }


def detail(key: str) -> Optional[dict]:
    r = q1("SELECT * FROM accounts WHERE key=?", key)
    if not r:
        return None
    out = _out(r)
    try:
        out["detail"] = json.loads(r["detail"] or "{}")
    except ValueError:
        out["detail"] = {}
    return out
