"""운영 점검(명세서 9장): 서버 오류 알림, 접속 통계, 학교 이름 찾기(나이스 공개 API)."""
import hashlib
import hmac
import json
import logging
import re
import time
import traceback
import urllib.parse
import urllib.request
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import config, mailer
from .db import SessionLocal
from .models import ErrorLog, MailLog, PageViewDaily, User, VisitorDaily
from .util import now, today

log = logging.getLogger("gangsa.ops")
MAIL_EVERY = timedelta(hours=1)      # 같은 오류는 1시간에 한 번만 메일
CLIENT_MAILS_PER_DAY = 5             # 화면 오류 메일은 하루 5통까지(새 종류만)


# ---------------- 오류 ----------------
def _sig(kind: str, key: str) -> str:
    return hashlib.sha256(f"{kind}|{key}".encode()).hexdigest()[:64]


def record_error(kind: str, message: str, trace: str = "", method: str = "", path: str = "", user_id=None):
    """오류를 묶어서 남기고, 새 오류(또는 1시간 지난 같은 오류)는 관리자에게 메일. 실패해도 조용히."""
    try:
        db = SessionLocal()
        try:
            # 같은 오류 묶기: 서버는 마지막 코드 위치 + 예외 종류, 화면은 메시지 + 화면 경로
            if kind == "server":
                frames = re.findall(r'File "([^"]+)", line (\d+)', trace)
                mine = [f for f in frames if "/app/" in f[0].replace("\\", "/")]
                loc = ":".join(mine[-1]) if mine else (":".join(frames[-1]) if frames else "")
                key = f"{loc}|{message.split(':')[0][:120]}"
            else:
                key = f"{re.sub(r'[0-9]+', '#', path)[:80]}|{message[:160]}"
            sig = _sig(kind, key)
            row = db.scalars(select(ErrorLog).where(ErrorLog.sig == sig)).first()
            if row:
                row.count += 1
                row.last_at, row.resolved = now(), False
                row.trace = trace[-8000:] or row.trace
            else:
                row = ErrorLog(sig=sig, kind=kind, method=method[:8], path=path[:200], message=message[:500],
                               trace=trace[-8000:], user_id=user_id)
                db.add(row)
            db.commit()
            send = row.mailed_at is None or row.mailed_at < now() - MAIL_EVERY
            if send and kind == "client":
                since = now() - timedelta(days=1)
                n = db.scalar(select(func.count()).select_from(ErrorLog).where(
                    ErrorLog.kind == "client", ErrorLog.mailed_at >= since)) or 0
                send = n < CLIENT_MAILS_PER_DAY and row.count == 1
            if send:
                row.mailed_at = now()
                db.commit()
                body = (f"{'서버' if kind == 'server' else '화면'} 오류가 났어요({row.count}번째).\n\n"
                        f"{row.method} {row.path}\n{row.message}\n\n{(trace or '')[-2500:]}\n\n"
                        f"오류 목록: {config.PUBLIC_BASE_URL}/a/ops")
                for a in db.scalars(select(User).where(User.role == "admin", User.suspended.is_(False))):
                    if a.pw_hash:
                        mailer.to_user(db, a, f"[오류] {row.message[:60]}", body, "error_alert")
        finally:
            db.close()
    except Exception:  # noqa: BLE001 — 오류 기록이 또 오류를 내면 안 된다
        log.exception("오류 기록 실패")


def server_error(request, exc, user_id=None):
    record_error("server", f"{type(exc).__name__}: {exc}", "".join(traceback.format_exception(exc)),
                 request.method, request.url.path, user_id)


# ---------------- 접속 통계 ----------------
_ID = re.compile(r"/\d+")


def norm_path(p: str) -> str:
    p = (p or "/").split("?")[0].split("#")[0][:80]
    return _ID.sub("/:id", p) or "/"


def add_pageview(db: Session, path: str, vid: str, role: str):
    d = today()
    path = norm_path(path)
    role = role if role in ("teacher", "instructor", "admin") else "guest"
    row = db.scalars(select(PageViewDaily).where(PageViewDaily.day == d, PageViewDaily.path == path,
                                                 PageViewDaily.role == role)).first()
    if row:
        row.views += 1
    else:
        db.add(PageViewDaily(day=d, path=path, role=role, views=1))
    if vid:
        h = hmac.new(config.SECRET_KEY.encode(), f"{d}|{vid}".encode(), hashlib.sha256).hexdigest()[:32]
        if not db.scalar(select(VisitorDaily.id).where(VisitorDaily.day == d, VisitorDaily.vid == h)):
            db.add(VisitorDaily(day=d, vid=h, role=role))
    try:
        db.commit()
    except Exception:  # noqa: BLE001 — 동시에 같은 줄을 만들면 한쪽은 버린다(통계라 괜찮음)
        db.rollback()


def traffic(db: Session, days: int = 14) -> dict:
    start = today() - timedelta(days=days - 1)
    views = dict(db.execute(select(PageViewDaily.day, func.sum(PageViewDaily.views))
                            .where(PageViewDaily.day >= start).group_by(PageViewDaily.day)).all())
    vis = dict(db.execute(select(VisitorDaily.day, func.count()).where(VisitorDaily.day >= start)
                          .group_by(VisitorDaily.day)).all())
    by_role = dict(db.execute(select(VisitorDaily.role, func.count()).where(VisitorDaily.day >= today() - timedelta(days=6))
                              .group_by(VisitorDaily.role)).all())
    signups = dict(db.execute(select(func.date(User.created_at), func.count()).where(User.created_at >= start)
                              .group_by(func.date(User.created_at))).all())
    signups = {str(k)[:10]: v for k, v in signups.items()}
    top = db.execute(select(PageViewDaily.path, func.sum(PageViewDaily.views).label("v"))
                     .where(PageViewDaily.day >= today() - timedelta(days=6))
                     .group_by(PageViewDaily.path).order_by(func.sum(PageViewDaily.views).desc()).limit(12)).all()
    rows = []
    for i in range(days):
        d = start + timedelta(days=i)
        rows.append({"day": d.isoformat(), "views": int(views.get(d, 0) or 0), "visitors": int(vis.get(d, 0) or 0),
                     "signups": int(signups.get(d.isoformat(), 0))})
    return {"days": rows, "byRole": by_role, "top": [{"path": p, "views": int(v)} for p, v in top]}


# ---------------- 학교 찾기(나이스) ----------------
_REG = [("서울", "서울"), ("부산", "부산"), ("대구", "대구"), ("인천", "인천"), ("광주", "광주"), ("대전", "대전"),
        ("울산", "울산"), ("세종", "세종"), ("경기", "경기"), ("강원", "강원"), ("충청북", "충북"), ("충청남", "충남"),
        ("전라북", "전북"), ("전북", "전북"), ("전라남", "전남"), ("경상북", "경북"), ("경상남", "경남"), ("제주", "제주")]
_cache: dict[str, tuple[float, list]] = {}


def _region(s: str) -> str:
    for k, v in _REG:
        if (s or "").startswith(k):
            return v
    return ""


def search_schools(q: str, track: str) -> list[dict]:
    q = (q or "").strip()
    if len(q) < 2:
        return []
    ck = f"{track}|{q}"
    hit = _cache.get(ck)
    if hit and hit[0] > time.time():
        return hit[1]
    params = {"Type": "json", "pIndex": 1, "pSize": 30, "SCHUL_NM": q}
    if config.env("NEIS_API_KEY"):  # 키가 없으면 빼고 부른다(나이스 시범 사용: 결과 5건까지)
        params["KEY"] = config.env("NEIS_API_KEY")
    params["SCHUL_KND_SC_NM"] = "중학교" if track == "mid" else "고등학교"
    url = "https://open.neis.go.kr/hub/schoolInfo?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "gangsaitda"}), timeout=5) as r:
            data = json.loads(r.read().decode("utf-8"))
        rows = data["schoolInfo"][1]["row"]
    except Exception:  # noqa: BLE001 — 없거나 실패하면 직접 입력하면 된다
        rows = []
    out = []
    for x in rows:
        hs = x.get("HS_SC_NM") or ""
        if track == "mid":
            level = "중학교"
        elif hs == "특성화고":
            level = hs
        elif "산업수요" in (x.get("SPCLY_PURPS_HS_ORD_NM") or "") or hs == "마이스터고":
            level = "마이스터고"  # 나이스는 마이스터고를 '특목고(산업수요 맞춤형 고등학교)'로 분류한다
        elif hs == "일반고":
            level = "일반고(직업계열)"
        else:
            continue  # 특목고·자율고 등은 직업계고 선생님 대상이 아님
        out.append({"name": x.get("SCHUL_NM"), "region": _region(x.get("LCTN_SC_NM", "")), "level": level,
                    "addr": (x.get("ORG_RDNMA") or "")[:60], "phone": x.get("ORG_TELNO") or ""})
    out.sort(key=lambda s: (s["level"] == "일반고(직업계열)", s["name"]))
    if rows:  # 실패·빈 결과는 담아 두지 않는다(나이스가 잠깐 안 될 때 하루 종일 빈 목록이 되지 않게)
        _cache[ck] = (time.time() + 86400, out[:20])
    if len(_cache) > 2000:
        _cache.clear()
    return out[:20]


# ---------------- 메일 기록 ----------------
def mail_log(db: Session, n: int = 100) -> list[dict]:
    rows = db.scalars(select(MailLog).order_by(MailLog.id.desc()).limit(n)).all()
    return [{"to": r.to, "subject": r.subject, "kind": r.kind, "status": r.status, "error": r.error,
             "at": r.created_at.strftime("%m-%d %H:%M")} for r in rows]
