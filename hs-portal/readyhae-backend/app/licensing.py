"""이용권과 회원 등급별 기능.

· 학교 이용권 = 학교 이용 기간(period_start ~ period_end). 오늘이 그 안이면 '이용권 결제 완료' 학교다.
· 학생 회원 등급은 둘이다.
    paid  이용권 결제 완료 회원: 이용권이 살아 있는 학교에 가입 코드로 연결된 학생
    free  무료 회원: 그 밖의 학생(학교 연결 전, 이용권이 끝났거나 아직 시작 전인 학교)
· 기능마다 무료/이용권 회원에게 열지 말지를 최종관리자가 '이용권·기능 설정'에서 켜고 끈다(UDJ 플랜 혜택과 같은 방식).
· 선생님·최종관리자 화면은 등급과 상관없다.
결제는 붙이지 않는다. 사이트에서 신청을 받고, 운영사가 전화로 연락해 무통장 입금을 받은 뒤 개통한다.
"""

from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from .auth import current_member
from .database import get_db
from .models import Member, School, Setting

# (키, 이름, 설명). 순서대로 설정 화면에 나온다.
FEATURES = [
    ("lessons_watch", "우리학교활용능력1급 영상 시청", "1~4차시 영상 보기와 시청률 기록"),
    ("lessons_write", "내용 요약·느낀 점 작성", "차시별 내용 요약과 느끼고 깨달은 점 제출"),
    ("docx", "내 기록 Word 내려받기", "작성 내용과 3년 플랜을 Word 로 받기"),
    ("study_words", "입학전 공부하기 · 영어단어", "전공 영어단어"),
    ("study_math", "입학전 공부하기 · 기초수학", "세트별 100문제, 채점·풀이·복습"),
    ("study_terms", "입학전 공부하기 · 전공용어", "전공용어 쉬운 설명"),
    ("study_certs", "입학전 공부하기 · 자격증·전공관련직업", "자격증 사다리와 진로별 직업"),
    ("plan", "3년 플랜", "3년·학년·월·주간 목표와 달력"),
    ("notice", "공지사항·학교게시판", "학교 공지와 게시판(학교에 연결돼야 볼 수 있음)"),
    ("videos", "학교/학과영상", "학교·학과 추천 영상"),
    ("qna", "학교에 질문하기", "학교·학과 선생님께 질문"),
    ("board", "우리 기수 게시판", "같은 학교 같은 입학 연도·같은 과 학생끼리 익명 게시판. 공개는 아래 '게시판 공개'에서"),
]
FEATURE_KEYS = [k for k, _, _ in FEATURES]

DEFAULT_FEATURES = {
    # 무료 회원: 혼자 해 보는 공부·계획은 열고, 학교와 주고받는 기능은 이용권 학교만
    "free": {"lessons_watch": True, "lessons_write": True, "docx": False, "study_words": True,
             "study_math": True, "study_terms": True, "study_certs": True, "plan": True,
             "notice": False, "videos": False, "qna": False, "board": False},
    "paid": {k: True for k in FEATURE_KEYS},
}
DEFAULT_PRICING = {
    "months": 12,               # 연간 이용권
    "flat_price": 0,            # 학교 정액(원/기간). 0 이면 '상담 뒤 안내'
    "per_student_price": 0,     # 인원제 1명당(원/기간)
    "min_students": 0,          # 인원제 최소 인원(0 = 제한 없음)
    "flat_on": True,
    "per_student_on": True,
    "notice": "신청서를 확인한 뒤 담당자가 전화로 연락드려 금액과 무통장 입금 계좌를 안내합니다. 입금이 확인되면 이용권을 열어 드립니다.",
}
STATUSES = {"received": "접수", "contacted": "연락함", "paid": "입금 확인", "done": "개통 완료", "cancelled": "취소"}
PLAN_LABEL = {"flat": "학교 정액제", "per_student": "학생 인원제"}


# ── 설정 ──────────────────────────────────────────────────────

def _get(db: Session, key: str, default: dict) -> dict:
    row = db.get(Setting, key)
    out = {**default}
    if row and isinstance(row.value, dict):
        out.update(row.value)
    return out


def _put(db: Session, key: str, value: dict, by: str) -> None:
    row = db.get(Setting, key) or Setting(key=key)
    row.value, row.updated_by, row.updated_at = value, by, datetime.utcnow()
    db.merge(row)
    db.commit()


def pricing(db: Session) -> dict:
    return _get(db, "pricing", DEFAULT_PRICING)


def save_pricing(db: Session, p: dict, by: str) -> dict:
    cur = pricing(db)
    for k in ("months", "flat_price", "per_student_price", "min_students"):
        if k in p:
            try:
                v = int(p[k])
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail="금액·기간은 숫자로 넣어 주세요.")
            if v < 0 or (k == "months" and not 1 <= v <= 60):
                raise HTTPException(status_code=400, detail="이용권 기간은 1~60개월로 정해 주세요." if k == "months" else "0 이상으로 넣어 주세요.")
            cur[k] = v
    for k in ("flat_on", "per_student_on"):
        if k in p:
            cur[k] = bool(p[k])
    if not (cur["flat_on"] or cur["per_student_on"]):
        raise HTTPException(status_code=400, detail="요금제를 하나 이상 켜 주세요.")
    if "notice" in p:
        cur["notice"] = str(p["notice"] or "").strip()[:500]
    _put(db, "pricing", cur, by)
    return cur


def features(db: Session) -> dict:
    stored = _get(db, "features", {})
    return {tier: {k: bool((stored.get(tier) or {}).get(k, DEFAULT_FEATURES[tier][k])) for k in FEATURE_KEYS}
            for tier in ("free", "paid")}


def save_features(db: Session, p: dict, by: str) -> dict:
    cur = features(db)
    for tier in ("free", "paid"):
        for k, v in (p.get(tier) or {}).items():
            if k in FEATURE_KEYS:
                cur[tier][k] = bool(v)
    _put(db, "features", cur, by)
    return cur


# ── 이용권 상태·회원 등급 ─────────────────────────────────────

def license_state(s: Optional[School], today: Optional[date] = None) -> str:
    """active(이용 중) | scheduled(시작 전) | expired(끝남) | none(이용권 없음)."""
    today = today or date.today()
    if not s or not s.period_end:
        return "none"
    if today > s.period_end:
        return "expired"
    if s.period_start and today < s.period_start:
        return "scheduled"
    return "active"


def tier_of(db: Session, m: Member) -> str:
    if m.role != "student" or not m.school_id:
        return "free"
    return "paid" if license_state(db.get(School, m.school_id)) == "active" else "free"


def member_features(db: Session, m: Member) -> dict:
    if m.role != "student":
        return {k: True for k in FEATURE_KEYS}
    return features(db)[tier_of(db, m)]


def require_feature(key: str):
    """학생에게 이 기능이 열려 있는지(선생님·관리자는 통과)."""
    def dep(db: Session = Depends(get_db), m: Member = Depends(current_member)) -> Member:
        if m.role == "student" and not member_features(db, m).get(key, False):
            name = next((n for k, n, _ in FEATURES if k == key), "이 기능")
            raise HTTPException(status_code=403,
                                detail=f"'{name}'은(는) 이용권을 구매한 학교의 학생만 쓸 수 있어요. 학교 선생님께 문의해 주세요.")
        return m
    return dep


def school_license_out(db: Session, s: School) -> dict:
    from .models import Member as M
    used = db.query(M).filter(M.school_id == s.id, M.role == "student").count()
    return {"state": license_state(s), "plan": s.plan or "", "plan_label": PLAN_LABEL.get(s.plan or "", ""),
            "seats": s.seats, "used": used,
            "start": s.period_start.isoformat() if s.period_start else None,
            "end": s.period_end.isoformat() if s.period_end else None}


def quote(db: Session, plan: str, students: Optional[int]) -> int:
    pr = pricing(db)
    if plan == "flat":
        return int(pr["flat_price"])
    return int(pr["per_student_price"]) * int(students or 0)


def period_for(db: Session, start: date) -> tuple:
    """시작일부터 이용권 기간(개월)만큼. 끝은 마지막 날."""
    months = int(pricing(db)["months"])
    y, mth = start.year + (start.month - 1 + months) // 12, (start.month - 1 + months) % 12 + 1
    # 같은 날짜가 없는 달(예: 31일)은 그 달 말일로
    import calendar
    day = min(start.day, calendar.monthrange(y, mth)[1])
    return start, date(y, mth, day) - timedelta(days=1)


# ── 우리 기수 게시판 공개(2026-11-23) ─────────────────────────
# 사용자 결정: 배포해도 최종관리자가 '학생에게 공개'를 켜기 전까지 학생·선생님 메뉴에서 게시판을 숨긴다.
# 공개 전에도 미리 볼 사람(메일)은 쓸 수 있다. 무료/이용권 회원 중 누가 쓰는지는 위 FEATURES 의 board 스위치.

DEFAULT_BOARD_LAUNCH = {"visible": False, "preview_emails": []}


def board_launch(db: Session) -> dict:
    out = _get(db, "board_launch", DEFAULT_BOARD_LAUNCH)
    return {"visible": bool(out.get("visible")), "preview_emails": list(out.get("preview_emails") or [])}


def save_board_launch(db: Session, p: dict, by: str) -> dict:
    import re
    cur = board_launch(db)
    if "visible" in p:
        cur["visible"] = bool(p["visible"])
    if "preview_emails" in p:
        raw = p["preview_emails"]
        items = raw if isinstance(raw, list) else re.split(r"[\s,;]+", str(raw or ""))
        emails = [str(e).strip().lower() for e in items if str(e).strip()]
        if len(emails) > 50 or any("@" not in e for e in emails):
            raise HTTPException(status_code=400, detail="미리 볼 사람 메일을 다시 확인해 주세요(50명까지).")
        cur["preview_emails"] = emails
    _put(db, "board_launch", cur, by)
    return cur


def board_open(db: Session, m: Member) -> bool:
    """이 회원에게 기수 게시판(학생 화면·선생님 관리 화면)이 보이는지. 최종관리자는 늘 본다."""
    if m.role == "super":
        return True
    b = board_launch(db)
    return b["visible"] or (m.email or "").strip().lower() in b["preview_emails"]
