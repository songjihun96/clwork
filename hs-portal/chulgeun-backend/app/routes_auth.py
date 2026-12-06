"""로그인·내 정보·학생 첫 등록.

학생·선생님은 우동직(우리동네 직업계고) 계정으로, 상담 강사는 강사잇다 계정으로 들어온다.
누가 무엇인지는 로그인할 때마다 다시 정한다.
  · 운영자: 우동직 관리자이거나 CHULGEUN_SUPER_EMAILS 에 있는 이메일
  · 담당 교사: 그 이메일이 어느 학교의 담당 교사 목록(StaffInvite)에 있음 — 목록에서 빠지면 다음 로그인부터 못 본다
  · 학생: 나머지 우동직 학생 계정. 학교 코드를 넣어야 학교 기능이 열린다
  · 우동직 선생님·학교 계정인데 목록에 없으면 'none'(안내만 보임)
"""

import os
from datetime import date, datetime

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

from . import crypto, gangsa, ratelimit, settings_flags, udj
from .auth import counselor_token, current_counselor, current_member, member_token
from .board import adopt_counts, badge
from .common import (company_of, fmt_phone, need_text, norm_phone, phone_of, school_open, today_kst, week_no)
from .database import get_db
from .models import Counselor, Member, NotifyPref, School, StaffInvite
from .routes_labor import consent_ok, set_consent
from .routes_notify import apply_prefs, prefs_out

router = APIRouter(prefix="/api", tags=["auth"])

LIMIT_LOGIN_FAIL = (5, 300)
LIMIT_LOGIN_FAIL_IP = (100, 3600)
LIMIT_CODE = (30, 600)
PRIVACY_DATE = "2026-12-03"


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
    db.commit()
    db.refresh(m)
    return m


def me_out(db: Session, m: Member) -> dict:
    s = db.get(School, m.school_id) if m.school_id else None
    phone = phone_of(m)
    return {
        "kind": "member", "id": m.id, "role": m.role, "name": m.name, "email": m.email,
        "school": ({"id": s.id, "name": s.name, "open": school_open(s),
                    "period_end": s.period_end.isoformat() if s.period_end else None} if s else None),
        "class_name": m.class_name or "", "company": company_of(m),
        "start_date": m.start_date.isoformat() if m.start_date else None, "week_no": week_no(m),
        "phone": fmt_phone(phone), "sms_ok": bool(m.sms_ok), "email_ok": bool(m.email_ok),
        "ai_ok": bool(m.ai_ok), "joined": bool(m.school_id and m.joined_at) if m.role == "student" else True,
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


def _apply_profile_fields(m: Member, body: dict, first: bool) -> None:
    if "class_name" in body or first:
        m.class_name = need_text(body.get("class_name"), "반", 20, required=False)
    if "company" in body or first:
        comp = need_text(body.get("company"), "회사명", 80, required=first)
        m.company_enc = crypto.encrypt(comp) if comp else ""
    if "start_date" in body or first:
        raw = body.get("start_date")
        if raw:
            try:
                d = date.fromisoformat(str(raw))
            except ValueError:
                raise HTTPException(status_code=400, detail="현장실습 시작일을 다시 확인해 주세요.")
            if d > today_kst().replace(year=today_kst().year + 1):
                raise HTTPException(status_code=400, detail="현장실습 시작일을 다시 확인해 주세요.")
            m.start_date = d
        else:
            m.start_date = None
    if "phone" in body:
        p = norm_phone(body.get("phone") or "")
        m.phone_enc = crypto.encrypt(p) if p else ""
        if not p:
            m.sms_ok = False
    if "sms_ok" in body:
        if body.get("sms_ok") and not phone_of(m):
            raise HTTPException(status_code=400, detail="문자를 받으려면 휴대폰 번호를 넣어 주세요.")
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
    """학생 첫 등록: 학교 코드 + 회사명 + 반·현장실습 시작일 + 알림·AI 동의."""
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
    _apply_profile_fields(m, body, first=True)
    if m.school_id != s.id:
        m.joined_at = datetime.utcnow()
    m.school_id = s.id
    m.privacy_ok_at = datetime.utcnow()
    db.commit()
    return me_out(db, m)


@router.patch("/me")
def update_me(body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(current_member)):
    allowed = {"phone", "sms_ok", "email_ok"}
    if m.role == "student":
        allowed |= {"class_name", "company", "start_date", "ai_ok"}
    _apply_profile_fields(m, {k: v for k, v in body.items() if k in allowed}, first=False)
    # 알림 통로(웹 푸시·카카오): 번호를 같이 바꿨으면 바뀐 번호로 확인한다. 카카오인데 번호 없으면 400
    apply_prefs(db, m, {k: body[k] for k in ("push_ok", "kakao_ok") if k in body})
    if "phone" in body and not phone_of(m):       # 번호를 지우면 문자처럼 카카오도 끈다
        p = db.get(NotifyPref, m.id)
        if p is not None and p.kakao_ok:
            p.kakao_ok = False
    # 노동법 AI 동의는 학생만(선생님이 보내면 무시)
    if "labor_ai_ok" in body and m.role == "student":
        set_consent(db, m, bool(body.get("labor_ai_ok")))
    db.commit()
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


@router.get("/policy")
def policy():
    return {"privacy_date": PRIVACY_DATE}
