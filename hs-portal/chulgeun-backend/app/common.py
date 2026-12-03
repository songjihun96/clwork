"""여러 곳에서 쓰는 것: 한국 시간·한 주 계산·설정값·학교 코드."""

import json
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from . import crypto
from .models import Member, School, Setting

KST = timezone(timedelta(hours=9))


def now_kst() -> datetime:
    return datetime.now(KST).replace(tzinfo=None)


def to_kst(dt: Optional[datetime]) -> Optional[datetime]:
    """DB 에는 UTC 로 둔다. 화면에는 한국 시간으로."""
    return dt + timedelta(hours=9) if dt else None


def iso_kst(dt: Optional[datetime]) -> Optional[str]:
    k = to_kst(dt)
    return k.isoformat(timespec="minutes") if k else None


def today_kst() -> date:
    return now_kst().date()


def monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


# ── 한 주 체크 기간 ─────────────────────────────────────────
# 금요일 0시에 열리고 다음 주 월요일 낮 12시에 닫힌다(답변 초안 ⑧ 권장안). 월요일 오전까지 낸 것은 지난주 것.
# 그 안에 다시 내면 덮어쓴다. 기간 밖에는 지난 결과만 보인다.
OPEN_WEEKDAY = 4          # 금요일
CLOSE_HOURS = 3 * 24 + 12  # 금 0시 → 월 12시


def check_window(at: Optional[datetime] = None) -> dict:
    """{week_start, open, opens_at, closes_at, label}. week_start 는 지금 체크하면 들어갈 주(월요일)."""
    at = at or now_kst()
    d = at.date()
    ws = monday(d)
    fri = datetime.combine(ws + timedelta(days=OPEN_WEEKDAY), datetime.min.time())
    if at < fri:
        # 월~목. 월요일 낮 12시 전이면 지난주 체크가 아직 열려 있다.
        prev_ws = ws - timedelta(days=7)
        prev_fri = datetime.combine(prev_ws + timedelta(days=OPEN_WEEKDAY), datetime.min.time())
        if at < prev_fri + timedelta(hours=CLOSE_HOURS):
            ws, fri = prev_ws, prev_fri
    close = fri + timedelta(hours=CLOSE_HOURS)
    is_open = fri <= at < close
    end = ws + timedelta(days=OPEN_WEEKDAY)
    days = "월화수목금토일"
    end_txt = f"{end.day}일" if end.month == ws.month else f"{end.month}월 {end.day}일"
    label = (f"{fri.month}월 {fri.day}일 금요일 · {ws.month}월 {ws.day}일({days[ws.weekday()]})~"
             f"{end_txt}({days[end.weekday()]}) 돌아보기")
    return {"week_start": ws, "open": is_open, "opens_at": fri, "closes_at": close, "label": label}


def current_week() -> date:
    """요약·현황 화면이 기준으로 삼는 주: 체크가 열려 있으면 그 주, 아니면 가장 최근에 열렸던 주."""
    w = check_window()
    if w["open"] or now_kst() >= w["opens_at"]:
        return w["week_start"]
    return w["week_start"] - timedelta(days=7)


# ── 설정값 ────────────────────────────────────────────────
# 선생님 알림 조건(가정값, 학교 의견 받아 조정 — 지시서 3-②). 운영자 화면에서 바꾼다.
DEFAULT_RULES = {"cloud_min": 4, "any_risk": True, "help_teacher": True}


def get_setting(db: Session, key: str, default):
    row = db.get(Setting, key)
    if not row:
        return default
    try:
        return json.loads(row.value)
    except ValueError:
        return default


def set_setting(db: Session, key: str, value) -> None:
    row = db.get(Setting, key)
    if not row:
        row = Setting(key=key)
        db.add(row)
    row.value = json.dumps(value, ensure_ascii=False)


def alert_rules(db: Session) -> dict:
    r = dict(DEFAULT_RULES)
    r.update(get_setting(db, "alert_rules", {}) or {})
    return r


# ── 학교 ──────────────────────────────────────────────────
CODE_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # 헷갈리는 0·O·1·I 뺌


def new_code(db: Session) -> str:
    while True:
        c = "".join(secrets.choice(CODE_CHARS) for _ in range(6))
        if not db.query(School).filter(School.code == c).first():
            return c


def school_open(s: Optional[School]) -> bool:
    return bool(s and s.active and (not s.period_end or s.period_end >= today_kst()))


def ensure_school_open(db: Session, m: Member) -> School:
    s = db.get(School, m.school_id) if m.school_id else None
    if not s:
        raise HTTPException(status_code=403, detail="학교 코드를 먼저 넣어 주세요.")
    if not school_open(s):
        raise HTTPException(status_code=403, detail="학교 이용 기간이 끝났어요. 담당 선생님께 문의해 주세요.")
    return s


# ── 개인정보 칸 ───────────────────────────────────────────
def company_of(m: Member) -> str:
    return crypto.decrypt(m.company_enc) if m.company_enc else ""


def phone_of(m: Member) -> str:
    return crypto.decrypt(m.phone_enc) if m.phone_enc else ""


def norm_phone(v: str) -> str:
    digits = re.sub(r"\D", "", v or "")
    if digits and not re.fullmatch(r"01\d{8,9}", digits):
        raise HTTPException(status_code=400, detail="휴대폰 번호를 다시 확인해 주세요.")
    return digits


def fmt_phone(d: str) -> str:
    if len(d) == 11:
        return f"{d[:3]}-{d[3:7]}-{d[7:]}"
    if len(d) == 10:
        return f"{d[:3]}-{d[3:6]}-{d[6:]}"
    return d


def need_text(v, label: str, limit: int, required: bool = True) -> str:
    s = (v or "").strip() if isinstance(v, str) else ""
    if required and not s:
        raise HTTPException(status_code=400, detail=f"{label}을(를) 적어 주세요.")
    if len(s) > limit:
        raise HTTPException(status_code=400, detail=f"{label}은(는) {limit}자까지 쓸 수 있어요.")
    return s


def week_no(m: Member) -> Optional[int]:
    """현장실습 ○주차(시작일부터, 1주차부터)."""
    if not m.start_date:
        return None
    days = (today_kst() - m.start_date).days
    return days // 7 + 1 if days >= 0 else None
