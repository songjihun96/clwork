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
def company_rows(m: Member) -> list:
    """학생의 회사 이력 줄(CompanyHistory). 세션에 붙어 있지 않거나 줄이 없으면 []."""
    from sqlalchemy.orm import object_session
    from .models import CompanyHistory
    db = object_session(m) if m is not None else None
    if db is None or not m.id:
        return []
    return db.query(CompanyHistory).filter(CompanyHistory.member_id == m.id).all()


def pick_current(rows: list):
    """'지금 다니는 회사' 규칙: 끝이 없는('현재') 줄이 하나면 그 줄,
    없거나 여럿이면 시작이 가장 최근인 줄, 줄이 없으면 None.
    근거: 작업 T-20261206-5fc611 owner_answers(2026-12-06T09:00:18, admin) 질문
    "[선생님 화면 회사명] '현재' 회사가 없거나(모두 끝남) 여러 개일 때는 무엇을 보일까요?
    제안: 시작이 가장 최근인 회사, 없으면 빈칸." → 답 "제안대로". 작업 inputs 에도 같은 규칙.
    /me·선생님 목록·알림·CSV·members.company_enc 사본이 모두 이 규칙을 쓴다.
    rows 는 (name, start(y,m), end(y,m)|None, 순서키) 묶음."""
    if not rows:
        return None
    cur = [r for r in rows if r[2] is None]
    if len(cur) == 1:
        return cur[0]
    return max(rows, key=lambda r: (r[1], r[3]))


def _row_tuples(rows: list) -> list:
    return [(crypto.decrypt(r.company_enc) if r.company_enc else "", (r.start_year or 0, r.start_month or 0),
             (r.end_year, r.end_month or 0) if r.end_year is not None else None, r.id or 0) for r in rows]


def company_of(m: Member) -> str:
    """지금 다니는 회사(선생님 화면·CSV·알림·내 정보의 company). 회사 이력이 아직 없으면(옮기기 전) 예전 칸을 본다."""
    rows = company_rows(m)
    if rows:
        cur = pick_current(_row_tuples(rows))
        return cur[0] if cur else ""
    return crypto.decrypt(m.company_enc) if m.company_enc else ""


def all_company_names(m: Member) -> list:
    """회사 이력의 모든 이름(지난 회사 포함) + 예전 칸. 강사·AI 에게 보낼 글에서 가리는 데 쓴다."""
    names = [t[0] for t in _row_tuples(company_rows(m))]
    if m is not None and m.company_enc:
        names.append(crypto.decrypt(m.company_enc))
    out = []
    for n in names:
        n = (n or "").strip()
        if n and n not in out:
            out.append(n)
    return out


# ── 졸업 연도·잠금 ─────────────────────────────────────────
def school_year(today: Optional[date] = None) -> int:
    """학년도(3월 시작). 1·2월은 지난해 학년도."""
    d = today or today_kst()
    return d.year - 1 if d.month < 3 else d.year


def grad_year_from_grade(grade, today: Optional[date] = None) -> Optional[int]:
    """우동직 학년(1~3)으로 졸업 연도 계산. 예: 2026-12 3학년 → 2027, 2027-01 3학년 → 2027."""
    try:
        g = int(grade)
    except (TypeError, ValueError):
        return None
    if not 1 <= g <= 3:
        return None
    return school_year(today) + 4 - g


def lock_from(m: Member) -> Optional[date]:
    gy = getattr(m, "graduation_year", None)
    return date(int(gy), 1, 1) if gy else None


def is_locked(m: Member, today: Optional[date] = None) -> bool:
    """졸업 연도 1월 1일(한국 시간 0시)부터 학과·반·현장실습 시작일은 학생이 못 고친다.
    today 를 넣으면 그 날 기준(시험용). 기본은 today_kst()."""
    lf = lock_from(m)
    return bool(lf and (today or today_kst()) >= lf)


def parse_start_date(raw) -> Optional[date]:
    """현장실습 시작일. 빈 값이면 None, 형식이 틀리거나 1년 넘게 뒤면 400."""
    if not raw:
        return None
    try:
        d = date.fromisoformat(str(raw))
    except ValueError:
        raise HTTPException(status_code=400, detail="현장실습 시작일을 다시 확인해 주세요.")
    t = today_kst()
    try:
        limit = t.replace(year=t.year + 1)
    except ValueError:              # 2월 29일
        limit = t.replace(year=t.year + 1, day=28)
    if d > limit:
        raise HTTPException(status_code=400, detail="현장실습 시작일을 다시 확인해 주세요.")
    return d


def parse_grad_year(raw) -> Optional[int]:
    """선생님·운영자가 넣는 졸업 연도: 빈 값이면 None, 2015~올해+4."""
    if raw is None or raw == "":
        return None
    try:
        y = int(raw)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="졸업 연도를 다시 확인해 주세요.")
    if isinstance(raw, bool) or not 2015 <= y <= today_kst().year + 4:
        raise HTTPException(status_code=400, detail="졸업 연도를 다시 확인해 주세요.")
    return y


DEPT_MAX = 40


def apply_staff_edit(m: Member, body: dict) -> None:
    """담당 선생님·운영자가 학생의 학과·반·현장실습 시작일·졸업 연도를 고친다(잠금과 상관없음).
    모든 칸을 먼저 검사하고 바꾼다."""
    new = {}
    if "department" in body:
        new["department"] = need_text(body.get("department"), "학과", DEPT_MAX, required=False)
    if "class_name" in body:
        new["class_name"] = need_text(body.get("class_name"), "반", 20, required=False)
    if "start_date" in body:
        new["start_date"] = parse_start_date(body.get("start_date"))
    if "grad_year" in body:
        new["graduation_year"] = parse_grad_year(body.get("grad_year"))
    for k, v in new.items():
        setattr(m, k, v)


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
