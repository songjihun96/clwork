"""로그인·내 정보·학생 첫 등록.

학생·선생님은 우동직(우리동네 직업계고) 계정으로, 상담 강사는 강사잇다 계정으로 들어온다.
누가 무엇인지는 로그인할 때마다 다시 정한다.
  · 운영자: 우동직 관리자이거나 CHULGEUN_SUPER_EMAILS 에 있는 이메일
  · 담당 교사: 그 이메일이 어느 학교의 담당 교사 목록(StaffInvite)에 있음 — 목록에서 빠지면 다음 로그인부터 못 본다
  · 학생: 나머지 우동직 학생 계정. 학교 코드를 넣어야 학교 기능이 열린다
  · 우동직 선생님·학교 계정인데 목록에 없으면 'none'(안내만 보임)
"""

import os
import re
from datetime import date, datetime
from typing import Dict, List, Optional, Set, Tuple

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

from . import cover_letters, crypto, gangsa, jobfields, ratelimit, settings_flags, udj
from .auth import counselor_token, current_counselor, current_member, log_access, member_token
from .board import adopt_counts, badge
from .common import (DEPT_MAX, company_of, fmt_phone, grad_year_from_grade, is_locked, lock_from, need_text,
                     norm_phone, parse_start_date, phone_of, pick_current, school_open, today_kst, week_no)
from .database import get_db
from .models import CompanyHistory, Counselor, Member, NotifyPref, School, StaffInvite
from .routes_labor import consent_ok, set_consent
from .routes_notify import apply_prefs, prefs_out

router = APIRouter(prefix="/api", tags=["auth"])

LIMIT_LOGIN_FAIL = (5, 300)
LIMIT_LOGIN_FAIL_IP = (100, 3600)
LIMIT_CODE = (30, 600)
PRIVACY_DATE = "2026-12-06"   # 회사 이력(근무 기간)·학과·졸업 연도 반영


def super_emails() -> set:
    raw = (os.getenv("CHULGEUN_SUPER_EMAILS", "") or "").split("#", 1)[0]
    return {e.strip().lower() for e in raw.split(",") if e.strip()}


def _decide_role(db: Session, m: Member, profile: dict) -> None:
    email = (profile.get("email") or "").strip().lower()
    if profile.get("role") == "admin" or email in super_emails():
        m.role, m.school_id = "super", None
        return
    inv = (db.query(StaffInvite).join(School, School.id == StaffInvite.school_id)
           .filter(func.lower(StaffInvite.email) == email, School.active.is_(True))
           .order_by(StaffInvite.id).first())
    if inv:
        m.role, m.school_id = "teacher", inv.school_id
        return
    if m.role == "teacher":          # 담당 교사 목록에서 빠졌다
        m.role, m.school_id = "none", None
        return
    if profile.get("role") == "student":
        if m.role != "student":
            m.role = "student"
        return
    m.role, m.school_id = "none", None


def upsert_member(db: Session, profile: dict) -> Member:
    m = db.query(Member).filter(Member.udj_user_id == profile["udj_user_id"]).first()
    if not m:
        m = Member(udj_user_id=profile["udj_user_id"], role="student")
        db.add(m)
    m.name = (profile.get("name") or "")[:60]
    m.email = (profile.get("email") or "")[:120]
    m.is_active = bool(profile.get("is_active", True))
    _decide_role(db, m, profile)
    # 우동직에 휴대폰 번호가 있으면 문자 받을 번호 기본값으로 둔다(받기는 본인이 켠다)
    if not m.phone_enc and profile.get("phone"):
        try:
            m.phone_enc = crypto.encrypt(norm_phone(profile["phone"]))
        except HTTPException:
            pass
    if m.role == "student":
        # 학과: 비어 있을 때만 우동직 값으로 채운다. 졸업 연도: 비어 있을 때 학년으로 한 번만 계산(다시 계산하지 않음).
        if not (m.department or "").strip() and isinstance(profile.get("department"), str):
            m.department = profile["department"].strip()[:DEPT_MAX]
        if m.graduation_year is None:
            m.graduation_year = grad_year_from_grade(profile.get("grade"))
    db.commit()
    db.refresh(m)
    return m


def me_out(db: Session, m: Member) -> dict:
    s = db.get(School, m.school_id) if m.school_id else None
    phone = phone_of(m)
    cover_ai = bool(m.role == "student" and cover_letters.ai_consented(db, m))
    # 이력관리 탭의 AI 초안 동의(resume_ai_consents)는 여기 넣지 않고 GET /api/s/resume/meta 의 ai.consented 로만 준다
    # (resume_ai_ok 이름은 자기소개서 메뉴 동의 cover_ai_ok 와 같은 값으로 이미 쓰고 있다).
    return {
        "kind": "member", "id": m.id, "role": m.role, "name": m.name, "email": m.email,
        "school": ({"id": s.id, "name": s.name, "open": school_open(s),
                    "period_end": s.period_end.isoformat() if s.period_end else None} if s else None),
        "class_name": m.class_name or "", "department": m.department or "", "company": company_of(m),
        "companies": companies_out(db, m),
        "grad_year": m.graduation_year, "locked": is_locked(m),
        "lock_from": lock_from(m).isoformat() if lock_from(m) else None,
        "start_date": m.start_date.isoformat() if m.start_date else None, "week_no": week_no(m),
        "phone": fmt_phone(phone), "sms_ok": bool(m.sms_ok), "email_ok": bool(m.email_ok),
        "ai_ok": bool(m.ai_ok), "joined": bool(m.school_id and m.joined_at) if m.role == "student" else True,
        # 업종·직무(학생이 넣는 짧은 글, 미입력은 ''). 화면 업종 목록은 GET /api/s/post-options (2026-12-06)
        # API 약속 이름은 job_role, job 은 같은 값(예전 이름)
        "industry": m.industry or "", "job_role": m.job_role or "", "job": m.job_role or "",
        # 자기소개서·면접 질문 AI 동의(고민 게시판 ai_ok 와 따로). 회의 결정 이름 resume_ai_ok 도 같은 값으로 둔다.
        "cover_ai_ok": cover_ai, "resume_ai_ok": cover_ai,
        # 2·3차 범위(2026-12-06): 메뉴 숨김용 기능 스위치, 알림 통로 동의, 노동법 AI 동의(학생만 켤 수 있음)
        "features": settings_flags.api_features(db),
        **prefs_out(db, m),
        "labor_ai_ok": consent_ok(db, m) if m.role == "student" else False,
    }


def counselor_out(db: Session, c: Counselor) -> dict:
    n = adopt_counts(db, [c.id]).get(c.id, 0)
    return {"kind": "counselor", "id": c.id, "role": "counselor", "name": c.name, "email": c.email,
            "certified": bool(c.certified), "adopt_count": n, "badge": badge(n)}


def _ip(request: Request) -> str:
    return ratelimit.client_ip(request)


@router.post("/auth/login")
def login(request: Request, body: dict = Body(...), db: Session = Depends(get_db)):
    email = (body.get("email") or "").strip()
    pw = body.get("password") or ""
    if not email or not pw:
        raise HTTPException(status_code=400, detail="이메일과 비밀번호를 넣어 주세요.")
    ip = _ip(request)
    ratelimit.check(db, "login_fail", f"{ip}|{email}", *LIMIT_LOGIN_FAIL,
                    detail="로그인을 여러 번 틀렸어요. 5분 뒤에 다시 시도해 주세요.")
    ratelimit.check(db, "login_fail_ip", ip, *LIMIT_LOGIN_FAIL_IP)
    try:
        profile = udj.login(email, pw, client_ip=ip)
    except HTTPException as e:
        if e.status_code in (400, 401):
            ratelimit.add(db, "login_fail", f"{ip}|{email}")
            ratelimit.add(db, "login_fail_ip", ip)
        raise
    if profile.get("blocked"):
        raise HTTPException(status_code=403, detail=profile.get("blocked_message") or "정지된 계정입니다.")
    m = upsert_member(db, profile)
    return {"access_token": member_token(m), "me": me_out(db, m)}


@router.post("/auth/counselor-login")
def counselor_login(request: Request, body: dict = Body(...), db: Session = Depends(get_db)):
    """상담 강사: 강사잇다 이메일·비밀번호. 확인은 강사잇다가 한다(잠금·정지 포함)."""
    email = (body.get("email") or "").strip()
    pw = body.get("password") or ""
    if not email or not pw:
        raise HTTPException(status_code=400, detail="이메일과 비밀번호를 넣어 주세요.")
    ratelimit.check(db, "login_fail_ip", _ip(request), *LIMIT_LOGIN_FAIL_IP)
    try:
        info = gangsa.login(email, pw)
    except HTTPException as e:
        if e.status_code in (400, 401):
            ratelimit.add(db, "login_fail_ip", _ip(request))
        raise
    if not info.get("active", True):
        raise HTTPException(status_code=403, detail="강사잇다에서 이용이 정지된 계정이에요.")
    c = db.query(Counselor).filter(Counselor.gangsa_user_id == info["gangsa_user_id"]).first()
    if not c:
        c = Counselor(gangsa_user_id=info["gangsa_user_id"])
        db.add(c)
    if c.blocked:
        raise HTTPException(status_code=403, detail="출근해 운영자가 이 강사 계정의 답변을 막았어요. 운영자에게 문의해 주세요.")
    c.name = (info.get("name") or "")[:60]
    c.email = (info.get("email") or "")[:200]
    c.certified = bool(info.get("certified"))
    c.gangsa_inactive = False
    c.checked_at = datetime.utcnow()
    c.last_login_at = datetime.utcnow()
    db.commit()
    db.refresh(c)
    return {"access_token": counselor_token(c), "me": counselor_out(db, c)}


@router.get("/me")
def me(db: Session = Depends(get_db), m: Member = Depends(current_member)):
    return me_out(db, m)


@router.get("/counselor/me")
def counselor_me(db: Session = Depends(get_db), c: Counselor = Depends(current_counselor)):
    return counselor_out(db, c)


# ── 회사 이력(2026-12-06) ─────────────────────────────────
COMPANY_MAX_ROWS = 10
COMPANY_NAME_MAX = 80
_YM = re.compile(r"^(\d{4})-(\d{2})$")
LOCKED_DETAIL = "졸업 연도부터는 학과·반·현장실습 시작일을 담당 선생님만 고칠 수 있어요."
NOT_JOINED_DETAIL = "학교 코드를 먼저 넣어 주세요."


def _bad_ym():
    raise HTTPException(status_code=400, detail="근무 기간을 다시 확인해 주세요.")


def _parse_ym(v, today: date) -> Tuple[int, int]:
    mt = _YM.match(v.strip()) if isinstance(v, str) else None
    if not mt:
        _bad_ym()
    y, mo = int(mt.group(1)), int(mt.group(2))
    if y < 2000 or not 1 <= mo <= 12:
        _bad_ym()
    # 이번 달부터 12개월 넘게 뒤는 안 됨
    if (y * 12 + mo) - (today.year * 12 + today.month) > 12:
        _bad_ym()
    return y, mo


def _ym(y, mo) -> str:
    return f"{int(y):04d}-{int(mo or 1):02d}"


def blank_start_ids(db: Session, m: Member) -> Set[int]:
    """DB 에 시작 연·월이 이미 비어 있는 내 줄의 id(옮기기에서 현장실습 시작일이 없던 학생의 줄).
    API 약속상 start_ym 은 필수이고, 이 줄을 그대로 다시 보낼 때만 빈 시작을 받는다(모델 nullable 과 무관)."""
    if not m.id:
        return set()
    return {r.id for r in db.query(CompanyHistory.id).filter(CompanyHistory.member_id == m.id,
                                                            CompanyHistory.start_year.is_(None)).all()}


def _int_id(v) -> Optional[int]:
    if v in (None, "") or isinstance(v, bool):
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _sk(start) -> Tuple[int, int]:
    # 비운 시작은 가장 이른 것으로 본다(정렬·비교용)
    return start or (0, 0)


def validate_companies(items, today: Optional[date] = None, blank_ok_ids: Optional[Set[int]] = None) -> List[dict]:
    """회사 이력 검사(API 약속 순서대로, 첫 실패만). 돌려주는 것: [{id,name,start,end}] (start·end 는 (연,월), end None=현재).
    start_ym 은 필수. 다만 blank_ok_ids(DB 에 시작이 이미 빈 기존 줄의 id)에 든 줄은 빈 시작을 그대로 받는다."""
    blank_ok_ids = blank_ok_ids or set()
    today = today or today_kst()
    if not isinstance(items, list) or not items:
        raise HTTPException(status_code=400, detail="회사 이름을 넣어 주세요.")
    rows = []
    for it in items:
        it = it if isinstance(it, dict) else {}
        name = it.get("name")
        rows.append({"raw": it, "name": name.strip() if isinstance(name, str) else ""})
    if any(not r["name"] for r in rows):
        raise HTTPException(status_code=400, detail="회사 이름을 넣어 주세요.")
    if len(rows) > COMPANY_MAX_ROWS:
        raise HTTPException(status_code=400, detail=f"회사는 {COMPANY_MAX_ROWS}곳까지 넣을 수 있어요.")
    if any(len(r["name"]) > COMPANY_NAME_MAX for r in rows):
        raise HTTPException(status_code=400, detail=f"회사 이름은 {COMPANY_NAME_MAX}자까지 쓸 수 있어요.")
    for r in rows:
        st = r["raw"].get("start_ym")
        keep_blank = st in (None, "") and _int_id(r["raw"].get("id")) in blank_ok_ids
        r["start"] = None if keep_blank else _parse_ym(st, today)
        end = r["raw"].get("end_ym")
        r["end"] = _parse_ym(end, today) if end not in (None, "") else None
    if any(r["end"] is not None and r["start"] is not None and r["end"] < r["start"] for r in rows):
        raise HTTPException(status_code=400, detail="끝난 달이 시작한 달보다 빨라요.")
    cur = [r for r in rows if r["end"] is None]
    if len(cur) > 1 or (cur and any(_sk(r["start"]) > _sk(cur[0]["start"]) for r in rows)):
        raise HTTPException(status_code=400, detail="이전 회사의 끝난 달을 먼저 정해 주세요.")
    out, seen = [], set()
    for r in rows:
        rid = r["raw"].get("id")
        if rid in (None, ""):
            rid = None
        else:
            try:
                rid = int(rid)
            except (TypeError, ValueError):
                raise HTTPException(status_code=404, detail="회사 이력을 찾지 못했어요. 화면을 새로고침해 주세요.")
            if rid in seen:
                raise HTTPException(status_code=400, detail="입력한 값을 다시 확인해 주세요.")
            seen.add(rid)
        out.append({"id": rid, "name": r["name"], "start": r["start"], "end": r["end"]})
    return out


def _sort_key(start, end, rid) -> tuple:
    # 시작 오름차순 → 끝난 줄 먼저(끝 오름차순) → '현재'는 맨 뒤 → id
    return (_sk(start), end is None, end or (0, 0), rid)


def companies_out(db: Session, m: Member) -> List[dict]:
    if m.role != "student" or not m.id:
        return []
    rows = db.query(CompanyHistory).filter(CompanyHistory.member_id == m.id).all()
    out = []
    for r in rows:
        # 시작을 비워 둔 줄(옮기기에서 현장실습 시작일이 없던 학생)은 start_ym=null
        start = (r.start_year, r.start_month or 1) if r.start_year else None
        end = (r.end_year, r.end_month or 1) if r.end_year is not None else None
        out.append((_sort_key(start, end, r.id), {
            "id": r.id, "name": crypto.decrypt(r.company_enc) if r.company_enc else "",
            "start_ym": _ym(*start) if start else None, "end_ym": _ym(*end) if end else None,
            "current": end is None}))
    return [x for _, x in sorted(out, key=lambda t: t[0])]


def _check_company_ids(db: Session, m: Member, items: List[dict]) -> Dict[int, CompanyHistory]:
    mine = {r.id: r for r in db.query(CompanyHistory).filter(CompanyHistory.member_id == m.id).all()} if m.id else {}
    for it in items:
        if it["id"] is not None and it["id"] not in mine:
            raise HTTPException(status_code=404, detail="회사 이력을 찾지 못했어요. 화면을 새로고침해 주세요.")
    return mine


def save_companies(db: Session, m: Member, items: List[dict], mine: Dict[int, CompanyHistory]) -> None:
    """목록을 통째로 바꾼다(id 있으면 그 줄 고침, 없으면 새 줄, 빠진 줄은 지움). members.company_enc 도 지금 회사로 맞춤."""
    now = datetime.utcnow()
    keep = {it["id"] for it in items if it["id"] is not None}
    for rid, row in mine.items():
        if rid not in keep:
            db.delete(row)
    placed = []
    for idx, it in enumerate(items):
        row = mine.get(it["id"]) if it["id"] is not None else None
        if row is None:
            row = CompanyHistory(member_id=m.id, created_at=now)
            db.add(row)
        row.company_enc = crypto.encrypt(it["name"])
        row.start_year, row.start_month = it["start"] if it["start"] else (None, None)
        row.end_year, row.end_month = it["end"] if it["end"] else (None, None)
        row.updated_at = now
        # 새 줄은 요청 순서대로 기존 줄 뒤(id 가 아직 없으니 큰 수 + 순서)
        placed.append((_sort_key(it["start"], it["end"], it["id"] if it["id"] is not None else 10 ** 9 + idx), row))
    for i, (_, row) in enumerate(sorted(placed, key=lambda t: t[0])):
        row.sort_order = i
    # company_enc 사본도 common.pick_current 와 같은 규칙(대표 결정 2026-12-06, 근거는 그 함수 설명)
    cur = pick_current([(it["name"], _sk(it["start"]), it["end"], i) for i, it in enumerate(items)])
    m.company_enc = crypto.encrypt(cur[0]) if cur else ""


def _legacy_company(body: dict, start: Optional[date], today: date) -> list:
    """예전 화면이 company(글 하나)만 보낼 때: 현장실습 시작일의 연·월에 시작한 '현재' 회사 한 줄.
    시작일이 없으면 이번 달(API 약속)."""
    name = body.get("company")
    if not isinstance(name, str) or not name.strip():
        return []
    d = start or today
    return [{"id": None, "name": name, "start_ym": _ym(d.year, d.month), "end_ym": None}]


def _norm(v) -> str:
    return (v or "").strip() if isinstance(v, str) else ""


def _apply_profile_fields(db: Session, m: Member, body: dict, first: bool, today: Optional[date] = None) -> None:
    """모든 칸을 먼저 검사하고, 하나라도 틀리면 아무것도 바꾸지 않는다. 그다음 한꺼번에 바꾼다.
    today 를 넣으면 그 날 기준으로 잠금·기간을 본다(시험용)."""
    today = today or today_kst()
    new: dict = {}
    student = m.role == "student"
    if student and not first and "company" in body and "companies" not in body:
        raise HTTPException(status_code=400,
                            detail='회사는 아래 "현장실습 및 취업한 회사" 칸에서 고쳐 주세요. 화면을 새로고침해 주세요.')
    if "companies" in body and not first and not (student and m.school_id and m.joined_at):
        raise HTTPException(status_code=403, detail=NOT_JOINED_DETAIL)
    if "department" in body:
        new["department"] = need_text(body.get("department"), "학과", DEPT_MAX, required=False)
    if "class_name" in body or first:
        new["class_name"] = need_text(body.get("class_name"), "반", 20, required=False)
    if "start_date" in body or first:
        new["start_date"] = parse_start_date(body.get("start_date"))
    if "industry" in body and jobfields.is_open():   # 업종·직무(2026-12-06, 선택, 방침 시행일부터) — 강사에게 '제조업 / 생산관리'처럼 보임
        new["industry"] = jobfields.clean_industry(body.get("industry"))
    if ("job_role" in body or "job" in body) and jobfields.is_open():      # API 약속 이름 job_role(DB 칸 같음), 예전 이름 job 도 받는다
        new["job_role"] = jobfields.clean_job(body["job_role"] if "job_role" in body else body.get("job"))
    # 졸업 연도 1월 1일부터: 학생 본인은 학과·반·현장실습 시작일을 못 바꾼다(같은 값이면 통과).
    # 첫 등록(아직 학교에 들어온 적 없음)은 적어 둔 값이 없으니 막지 않는다.
    if student and is_locked(m, today) and not (first and not m.joined_at):
        cur = {"department": _norm(getattr(m, "department", "")), "class_name": _norm(m.class_name),
               "start_date": m.start_date}
        for k in ("department", "class_name", "start_date"):
            if k in new and new[k] != cur[k]:
                raise HTTPException(status_code=403, detail=LOCKED_DETAIL)
    companies = None
    if "companies" in body:
        companies = validate_companies(body.get("companies"), today, blank_start_ids(db, m))
    elif first:
        companies = validate_companies(_legacy_company(body, new.get("start_date"), today), today)
    mine = _check_company_ids(db, m, companies) if companies is not None else {}
    phone = None
    if "phone" in body:
        phone = norm_phone(body.get("phone") or "")
    if "sms_ok" in body and body.get("sms_ok"):
        has_phone = bool(phone) if phone is not None else bool(phone_of(m))
        if not has_phone:
            raise HTTPException(status_code=400, detail="문자를 받으려면 휴대폰 번호를 넣어 주세요.")

    # ── 여기부터 바꾸기(검사는 모두 끝남) ──
    for k, v in new.items():
        setattr(m, k, v)
    if companies is not None:
        save_companies(db, m, companies, mine)
    if phone is not None:
        m.phone_enc = crypto.encrypt(phone) if phone else ""
        if not phone:
            m.sms_ok = False
    if "sms_ok" in body:
        m.sms_ok = bool(body.get("sms_ok"))
    if "email_ok" in body:
        m.email_ok = bool(body.get("email_ok"))
    if "ai_ok" in body:
        on = bool(body.get("ai_ok"))
        if on and not m.ai_ok:
            m.ai_ok_at = datetime.utcnow()
        m.ai_ok = on


@router.post("/join")
def join(request: Request, body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(current_member)):
    """학생 첫 등록: 학교 코드 + 회사(이력 첫 줄) + 학과·반·현장실습 시작일 + 알림·AI 동의."""
    if m.role != "student":
        raise HTTPException(status_code=403, detail="학생 계정만 학교 코드를 넣을 수 있어요.")
    ratelimit.hit(db, "join_code", f"{m.id}", *LIMIT_CODE, detail="잠시 뒤에 다시 시도해 주세요.")
    code = (body.get("code") or "").strip().upper().replace("-", "").replace(" ", "")
    s = db.query(School).filter(School.code == code).first() if code else None
    if not s:
        raise HTTPException(status_code=400, detail="학교 코드가 맞지 않아요. 담당 선생님께 받은 코드를 다시 확인해 주세요.")
    if not school_open(s):
        raise HTTPException(status_code=403, detail="이 학교는 지금 출근해를 쓸 수 없어요. 담당 선생님께 문의해 주세요.")
    if not body.get("privacy_ok"):
        raise HTTPException(status_code=400, detail="개인정보 수집·이용에 동의해야 쓸 수 있어요.")
    grad = None
    if m.graduation_year is None and body.get("admission_year") not in (None, ""):
        try:
            ay = int(body.get("admission_year"))
        except (TypeError, ValueError):
            ay = 0
        if isinstance(body.get("admission_year"), bool) or not 2015 <= ay <= today_kst().year:
            raise HTTPException(status_code=400, detail="입학 연도를 다시 확인해 주세요.")
        grad = ay + 3
    _apply_profile_fields(db, m, body, first=True)
    if grad is not None:
        m.graduation_year = grad
    if m.school_id != s.id:
        m.joined_at = datetime.utcnow()
    m.school_id = s.id
    m.privacy_ok_at = datetime.utcnow()
    db.commit()
    return me_out(db, m)


@router.patch("/me")
def update_me(request: Request, body: dict = Body(...), db: Session = Depends(get_db),
              m: Member = Depends(current_member)):
    allowed = {"phone", "sms_ok", "email_ok"}
    if m.role == "student":
        allowed |= {"department", "class_name", "company", "start_date", "ai_ok", "companies", "industry", "job_role", "job"}
    elif "companies" in body:
        raise HTTPException(status_code=403, detail=NOT_JOINED_DETAIL)
    _apply_profile_fields(db, m, {k: v for k, v in body.items() if k in allowed}, first=False)
    # 알림 통로(웹 푸시·카카오): 번호를 같이 바꿨으면 바뀐 번호로 확인한다. 카카오인데 번호 없으면 400
    apply_prefs(db, m, {k: body[k] for k in ("push_ok", "kakao_ok") if k in body})
    if "phone" in body and not phone_of(m):       # 번호를 지우면 문자처럼 카카오도 끈다
        p = db.get(NotifyPref, m.id)
        if p is not None and p.kakao_ok:
            p.kakao_ok = False
    # 노동법 AI 동의는 학생만(선생님이 보내면 무시)
    if "labor_ai_ok" in body and m.role == "student":
        set_consent(db, m, bool(body.get("labor_ai_ok")))
    # 자기소개서 AI 동의: 학생만(다른 역할이 보내면 조용히 무시). cover_ai_ok(API 약속)·resume_ai_ok(회의 결정) 둘 다 받는다.
    cover_key = next((k for k in ("cover_ai_ok", "resume_ai_ok") if k in body), None)
    changed = None
    if m.role == "student" and cover_key:
        on = bool(body.get(cover_key))
        if cover_letters.set_ai_consent(db, m, on, policy_date=PRIVACY_DATE):
            changed = on
    db.commit()
    if changed is not None:
        log_access(db, m, "cover_ai.consent" if changed else "cover_ai.consent_revoke", f"member:{m.id}", request)
    return me_out(db, m)


@router.post("/auth/logout-all")
def logout_all(db: Session = Depends(get_db), m: Member = Depends(current_member)):
    m.tokens_after = datetime.utcnow().replace(microsecond=0)
    db.commit()
    return {"ok": True}


@router.post("/me/withdraw")
def withdraw(body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(current_member)):
    """출근해 탈퇴: 출근해에 남긴 것을 바로 지운다. 우동직 계정은 그대로(준비해·기록해도 그대로)."""
    if m.role != "student":
        raise HTTPException(status_code=400, detail="선생님은 학교 담당 선생님 목록에서 빼면 돼요.")
    if (body.get("confirm") or "").strip() != "탈퇴":
        raise HTTPException(status_code=400, detail="확인 칸에 '탈퇴'라고 적어 주세요.")
    from .retention import purge_member
    purge_member(db, m)
    return {"ok": True}


@router.get("/departments")
def departments(db: Session = Depends(get_db), m: Member = Depends(current_member)):
    """학교 학과 목록(우동직). 내 정보 화면의 추천 목록. 연결이 안 되면 [](오류 아님)."""
    joined = m.role == "student" and m.school_id and m.joined_at
    if not (joined or (m.role == "teacher" and m.school_id)):
        raise HTTPException(status_code=403, detail=NOT_JOINED_DETAIL)
    s = db.get(School, m.school_id)
    return {"items": udj.school_departments(s.udj_school_id) if s and s.udj_school_id else []}


@router.get("/policy")
def policy():
    return {"privacy_date": PRIVACY_DATE}
