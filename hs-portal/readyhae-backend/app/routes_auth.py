"""가입·로그인·내 정보.

계정은 UDJ(우리동네 직업계고) 계정이다. 그래서
  · 새로 가입한 학생은 같은 이메일·비밀번호로 우리동네 직업계고와 기록해에도 로그인할 수 있고,
  · 이미 우리동네 직업계고·기록해 계정이 있는 학생은 그 계정에 가입 코드만 붙이면 된다.
준비해 회원(Member)은 '이 UDJ 계정이 준비해에서 어느 학교의 누구인가'만 기록한다.
"""

import os
import secrets
from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from . import mailer, ratelimit, udj
from .auth import create_access_token, current_member, revoke_tokens
from .common import current_school_year, entry_year_of, ensure_school_open, need_email, need_phone, need_text, norm_phone, school_open
from .crypto import lookup_hash, token_hash
from .database import get_db
from .licensing import board_open, member_features, tier_of
from . import dormant
from .teacher_sync import NOT_REGISTERED as TEACHER_NOT_REGISTERED, adopt_udj_teacher, udj_teacher_school
from .models import (
    ConsultRequest, DormantMember, JoinCode, Major, MailLog, Member, PasswordToken, PhoneProof, Plan, PlanEvent,
    PushDevice, Question, School, SchoolEventDone, StudyProgress, WatchRecord,
)

router = APIRouter(prefix="/api", tags=["auth"])

INVITE_TTL = timedelta(days=7)
RESET_TTL = timedelta(minutes=30)
RESET_MAX_ATTEMPTS = 5

# 횟수 제한(2026-11-18). (횟수, 초)
# IP 별 한도는 한 반(30명 안팎)이 학교 와이파이 하나(같은 IP)로 한꺼번에 가입·로그인해도 걸리지 않게 넉넉히 둔다.
# 비밀번호·인증코드 맞히기는 계정별 한도(아래 RESET_*, UDJ 의 이메일별 로그인 제한)가 막는다.
LIMIT_CODE_CHECK = (150, 600)      # 가입 코드 확인: IP 당 10분 150번(입력하며 여러 번 확인함)
LIMIT_CONNECT = (20, 3600)         # 학교 연결 시도: 회원당 1시간 20번
LIMIT_PHONE_SEND = (60, 3600)      # 인증번호 받기: IP 당 1시간 60번(번호당 제한은 UDJ 가 한다)
LIMIT_PHONE_VERIFY = (150, 3600)   # 인증번호 확인: IP 당 1시간 150번
LIMIT_JOIN = (80, 3600)            # 가입 시도: IP 당 1시간 80번
LIMIT_LOGIN_FAIL = (5, 300)        # 로그인 실패: IP+이메일 5분 5번
LIMIT_LOGIN_FAIL_IP = (100, 3600)  # 로그인 실패: IP 당 1시간 100번(여러 이메일 돌려 보기)
LIMIT_FORGOT_IP = (40, 3600)       # 비밀번호 찾기 요청: IP 당 1시간 40번
RESET_SEND_LIMIT = 5               # 비밀번호 찾기 코드: 계정당 1시간 5번
RESET_FAIL_LIMIT = 10              # 틀린 코드: 계정당 1시간 10번(코드를 새로 받아도 합쳐 센다)
PHONE_PROOF_TTL = timedelta(minutes=10)
CHILD_AGE_LIMIT = 14               # 개인정보 보호법 제22조의2. UDJ 와 같은 값


def super_emails() -> set:
    raw = (os.getenv("READYHAE_SUPER_EMAILS", "") or "").split("#", 1)[0]
    return {e.strip().lower() for e in raw.split(",") if e.strip()}


def is_super_profile(profile: dict) -> bool:
    return profile.get("role") == "admin" or (profile.get("email") or "").lower() in super_emails()


def me_out(db: Session, m: Member) -> dict:
    school = db.get(School, m.school_id) if m.school_id else None
    major = db.get(Major, m.major_id) if m.major_id else None
    scope = db.get(Major, m.scope_major_id) if m.scope_major_id else None
    return {
        "id": m.id, "name": m.name, "email": m.email, "phone": m.phone, "role": m.role,
        "is_chief": bool(m.is_chief), "dept": m.dept or "",
        "school": ({"id": school.id, "name": school.name, "open": school_open(school),
                    "period_start": school.period_start.isoformat() if school.period_start else None,
                    "period_end": school.period_end.isoformat() if school.period_end else None}
                   if school else None),
        "major": {"id": major.id, "name": major.name, "content_key": major.content_key or ""} if major else None,
        "scope_major": {"id": scope.id, "name": scope.name} if scope else None,
        "notify_consent": bool(m.notify_consent),
        # 학생이 학교 가입 코드를 등록했는지(안 했으면 학교 기능 대신 '학교 연결' 안내를 보여 준다)
        "connected": bool(m.school_id),
        "entry_year": entry_year_of(db, m) if m.role == "student" else None,
        # 회원 등급(무료 / 이용권 결제 완료)과 지금 열려 있는 기능. 화면이 잠금 표시에 쓴다(막는 것은 서버).
        "tier": tier_of(db, m) if m.role == "student" else None,
        "features": member_features(db, m),
        # 우리 기수 게시판이 공개됐는지(공개 전이면 학생·선생님 메뉴에서 뺀다, 2026-11-23)
        "board_open": board_open(db, m),
    }


def token_out(db: Session, m: Member) -> dict:
    # 휴면 회원이 다시 로그인하면 바로 깨운다(이름·연락처는 떼어 둔 곳에서 되돌림, 2026-11-30)
    dormant.wake(db, m)
    m.last_login_at = datetime.utcnow()
    db.commit()
    return {"access_token": create_access_token(m), "user": me_out(db, m)}


# ── 가입 코드 ─────────────────────────────────────────────────

def valid_code(db: Session, code: str) -> JoinCode:
    code = (code or "").strip().upper()
    jc = db.query(JoinCode).filter(JoinCode.code == code).first()
    if not jc:
        raise HTTPException(status_code=400, detail="학교 코드를 찾을 수 없습니다. 학교에서 받은 코드를 다시 확인해주세요.")
    if not jc.active:
        if not jc.is_school:
            # 2026-11-24 학교 코드 하나로 통합하면서 예전 학과별·학년별 코드는 모두 막았다
            raise HTTPException(status_code=400, detail="예전 가입 코드라 더는 쓸 수 없어요. 학교에서 받은 학교 코드를 넣어 주세요.")
        raise HTTPException(status_code=400, detail="사용이 중지된 학교 코드입니다. 학교에 문의해주세요.")
    if jc.expires_on and date.today() > jc.expires_on:
        raise HTTPException(status_code=400, detail="가입 기한이 지난 코드입니다. 학교에 문의해주세요.")
    school = db.get(School, jc.school_id)
    if not school_open(school):
        raise HTTPException(status_code=400, detail="이 학교의 준비해 이용 기간이 끝났습니다.")
    return jc


@router.get("/join/code/{code}")
def check_code(code: str, request: Request, db: Session = Depends(get_db)):
    ratelimit.hit(db, "code_check", ratelimit.client_ip(request), *LIMIT_CODE_CHECK)
    jc = valid_code(db, code)
    school = db.get(School, jc.school_id)
    majors = db.query(Major).filter(Major.school_id == school.id).order_by(Major.order, Major.id).all()
    return {
        "code": jc.code, "school": school.name,
        "major_id": jc.major_id,   # 학교 코드는 늘 None(학생이 학과를 고른다)
        "majors": [{"id": x.id, "name": x.name} for x in majors],
        # 학생이 고르는 학년(2026-11-24). 0 = 예비 신입생(합격생). 반은 받지 않는다(사용자 결정).
        "grades": [{"value": g, "label": GRADE_LABELS[g]} for g in (0, 1, 2, 3)],
    }


GRADE_LABELS = {0: "예비 신입생 (합격생)", 1: "1학년", 2: "2학년", 3: "3학년"}


def _grade(raw: Optional[int]) -> Optional[int]:
    if raw is None:
        return None      # 예전 앱(1.0.1)은 학년을 보내지 않는다 → 예비 신입생처럼
    if raw not in (0, 1, 2, 3):
        raise HTTPException(status_code=400, detail="학년을 다시 골라 주세요.")
    return raw


class JoinIn(BaseModel):
    code: str = ""               # 학교 가입 코드. 비워 두면 학교 연결 없이 가입하고 나중에 등록한다
    name: str = ""
    phone: str
    email: str
    password: str
    major_id: Optional[int] = None
    grade: Optional[int] = None  # 0 = 예비 신입생, 1~3 = 재학생(2026-11-24). 비우면 예비 신입생
    notify_consent: bool = False
    privacy_consent: bool = False
    terms_consent: bool = False
    existing: bool = False       # 이미 우리동네 직업계고·기록해 계정이 있음
    phone_token: str = ""        # 새 계정이면 필수: /auth/phone/verify 로 받은 휴대폰 인증 토큰
    birth_date: str = ""         # 새 계정이면 필수(YYYY-MM-DD). 만 14세 미만은 보호자 동의가 필요하다
    guardian_email: str = ""     # 만 14세 미만이면 필수


def _check_school(db: Session, code: str, major_id: Optional[int]):
    """가입 코드와 학과가 맞는지. (JoinCode, Major)"""
    jc = valid_code(db, code)
    major = db.get(Major, major_id) if major_id else None
    if not major and jc.major_id:
        major = db.get(Major, jc.major_id)
    if not major or major.school_id != jc.school_id:
        raise HTTPException(status_code=400, detail="학과를 선택해주세요.")
    if jc.major_id and jc.major_id != major.id:
        raise HTTPException(status_code=400, detail="이 가입 코드는 정해진 학과로만 가입할 수 있습니다.")
    return jc, major


def _check_consent(p) -> None:
    if not p.notify_consent:
        raise HTTPException(status_code=400, detail="알림 받기에 동의해야 해요.")
    if not p.privacy_consent:
        raise HTTPException(status_code=400, detail="개인정보 수집·이용에 동의해야 해요.")


def _same_person(db: Session, school_id: int, name: str, phone: str, except_id: int = 0) -> bool:
    """같은 학교에 같은 이름·연락처로 가입한 학생이 있는지(연락처는 암호화돼 있어 하나씩 푼다)."""
    for s in db.query(Member).filter(Member.school_id == school_id, Member.role == "student",
                                     Member.name == name, Member.id != except_id).all():
        if norm_phone(s.phone) == phone:
            return True
    return False


def attach_school(db: Session, m: Member, jc: JoinCode, major: Major, phone: str,
                  grade: Optional[int] = None) -> None:
    if _same_person(db, jc.school_id, m.name, phone, m.id):
        raise HTTPException(status_code=400, detail="같은 이름·연락처로 이미 이 학교에 가입한 학생이 있습니다. 그 계정으로 로그인해주세요.")
    school = db.get(School, jc.school_id)
    if school.plan == "per_student" and school.seats:
        used = db.query(Member).filter(Member.school_id == school.id, Member.role == "student").count()
        if used >= school.seats:
            raise HTTPException(status_code=400, detail=f"학교 이용권 인원({school.seats}명)이 다 찼어요. 학교 선생님께 문의해 주세요.")
    m.school_id, m.major_id, m.join_code = jc.school_id, major.id, jc.code
    # 입학 연도를 학생마다 박아 둔다(학교 이용권을 연장해도 학년이 바뀌지 않게).
    # 학생이 고른 학년(재학생이면 그 학년), 예전 재학생용 코드면 그 학년,
    # 예비 신입생이면 3~8월은 올해 입학, 9~2월은 다음 3월 입학으로 본다.
    if grade:
        m.entry_year = current_school_year() - grade + 1
    elif jc.entry_year:
        m.entry_year = jc.entry_year
    else:
        today = date.today()
        cur = current_school_year(today)
        m.entry_year = cur if 3 <= today.month <= 8 else cur + 1
    m.phone = phone
    m.notify_consent = True
    m.privacy_consent_at = datetime.utcnow()


# ── 가입 휴대폰 인증(2026-11-18) ─────────────────────────────
# 우리동네 직업계고 웹 가입과 같은 문자 인증. 실제 발송·확인은 UDJ 가 하고, 여기는 창구다.

class PhoneSendIn(BaseModel):
    phone: str
    email: str = ""      # UDJ 가 문자 대신 메일로 보내도록 설정돼 있을 때 받을 주소


class PhoneVerifyIn(BaseModel):
    phone: str
    code: str


_client_ip = ratelimit.client_ip


@router.post("/auth/phone/send")
def phone_send(p: PhoneSendIn, request: Request, db: Session = Depends(get_db)):
    phone = need_phone(p.phone)
    email = (p.email or "").strip()
    if email:
        need_email(email)
    ratelimit.hit(db, "phone_send", _client_ip(request), *LIMIT_PHONE_SEND,
                  detail="인증번호를 너무 많이 요청했습니다. 잠시 후 다시 시도해주세요.")
    r = udj.phone_send_code(phone, email, _client_ip(request))
    return {"ok": True, "sent": r.get("sent", True), "channel": r.get("channel", "sms"),
            "sent_to": r.get("sent_to", ""), "ttl_min": r.get("ttl_min", 5)}


@router.post("/auth/phone/verify")
def phone_verify(p: PhoneVerifyIn, request: Request, db: Session = Depends(get_db)):
    phone = need_phone(p.phone)
    code = (p.code or "").strip()
    if not (len(code) == 6 and code.isdigit()):
        raise HTTPException(status_code=400, detail="인증번호 6자리를 입력해주세요.")
    ratelimit.hit(db, "phone_verify", _client_ip(request), *LIMIT_PHONE_VERIFY)
    r = udj.phone_verify_code(phone, code)
    token = r.get("verification_token", "")
    if token:
        # 학교 연결·연락처 변경처럼 준비해 안에서 끝나는 일에 쓰려고 '이 번호를 인증했다'를 남긴다
        db.add(PhoneProof(token_hash=token_hash(token), phone=phone,
                          expires_at=datetime.utcnow() + PHONE_PROOF_TTL))
        db.query(PhoneProof).filter(PhoneProof.expires_at < datetime.utcnow() - timedelta(days=1)).delete(
            synchronize_session=False)
        db.commit()
    return {"ok": True, "phone_token": token, "ttl_min": r.get("ttl_min", 10)}


def use_phone_proof(db: Session, token: str, phone: str) -> None:
    """준비해 창구로 인증한 번호인지 확인하고 한 번 쓴 것으로 표시한다(커밋은 부르는 쪽)."""
    raw = (token or "").strip()
    t = db.query(PhoneProof).filter(PhoneProof.token_hash == token_hash(raw)).first() if raw else None
    if not t or t.used or t.expires_at < datetime.utcnow():
        raise HTTPException(status_code=400, detail="휴대폰 인증을 먼저 해주세요.")
    if norm_phone(t.phone) != phone:
        raise HTTPException(status_code=400, detail="인증한 번호와 입력한 번호가 다릅니다.")
    t.used = True


def korean_age(b: date, today: Optional[date] = None) -> int:
    """만 나이."""
    today = today or date.today()
    return today.year - b.year - ((today.month, today.day) < (b.month, b.day))


def _birth(raw: str) -> date:
    try:
        b = date.fromisoformat((raw or "").strip())
    except ValueError:
        raise HTTPException(status_code=400, detail="생년월일을 입력해주세요.")
    age = korean_age(b)
    if age < 0 or age > 120:
        raise HTTPException(status_code=400, detail="생년월일을 다시 확인해주세요.")
    return b


@router.post("/auth/join")
def join(p: JoinIn, request: Request, db: Session = Depends(get_db)):
    """준비해 가입. 새 우리동네 직업계고 계정을 만든다. 학교 가입 코드는 지금 넣어도 되고 나중에 넣어도 된다.
    (이미 우리동네 직업계고·기록해 계정이 있으면 가입할 필요 없이 로그인하면 된다.)

    만 14세 미만이면 UDJ 가 계정을 잠가 두고 보호자에게 동의 메일을 보낸다. 보호자가 동의하면 로그인할 수 있다."""
    ratelimit.hit(db, "join", _client_ip(request), *LIMIT_JOIN)
    _check_consent(p)
    if not p.terms_consent:
        raise HTTPException(status_code=400, detail="이용약관에 동의해야 가입할 수 있어요.")
    phone = need_phone(p.phone)
    email = need_email(p.email)
    if len(p.password or "") < 8:
        raise HTTPException(status_code=400, detail="비밀번호는 8자 이상이어야 합니다.")
    jc = major = None
    grade = _grade(p.grade)
    if (p.code or "").strip():
        jc, major = _check_school(db, p.code, p.major_id)

    if p.existing:
        profile = udj.login(email, p.password, _client_ip(request))
    else:
        name = need_text(p.name, "이름", 60)
        if len(name) < 2:
            raise HTTPException(status_code=400, detail="이름은 2자 이상 입력해주세요.")
        birth = _birth(p.birth_date)
        guardian = (p.guardian_email or "").strip()
        is_child = korean_age(birth) < CHILD_AGE_LIMIT
        if is_child:
            if not guardian:
                raise HTTPException(status_code=400, detail="만 14세 미만은 보호자 이메일이 필요해요.")
            guardian = need_email(guardian)
            if guardian.lower() == email.lower():
                raise HTTPException(status_code=400, detail="보호자 이메일은 학생 이메일과 달라야 해요.")
        # 휴대폰 인증을 먼저 확인한다. 가입된 이메일인지 알려 주는 답을 인증 없이 받아 갈 수 없게(2026-11-18)
        if not (p.phone_token or "").strip():
            raise HTTPException(status_code=400, detail="휴대폰 인증을 먼저 해주세요.")
        if udj.lookup(email).get("exists"):
            raise HTTPException(
                status_code=409,
                detail="이미 우리동네 직업계고·기록해에 가입된 이메일이에요. 가입할 필요 없이 그 이메일·비밀번호로 로그인하세요.",
            )
        created = udj.create_user({"email": email, "password": p.password, "name": name, "phone": phone,
                                   "phone_verification_token": p.phone_token.strip(),
                                   "birth_date": birth.isoformat(),
                                   "guardian_email": guardian if is_child else ""})
        if created.get("guardian_consent_required"):
            # 보호자 동의 전에는 로그인할 수 없다. 학교 가입 코드는 동의 뒤 로그인해서 '학교 연결'로 넣는다.
            return {"guardian_consent_required": True, "guardian_email": created.get("guardian_email", ""),
                    "message": "만 14세 미만이라 보호자 동의가 필요해요. 보호자 이메일로 동의 요청을 보냈어요. "
                               "보호자가 동의하면 로그인할 수 있어요."}
        profile = created.get("profile") or {}

    m = db.query(Member).filter(Member.udj_user_id == profile["udj_user_id"]).first()
    if m and (m.role != "student" or m.school_id):
        raise HTTPException(status_code=400, detail="이미 준비해에 가입된 계정입니다. 로그인해주세요.")
    if not m:
        m = new_member(profile)
        db.add(m)
        db.flush()
    m.notify_consent = True
    m.privacy_consent_at = datetime.utcnow()
    if not m.phone:
        m.phone = phone
    if jc:
        attach_school(db, m, jc, major, phone, grade)
    db.commit()
    db.refresh(m)
    return token_out(db, m)


class ConnectIn(BaseModel):
    code: str
    major_id: Optional[int] = None
    grade: Optional[int] = None   # 0 = 예비 신입생, 1~3 = 재학생(2026-11-24)
    phone: str = ""
    phone_token: str = ""        # 계정에 인증된 번호가 없을 때만 필요(/auth/phone/verify)
    notify_consent: bool = False
    privacy_consent: bool = False


def verified_phone_of(m: Member) -> str:
    """UDJ 계정에 인증돼 있는 휴대폰 번호(없으면 '')."""
    prof = udj.fetch_profile(m.udj_user_id) or {}
    return norm_phone(prof.get("phone") or "") or ""


@router.post("/me/connect")
def connect_school(p: ConnectIn, db: Session = Depends(get_db), m: Member = Depends(current_member)):
    """학교 가입 코드 등록(가입한 뒤 언제든). 학생이 아직 학교에 연결되지 않았을 때만."""
    if m.role != "student":
        raise HTTPException(status_code=400, detail="학생 계정만 학교 코드를 등록할 수 있어요.")
    if m.school_id:
        raise HTTPException(status_code=400, detail="이미 학교에 연결돼 있어요. 학교를 바꾸려면 학교에 문의해주세요.")
    _check_consent(p)
    ratelimit.hit(db, "connect", str(m.id), *LIMIT_CONNECT)
    jc, major = _check_school(db, p.code, p.major_id)
    grade = _grade(p.grade)
    # 선생님에게 보이는 학생 연락처라 인증된 번호만 쓴다(2026-11-18). 계정에 인증된 번호가 있으면 그 번호,
    # 없으면(예전 계정) 이 자리에서 문자 인증한 번호.
    phone = verified_phone_of(m)
    if not phone:
        phone = need_phone(p.phone)
        use_phone_proof(db, p.phone_token, phone)
    attach_school(db, m, jc, major, phone, grade)
    db.commit()
    db.refresh(m)
    return me_out(db, m)


# ── 로그인 ────────────────────────────────────────────────────

class LoginIn(BaseModel):
    email: str
    password: str


def new_member(profile: dict, role: str = "student") -> Member:
    """UDJ 계정으로 처음 들어온 사람. 학교 연결은 나중에(가입 코드)."""
    return Member(udj_user_id=profile["udj_user_id"], email=profile["email"],
                  email_hash=lookup_hash(profile["email"]),
                  name=profile.get("name") or ("관리자" if role == "super" else "회원"),
                  phone=norm_phone(profile.get("phone") or "") or "", role=role)


def school_account_school(db: Session, profile: dict) -> Optional[School]:
    """UDJ '학교 계정'(role=school, 예: school-446@udjschool.kr)이 가리키는 준비해 학교.

    학교 계정이 아니면 None. 학교 계정인데 그 학교가 준비해에 아직 없으면 로그인을 막는다 —
    학생 회원으로 들어오면 학교 계정이 '연결 전 학생'처럼 보여 헷갈렸다(2026-11-19 신고).
    """
    if profile.get("role") != "school" or not profile.get("school_id"):
        return None
    school = db.query(School).filter(School.udj_school_id == profile["school_id"]).first()
    if not school:
        raise HTTPException(
            status_code=403,
            detail="이 학교는 아직 준비해에 등록되지 않았습니다. 이용 신청을 하시면 등록해 드립니다.")
    return school


def link_school_account(db: Session, m: Member, school: School) -> None:
    """학교 계정을 그 학교의 총괄 관리자로 붙인다(사용자 결정, 2026-11-19).

    학교당 총괄은 1명이라 다른 총괄은 일반 선생님(전체 학과)이 된다. 이미 이 학교 선생님이면
    건드리지 않는다 — 나중에 최종관리자가 총괄을 다른 선생님으로 바꿔도 로그인할 때마다
    되돌리지 않게. 학교 계정은 연락처가 없을 수 있어 총괄 연락처 규칙은 여기서 따지지 않는다.
    """
    if m.role == "super" or (m.role == "teacher" and m.school_id == school.id):
        return
    for o in db.query(Member).filter(Member.school_id == school.id, Member.role == "teacher",
                                     Member.is_chief.is_(True), Member.id != m.id).all():
        o.is_chief = False
        o.scope_major_id = None
    m.role, m.school_id, m.major_id, m.join_code, m.entry_year = "teacher", school.id, None, "", None
    m.is_chief, m.scope_major_id = True, None
    m.dept = m.dept or "학교 계정"
    db.commit()


@router.post("/auth/login")
def login(p: LoginIn, request: Request, db: Session = Depends(get_db)):
    """우리동네 직업계고·기록해 계정이면 따로 가입하지 않아도 바로 들어온다."""
    email = (p.email or "").strip()
    ip = _client_ip(request)
    busy = "로그인 시도가 너무 많습니다. 잠시 후 다시 시도해 주세요."
    ratelimit.check(db, "login_fail", f"{ip}:{email}", *LIMIT_LOGIN_FAIL, detail=busy)
    ratelimit.check(db, "login_fail_ip", ip, *LIMIT_LOGIN_FAIL_IP, detail=busy)
    try:
        profile = udj.login(email, p.password or "", ip)
    except HTTPException as e:
        if e.status_code == 401:
            ratelimit.add(db, "login_fail", f"{ip}:{email}")
            ratelimit.add(db, "login_fail_ip", ip)
        raise
    ratelimit.clear(db, "login_fail", f"{ip}:{email}")
    own_school = None if is_super_profile(profile) else school_account_school(db, profile)
    m = db.query(Member).filter(Member.udj_user_id == profile["udj_user_id"]).first()
    # 우리동네 직업계고·기록해 선생님이면 준비해에서도 그 학교 선생님(2026-12-03). 학교가 준비해에 없고
    # 아직 학교에 연결되지 않은 회원이면 학교 계정처럼 '아직 등록되지 않은 학교'로 안내한다.
    t_school = None if is_super_profile(profile) else udj_teacher_school(db, profile)
    if t_school is False and (not m or (m.role == "student" and not m.school_id)):
        raise HTTPException(status_code=403, detail=TEACHER_NOT_REGISTERED)
    if not m:
        m = new_member(profile, "super" if is_super_profile(profile) else "student")
        db.add(m)
        db.commit()
        db.refresh(m)
    elif m.role == "student" and not m.school_id and is_super_profile(profile):
        m.role = "super"
        db.commit()
    if own_school:
        link_school_account(db, m, own_school)
    elif t_school:
        adopt_udj_teacher(db, m, profile)
    if not m.is_active:
        raise HTTPException(status_code=403, detail="사용이 중지된 계정입니다. 학교에 문의해주세요.")
    # 이름은 UDJ 가 원본이다(다른 서비스에서 바꿨을 수 있다)
    if profile.get("name") and profile["name"] != m.name:
        m.name = profile["name"]
    # 연락처도 UDJ 에 인증된 번호가 원본이다(우리동네 직업계고에서 문자 인증으로 바꿨을 수 있다)
    udj_phone = norm_phone(profile.get("phone") or "")
    if udj_phone and udj_phone != norm_phone(m.phone or ""):
        m.phone = udj_phone
    # 이메일도 UDJ 가 원본이다(우리동네 직업계고에서 가입 이메일을 바꿨을 수 있다).
    # 안 맞추면 준비해 비밀번호 찾기 메일이 옛 주소로 간다.
    new_email = (profile.get("email") or "").strip()
    if new_email and lookup_hash(new_email) != m.email_hash:
        clash = db.query(Member).filter(Member.email_hash == lookup_hash(new_email),
                                        Member.id != m.id).first()
        if not clash:
            m.email, m.email_hash = new_email, lookup_hash(new_email)
    return token_out(db, m)


@router.get("/auth/me")
def me(db: Session = Depends(get_db), m: Member = Depends(current_member)):
    return me_out(db, m)


# ── 비밀번호 설정(선생님 초대)·찾기 ─────────────────────────────

def issue_invite(db: Session, member: Member, school_name: str, existing_account: bool) -> bool:
    """선생님 계정 안내 메일. 새 계정이면 비밀번호 설정 링크를 담는다."""
    site = mailer.site_url()
    if existing_account:
        body = (f"{member.name} 선생님, 안녕하세요.\n\n"
                f"'준비해'에서 {school_name} 학교 관리자 계정이 만들어졌습니다.\n"
                "이미 우리동네 직업계고·기록해에서 쓰시는 이메일이라, 그 비밀번호로 바로 로그인하시면 됩니다.\n\n"
                f"    {site}/login\n\n"
                f"비밀번호가 기억나지 않으면 로그인 화면의 '비밀번호 찾기'를 눌러주세요.\n")
    else:
        raw = secrets.token_urlsafe(32)
        db.query(PasswordToken).filter(PasswordToken.udj_user_id == member.udj_user_id,
                                       PasswordToken.used.is_(False)).update({PasswordToken.used: True})
        db.add(PasswordToken(udj_user_id=member.udj_user_id, purpose="invite", token_hash=token_hash(raw),
                             expires_at=datetime.utcnow() + INVITE_TTL))
        db.commit()
        body = (f"{member.name} 선생님, 안녕하세요.\n\n"
                f"'준비해'에서 {school_name} 학교 관리자 계정이 만들어졌습니다.\n"
                "아래 링크에서 비밀번호를 정하면 바로 로그인할 수 있습니다(7일 안에 열어주세요).\n\n"
                f"    {site}/set-password?token={raw}\n\n"
                "이 계정은 우리동네 직업계고 계정이라, 같은 이메일·비밀번호로 우리동네 직업계고와 기록해에도 로그인됩니다.\n")
    ok, err = mailer.send(member.email, "[준비해] 학교 관리자 계정 안내", body)
    db.add(MailLog(school_id=member.school_id, kind="account", subject="학교 관리자 계정 안내",
                   recipients=1, failed=0 if ok else 1, error=err))
    db.commit()
    return ok


@router.get("/auth/invite/{token}")
def invite_info(token: str, db: Session = Depends(get_db)):
    t = _live_token(db, token, "invite")
    m = db.query(Member).filter(Member.udj_user_id == t.udj_user_id).first()
    return {"name": m.name if m else "", "email": m.email if m else ""}


def _live_token(db: Session, raw: str, purpose: str) -> PasswordToken:
    t = (db.query(PasswordToken)
         .filter(PasswordToken.token_hash == token_hash(raw), PasswordToken.purpose == purpose)
         .first())
    if not t or t.used or t.expires_at < datetime.utcnow():
        raise HTTPException(status_code=400, detail="링크가 만료되었거나 이미 사용되었습니다. 학교 총괄 선생님께 다시 보내 달라고 요청해주세요.")
    return t


class SetPasswordIn(BaseModel):
    new_password: str


@router.post("/auth/invite/{token}")
def invite_set_password(token: str, p: SetPasswordIn, db: Session = Depends(get_db)):
    t = _live_token(db, token, "invite")
    if len(p.new_password or "") < 8:
        raise HTTPException(status_code=400, detail="비밀번호는 8자 이상이어야 합니다.")
    udj.set_password(t.udj_user_id, p.new_password)
    t.used = True
    m = db.query(Member).filter(Member.udj_user_id == t.udj_user_id).first()
    if m:
        revoke_tokens(m)
    db.commit()
    return {"ok": True}


class ForgotIn(BaseModel):
    email: str


def _reset_fails(db: Session, udj_user_id: int) -> int:
    """최근 1시간 동안 틀린 횟수. 코드를 다시 받으면 시도 횟수가 0부터라, 코드마다가 아니라
    계정 단위로 합쳐야 6자리를 끝까지 맞혀 보는 것을 막는다(2026-11-18)."""
    from sqlalchemy import func
    since = datetime.utcnow() - timedelta(hours=1)
    return int(db.query(func.coalesce(func.sum(PasswordToken.attempts), 0))
               .filter(PasswordToken.udj_user_id == udj_user_id, PasswordToken.purpose == "reset",
                       PasswordToken.created_at >= since).scalar() or 0)


@router.post("/auth/forgot")
def forgot(p: ForgotIn, request: Request, db: Session = Depends(get_db)):
    """가입 이메일로 6자리 인증코드를 보낸다. 계정이 있는지 없는지는 알려주지 않는다."""
    generic = {"ok": True, "message": "준비해에 가입된 이메일이라면 인증코드를 보냈습니다. 메일함을 확인해주세요."}
    ratelimit.hit(db, "forgot_ip", _client_ip(request), *LIMIT_FORGOT_IP,
                  detail="요청이 너무 많습니다. 1시간 뒤에 다시 시도해주세요.")
    m = db.query(Member).filter(Member.email_hash == lookup_hash(p.email or "")).first()
    if not m or not m.is_active:
        return generic
    sent = (db.query(PasswordToken)
            .filter(PasswordToken.udj_user_id == m.udj_user_id, PasswordToken.purpose == "reset",
                    PasswordToken.created_at >= datetime.utcnow() - timedelta(hours=1))
            .count())
    if sent >= RESET_SEND_LIMIT:
        return generic   # 더 보내지 않는다(답은 같게 해 계정이 있는지 새지 않게)
    if not mailer.is_ready():
        return {"ok": True, "message": "메일 발송이 아직 설정되지 않았습니다. 학교 선생님께 문의해주세요."}
    code = f"{secrets.randbelow(1_000_000):06d}"
    db.query(PasswordToken).filter(PasswordToken.udj_user_id == m.udj_user_id, PasswordToken.purpose == "reset",
                                   PasswordToken.used.is_(False)).update({PasswordToken.used: True})
    db.add(PasswordToken(udj_user_id=m.udj_user_id, purpose="reset", token_hash=token_hash(f"{m.id}:{code}"),
                         expires_at=datetime.utcnow() + RESET_TTL))
    db.commit()
    ok, err = mailer.send(dormant.contact_email(db, m), "[준비해] 비밀번호 재설정 인증코드",
                          f"{dormant.contact_name(db, m)}님, 비밀번호 재설정 인증코드는 아래와 같습니다.\n\n    {code}\n\n"
                          "30분 안에 입력해주세요. 본인이 요청하지 않았다면 이 메일을 무시하세요.\n"
                          "바꾼 비밀번호는 우리동네 직업계고·기록해 로그인에도 똑같이 적용됩니다.\n")
    db.add(MailLog(school_id=m.school_id, kind="reset", subject="비밀번호 재설정", recipients=1,
                   failed=0 if ok else 1, error=err))
    db.commit()
    return generic


class ResetIn(BaseModel):
    email: str
    code: str
    new_password: str


@router.post("/auth/reset")
def reset(p: ResetIn, db: Session = Depends(get_db)):
    bad = HTTPException(status_code=400, detail="인증코드가 올바르지 않거나 만료되었습니다.")
    m = db.query(Member).filter(Member.email_hash == lookup_hash(p.email or "")).first()
    if not m:
        raise bad
    t = (db.query(PasswordToken)
         .filter(PasswordToken.udj_user_id == m.udj_user_id, PasswordToken.purpose == "reset",
                 PasswordToken.used.is_(False))
         .order_by(PasswordToken.id.desc()).first())
    if not t or t.expires_at < datetime.utcnow():
        raise bad
    if t.attempts >= RESET_MAX_ATTEMPTS:
        t.used = True
        db.commit()
        raise HTTPException(status_code=400, detail="시도 횟수를 넘었습니다. 인증코드를 다시 받아주세요.")
    if _reset_fails(db, m.udj_user_id) >= RESET_FAIL_LIMIT:
        raise HTTPException(status_code=429, detail="틀린 횟수가 너무 많습니다. 1시간 뒤에 다시 시도해주세요.")
    if t.token_hash != token_hash(f"{m.id}:{(p.code or '').strip()}"):
        t.attempts += 1
        db.commit()
        raise bad
    if len(p.new_password or "") < 8:
        raise HTTPException(status_code=400, detail="비밀번호는 8자 이상이어야 합니다.")
    udj.set_password(m.udj_user_id, p.new_password)
    t.used = True
    revoke_tokens(m)   # 다른 기기(혹시 남이 쓰던 로그인 포함)는 모두 로그아웃
    db.commit()
    return {"ok": True, "message": "비밀번호를 바꿨습니다. 새 비밀번호로 로그인해주세요."}


# ── 내 정보 ───────────────────────────────────────────────────

class ProfileIn(BaseModel):
    name: str | None = None
    phone: str | None = None
    phone_token: str = ""        # 연락처를 바꿀 때: 새 번호로 받은 인증 토큰(/auth/phone/verify)
    notify_consent: bool | None = None


@router.patch("/me")
def update_me(p: ProfileIn, db: Session = Depends(get_db), m: Member = Depends(current_member)):
    if p.name is not None:
        name = need_text(p.name, "이름", 60)
        udj.update_user(m.udj_user_id, {"name": name})
        m.name = name
    if p.phone is not None:
        phone = need_phone(p.phone)
        if phone != norm_phone(m.phone or ""):
            # 선생님이 보는 연락처라 문자 인증한 번호만 받는다(2026-11-18)
            use_phone_proof(db, p.phone_token, phone)
            m.phone = phone
    if p.notify_consent is not None:
        if m.role == "student" and not p.notify_consent:
            raise HTTPException(status_code=400, detail="학생은 학교 공지 알림을 꼭 받아야 합니다. 그만 받으려면 준비해 탈퇴를 이용해주세요.")
        m.notify_consent = p.notify_consent
    db.commit()
    return me_out(db, m)


class PasswordIn(BaseModel):
    current_password: str
    new_password: str


@router.post("/me/password")
def change_password(p: PasswordIn, db: Session = Depends(get_db), m: Member = Depends(current_member)):
    """비밀번호를 바꾸면 다른 기기의 로그인은 모두 끊고, 지금 기기에는 새 로그인을 준다(2026-11-18)."""
    udj.change_password(m.udj_user_id, p.current_password, p.new_password)
    revoke_tokens(m)
    db.commit()
    return {"ok": True, "access_token": create_access_token(m)}


@router.post("/me/logout-all")
def logout_all(db: Session = Depends(get_db), m: Member = Depends(current_member)):
    """모든 기기에서 로그아웃(지금 기기 포함). 폰을 잃어버렸을 때 쓴다. 앱 알림도 모두 끊는다."""
    revoke_tokens(m)
    db.query(PushDevice).filter(PushDevice.member_id == m.id).delete(synchronize_session=False)
    db.commit()
    return {"ok": True}


# ── 앱 푸시 알림(2026-11-18) ─────────────────────────────────

class PushTokenIn(BaseModel):
    token: str
    platform: str = ""


@router.post("/me/push-token")
def register_push_token(p: PushTokenIn, db: Session = Depends(get_db), m: Member = Depends(current_member)):
    """앱이 로그인한 뒤 이 폰의 Firebase 토큰을 알려 준다. 같은 폰에서 다른 계정으로 바꿔 로그인하면
    그 폰은 새 계정의 알림만 받는다."""
    token = (p.token or "").strip()
    if not token or len(token) > 512:
        raise HTTPException(status_code=400, detail="알림 토큰이 올바르지 않습니다.")
    platform = p.platform if p.platform in ("ios", "android") else ""
    dev = db.query(PushDevice).filter(PushDevice.token == token).first()
    if dev:
        dev.member_id, dev.platform, dev.updated_at = m.id, platform, datetime.utcnow()
    else:
        db.add(PushDevice(member_id=m.id, token=token, platform=platform))
    db.commit()
    return {"ok": True}


@router.post("/push-token/remove")
def remove_push_token(p: PushTokenIn, db: Session = Depends(get_db)):
    """로그아웃할 때 앱이 부른다. 로그인 기한이 지나 토큰이 만료된 뒤에도 지울 수 있게 로그인을 묻지 않는다
    (Firebase 토큰은 그 폰만 아는 긴 무작위 값이라, 알고 있는 쪽이 곧 그 폰이다)."""
    db.query(PushDevice).filter(PushDevice.token == (p.token or "").strip()).delete(synchronize_session=False)
    db.commit()
    return {"ok": True}


class WithdrawIn(BaseModel):
    password: str


@router.post("/me/withdraw")
def withdraw(p: WithdrawIn, db: Session = Depends(get_db), m: Member = Depends(current_member)):
    """준비해에서만 탈퇴한다. 우리동네 직업계고 계정은 다른 서비스도 쓰므로 그대로 둔다."""
    if m.role != "student":
        raise HTTPException(status_code=400, detail="선생님 계정은 학교 총괄 선생님(또는 최종관리자)이 정리합니다.")
    udj.login(m.email, p.password)   # 본인 확인
    purge_student(db, m)
    return {"ok": True}


@router.post("/me/delete-account")
def delete_account(p: WithdrawIn, db: Session = Depends(get_db), m: Member = Depends(current_member)):
    """우리동네 직업계고 계정까지 완전히 지운다(앱 안에서 계정 삭제, App Store 심사 기준 5.1.1(v)).
    같은 계정으로 쓰던 우리동네 직업계고·기록해에서도 로그인할 수 없게 된다.
    UDJ 계정을 먼저 지우고(비밀번호 확인도 UDJ 가 한다) 성공하면 준비해 자료를 지운다."""
    if m.role != "student":
        raise HTTPException(status_code=400, detail="선생님·관리자 계정은 앱에서 지울 수 없습니다. 학교 총괄 선생님이나 운영사에 요청해주세요.")
    ratelimit.hit(db, "delete_acct", str(m.id), 10, 3600)
    udj.delete_user(m.udj_user_id, p.password or "")
    purge_student(db, m)
    return {"ok": True, "message": "계정을 완전히 지웠습니다."}


def purge_student(db: Session, m: Member) -> None:
    """학생의 준비해 자료를 모두 지운다(탈퇴·이용 기간 끝난 뒤 파기)."""
    from .routes_board import purge_member
    purge_member(db, m.id)   # 기수 게시판 글·댓글·공감·신고·차단·알림(2026-11-22)
    for model in (WatchRecord, StudyProgress, PlanEvent, SchoolEventDone, Question, ConsultRequest):
        db.query(model).filter(model.member_id == m.id).delete(synchronize_session=False)
    db.query(Plan).filter(Plan.member_id == m.id).delete(synchronize_session=False)
    db.query(PushDevice).filter(PushDevice.member_id == m.id).delete(synchronize_session=False)
    db.query(DormantMember).filter(DormantMember.member_id == m.id).delete(synchronize_session=False)
    db.delete(m)
    db.commit()


__all__ = ["router", "issue_invite", "purge_student", "ensure_school_open"]
