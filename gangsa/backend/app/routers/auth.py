"""가입·로그인·메일 확인·비밀번호 찾기·관리자 OTP·수신 거부·탈퇴."""
import hmac
from datetime import timedelta
from urllib.parse import quote

import pyotp
from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import config, mailer
from ..badges import badges
from ..db import get_db
from ..models import Instructor, Teacher, TeacherCodeRequest, User
from ..security import (check_pw, clear_session, client_ip, code_hash, current_user, current_user_optional,
                        hash_pw, make_token, new_teacher_code, norm_teacher_code, pw_rule, rate_limit, read_token,
                        set_session)
from ..services import fields_map, is_pro, photo_url, public_settings
from ..storage import delete_file
from ..util import EMAIL_RE, LEVELS, REGIONS, TRACKS, bad, clean, ds, dts, email_norm, now

router = APIRouter(prefix="/api", tags=["auth"])
LOCK_MIN = 10


def _email_free(db: Session, email: str):
    if db.scalar(select(func.count()).select_from(User).where(func.lower(User.email) == email)):
        raise HTTPException(409, "이미 가입된 이메일이에요. 로그인해주세요")


def _send_verify(db: Session, u: User) -> str:
    tok = make_token("verify", u.id, u.token_ver, minutes=60 * 48)
    link = f"{config.PUBLIC_BASE_URL}/verify-email?token={tok}"
    mailer.send(db, u.email, "이메일 주소를 확인해주세요",
                f"강사잇다에 가입해주셔서 감사해요.\n아래 링크를 눌러 이메일 주소를 확인하면 로그인할 수 있어요(48시간 안).\n\n{link}",
                kind="verify_email")
    return link


def me_payload(db: Session, u: User) -> dict:
    out = {"id": u.id, "role": u.role, "email": u.email, "emailVerified": u.email_verified,
           "unsubscribed": u.unsubscribed}
    if u.role == "teacher" and u.teacher:
        t = u.teacher
        out["teacher"] = {"name": t.name, "school": t.school, "level": t.school_type, "track": t.track,
                          "region": t.region, "phone": t.phone, "jobYears": t.job_years, "verify": t.verify,
                          "method": t.verify_method, "docName": t.doc_name, "rejectReason": t.reject_reason,
                          "evaluator": t.evaluator}
        out["name"] = t.name
    elif u.role == "instructor" and u.instructor:
        p = u.instructor
        out["instructor"] = {"name": p.name, "pro": is_pro(p), "proUntil": ds(p.pro_until),
                             "photo": photo_url(p.photo_file_id)}
        out["name"] = p.name
    elif u.role == "admin":
        out["name"] = u.admin_name or "총괄관리자"
        out["isCeo"] = u.is_ceo
    out["badges"] = badges(db, u)
    if _eta_ready():
        from .eta import eta_badges
        out["badges"].update(eta_badges(db, u))  # t-eta·i-eta: 안 읽은 1:1 대화, a-eta: 에타 신고함
    return out


def _eta_ready() -> bool:
    """에타 표(models.py, s1)가 들어오기 전에도 로그인·탈퇴가 깨지지 않게."""
    from .. import models
    return hasattr(models, "EtaPost")


@router.get("/boot")
def boot(db: Session = Depends(get_db), u: User | None = Depends(current_user_optional)):
    """화면이 처음 뜰 때 한 번: 로그인한 나, 분야 목록, 공개 설정값."""
    fm = fields_map(db)
    return {"me": me_payload(db, u) if u else None,
            "fields": [{"id": f.id, "name": f.name, "tr": f.track, "sort": f.sort} for f in fm.values()],
            "settings": public_settings(db), "regions": REGIONS, "tracks": TRACKS, "levels": LEVELS,
            "devEcho": config.MAIL_DEV_ECHO}


# ---------------- 선생님 가입: 교사인증코드 발급 신청 → 관리자 확인 → 코드 메일 → 코드로 가입(2026-12-06) ----------------
# 교육청 메일 자동 인증(/auth/teacher/send-code)과 재직증명서 업로드는 없앴다.
CODE_DAYS = 7      # 승인 뒤 코드 유효 기간
CODE_TRIES = 5     # 이만큼 틀리면 잠김(관리자가 재발급)


async def _json_body(request: Request) -> dict:
    """가입은 JSON 만 받는다. 예전 multipart(서류 첨부) 요청은 분명한 문구로 거부한다."""
    if "application/json" not in (request.headers.get("content-type") or "").lower():
        bad("교사인증코드로만 가입할 수 있어요. 서류 첨부 가입은 없어졌어요")
    try:
        body = await request.json()
    except ValueError:
        bad("입력값을 확인해주세요")
    if not isinstance(body, dict):
        bad("입력값을 확인해주세요")
    return body


def _existing_user(db: Session, email: str) -> User | None:
    return db.scalars(select(User).where(func.lower(User.email) == email)).first()


def _reusable_teacher(u: User | None) -> bool:
    """예전 서류 인증에서 반려된 선생님 계정은 코드 신청으로 다시 인증받을 수 있다(같은 계정을 이어 쓴다)."""
    return bool(u and not u.deleted and u.role == "teacher" and u.teacher and u.teacher.verify == "rejected")


def email_taken(db: Session, email: str) -> bool:
    u = _existing_user(db, email)
    return bool(u) and not _reusable_teacher(u)


def _active_code_request(db: Session, email: str) -> TeacherCodeRequest | None:
    """심사 대기 중이거나, 승인돼 아직 쓸 수 있는(안 씀·기간 안·잠기지 않음) 신청."""
    for r in db.scalars(select(TeacherCodeRequest).where(TeacherCodeRequest.email == email,
                                                         TeacherCodeRequest.status.in_(["pending", "approved"]))):
        if r.status == "pending":
            return r
        if r.code_expires_at and r.code_expires_at >= now() and r.attempts < CODE_TRIES:
            return r
    return None


def code_request_mail_admins(db: Session, r: TeacherCodeRequest):
    body = (f"새 교사인증코드 발급 신청이 들어왔어요.\n\n"
            f"이름: {r.name}\n학교: {r.school} ({r.school_type} · {r.region})\n이메일: {r.email}\n"
            f"휴대폰: {r.phone or '-'}\n남긴 말: {r.memo or '-'}\n\n"
            f"학교 대표번호 등으로 재직 여부를 확인한 뒤 승인 또는 반려해주세요.\n{config.PUBLIC_BASE_URL}/admin")
    for a in db.scalars(select(User).where(User.role == "admin", User.suspended.is_(False), User.deleted.is_(False),
                                           User.pw_hash != "")):
        mailer.to_user(db, a, f"교사인증코드 발급 신청 · {r.name} ({r.school})", body, "teacher_code_request")


def issue_teacher_code(db: Session, r: TeacherCodeRequest) -> str:
    """새 코드를 만들어 해시만 저장한다(옛 코드는 바로 못 씀). 원문 코드를 돌려주며, 호출한 쪽이 commit 한 뒤 메일을 보낸다."""
    code = new_teacher_code()
    r.code_hash, r.code_expires_at, r.attempts = code_hash(r.email, code), now() + timedelta(days=CODE_DAYS), 0
    r.status = "approved"
    return code


def mail_teacher_code(db: Session, r: TeacherCodeRequest, code: str) -> bool:
    link = f"{config.PUBLIC_BASE_URL}/signup/teacher?email={quote(r.email)}"
    st = mailer.send(db, r.email, "교사인증코드가 발급됐어요",
                     f"{r.name} 선생님, 교사인증코드 발급 신청이 승인됐어요.\n\n교사인증코드: {code}\n\n"
                     f"아래 가입 화면에서 신청하신 이메일({r.email})과 이 코드로 가입해주세요.\n"
                     f"코드는 {CODE_DAYS}일 동안({r.code_expires_at.strftime('%Y-%m-%d')}까지) 한 번만 쓸 수 있고, "
                     f"{CODE_TRIES}번 틀리면 더 쓸 수 없어요.\n\n{link}",
                     kind="teacher_code_issued")
    r.mailed_at = now()
    db.commit()
    return st not in ("skipped", "failed")


def _code_err(msg: str, code: str):
    raise HTTPException(400, f"{msg}|{code}")


def check_teacher_code(db: Session, email: str, code) -> TeacherCodeRequest:
    """코드를 확인한다. 틀리면 attempts 를 올려 commit 하고 400. 맞으면 신청 건을 돌려준다(commit 은 하지 않음).
    승인된 신청이 없는 경우와 코드가 틀린 경우는 같은 invalid 로 답한다(신청 여부를 알려 주지 않으려고)."""
    code = norm_teacher_code(code)
    r = db.scalars(select(TeacherCodeRequest).where(TeacherCodeRequest.email == email,
                                                    TeacherCodeRequest.status.in_(["approved", "used"]))
                   .order_by(TeacherCodeRequest.id.desc())).first()
    if not r or not EMAIL_RE.match(email):
        _code_err(f"인증코드가 맞지 않아요 (1/{CODE_TRIES})", "invalid")
    if r.status == "used":
        _code_err("이미 가입에 쓴 인증코드예요. 로그인해주세요", "used")
    if r.attempts >= CODE_TRIES:
        _code_err(f"인증코드를 {CODE_TRIES}번 틀렸어요. 관리자에게 재발급을 요청해주세요", "locked")
    if not r.code_expires_at or r.code_expires_at < now():
        _code_err("인증코드 유효 기간이 지났어요. 다시 신청해주세요", "expired")
    if not code or not r.code_hash or not hmac.compare_digest(code_hash(email, code), r.code_hash):
        r.attempts += 1
        db.commit()
        _code_err(f"인증코드가 맞지 않아요 ({r.attempts}/{CODE_TRIES})", "invalid")
    return r


@router.post("/auth/teacher/code-request")
def code_request(request: Request, body: dict = Body(...), db: Session = Depends(get_db)):
    """교사인증코드 발급 신청(로그인 없음). 관리자가 확인해 승인하면 코드 메일이 간다."""
    rate_limit(db, f"code-req-ip:{client_ip(request)}", 10, 60, "신청을 너무 많이 했어요. 잠시 뒤에 다시 시도해주세요")
    email = email_norm(body.get("email"))
    name, school = clean(body.get("name"), 50), clean(body.get("school"), 100)
    track, level, region = body.get("track"), body.get("level"), body.get("region")
    if not name or not school or not EMAIL_RE.match(email) or len(email) > 200:
        bad("이름, 학교명, 이메일을 확인해주세요")
    if track not in TRACKS or level not in LEVELS[track]:
        bad("학교급을 확인해주세요")
    if region not in REGIONS:
        bad("지역을 골라주세요")
    if body.get("agreePrivacy") is not True:
        bad("개인정보 수집·이용에 동의해주세요")
    if track == "voc" and "중학교" in school:
        bad("직업계고 선생님 신청이에요. 중학교 선생님은 위에서 '중학교 선생님'을 골라주세요")
    rate_limit(db, f"code-req:{email}", 3, 60 * 24, "같은 이메일로 신청을 너무 많이 했어요. 내일 다시 시도해주세요")
    if email_taken(db, email):
        raise HTTPException(409, "이미 가입된 이메일이에요. 로그인해주세요|registered")
    act = _active_code_request(db, email)
    if act and act.status == "pending":
        raise HTTPException(409, "이미 신청하셨어요. 관리자 확인을 기다려주세요|pending")
    if act:
        raise HTTPException(409, "이미 코드가 발급됐어요. 메일함을 확인해주세요|approved")
    r = TeacherCodeRequest(email=email, name=name, school=school, school_type=level, track=track, region=region,
                           phone=clean(body.get("phone"), 40), memo=clean(body.get("memo"), 300), agreed_at=now())
    db.add(r)
    db.commit()
    code_request_mail_admins(db, r)
    return {"ok": True}


@router.post("/auth/teacher/code-check")
def code_check(request: Request, body: dict = Body(...), db: Session = Depends(get_db)):
    """가입 화면에서 코드를 먼저 확인하고 신청 정보를 보여 준다(코드를 쓰지는 않음)."""
    rate_limit(db, f"code-check-ip:{client_ip(request)}", 20, 60, "너무 많이 시도했어요. 잠시 뒤에 다시 시도해주세요")
    email = email_norm(body.get("email"))
    r = check_teacher_code(db, email, body.get("code"))
    return {"ok": True, "name": r.name, "school": r.school, "track": r.track, "level": r.school_type, "region": r.region,
            "expiresAt": dts(r.code_expires_at)}


@router.post("/auth/signup/teacher")
def signup_teacher(request: Request, response: Response, body: dict = Depends(_json_body), db: Session = Depends(get_db)):
    """교사인증코드로만 가입한다. 이름·학교·학교급·지역은 신청 건에서 가져온다(가입 화면에서 못 바꿈)."""
    rate_limit(db, f"signup:{client_ip(request)}", 10, 60)
    if body.get("method") not in (None, "", "code"):
        bad("교사인증코드로만 가입할 수 있어요. 교육청 메일·서류 인증은 없어졌어요")
    email = email_norm(body.get("email"))
    if body.get("agreeTerms") is not True or body.get("agreePrivacy") is not True:
        bad("이용약관과 개인정보 수집·이용에 동의해주세요")
    password = body.get("password") or ""
    if not isinstance(password, str):
        bad("비밀번호를 확인해주세요")
    pw_rule(password)
    r = check_teacher_code(db, email, body.get("code"))
    old = _existing_user(db, email)
    if old and not _reusable_teacher(old):
        raise HTTPException(409, "이미 가입된 이메일이에요. 로그인해주세요|registered")
    try:
        jy = max(0, min(45, int(body.get("jobYears") or 0)))
    except (TypeError, ValueError):
        bad("교직 경력을 확인해주세요")
    phone = clean(body.get("phone"), 40) or r.phone
    t0 = now()
    if old:  # 예전에 서류 인증이 반려된 계정을 이어 쓴다(같은 메일로 코드를 받았으니 본인)
        u, t = old, old.teacher
        u.pw_hash, u.token_ver = hash_pw(password), u.token_ver + 1
        u.failed_logins, u.locked_until = 0, None
        u.agreed_at, u.agree_marketing = t0, bool(body.get("agreeMarketing"))
    else:
        u = User(role="teacher", email=email, pw_hash=hash_pw(password), agreed_at=t0,
                 agree_marketing=bool(body.get("agreeMarketing")))
        db.add(u)
        db.flush()
        t = Teacher(user_id=u.id)
        db.add(t)
    t.name, t.school, t.school_type, t.track, t.region = r.name, r.school, r.school_type, r.track, r.region
    t.phone, t.job_years = phone, jy
    t.verify, t.verified_at, t.verify_method, t.reject_reason = "approved", t0, "code", ""
    u.email_verified = True
    u.last_login = t0
    r.status, r.user_id, r.used_at = "used", u.id, t0
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "이미 가입된 이메일이에요. 로그인해주세요|registered")
    set_session(response, u)
    return {"ok": True, "verified": True, "me": me_payload(db, u)}


# ---------------- 강사 가입 ----------------
@router.post("/auth/signup/instructor")
def signup_instructor(request: Request, body: dict = Body(...), db: Session = Depends(get_db)):
    rate_limit(db, f"signup:{client_ip(request)}", 10, 60)
    email = email_norm(body.get("email"))
    name = clean(body.get("name"), 50)
    if not name or not EMAIL_RE.match(email):
        bad("이름과 이메일을 확인해주세요")
    if not body.get("agreeTerms") or not body.get("agreePrivacy"):
        bad("이용약관과 개인정보 수집·이용에 동의해주세요")
    pw_rule(body.get("password") or "")
    _email_free(db, email)
    u = User(role="instructor", email=email, pw_hash=hash_pw(body["password"]), agreed_at=now(),
             agree_marketing=bool(body.get("agreeMarketing")))
    db.add(u)
    db.flush()
    db.add(Instructor(user_id=u.id, name=name, contact_email=email, phone=clean(body.get("phone"), 40),
                      careers=[""] * 10, regions=[], alert={"on": True, "fields": []}))
    db.commit()
    link = _send_verify(db, u)
    out = {"ok": True, "needEmail": True}
    if config.MAIL_DEV_ECHO and not config.SMTP_HOST:
        out["devLink"] = link
    return out


@router.post("/auth/verify-email")
def verify_email(response: Response, body: dict = Body(...), db: Session = Depends(get_db)):
    data = read_token(body.get("token"), "verify")
    u = db.get(User, data["u"])
    if not u or u.deleted:
        bad("계정을 찾을 수 없어요")
    u.email_verified = True
    db.commit()
    set_session(response, u)
    return {"ok": True, "role": u.role}


@router.post("/auth/resend-verify")
def resend_verify(request: Request, body: dict = Body(...), db: Session = Depends(get_db)):
    email = email_norm(body.get("email"))
    rate_limit(db, f"resend:{email}", 3, 60, "확인 메일을 너무 많이 요청했어요. 1시간 뒤에 다시 시도해주세요")
    u = db.scalars(select(User).where(func.lower(User.email) == email)).first()
    out = {"ok": True}
    if u and not u.email_verified and not u.deleted:
        link = _send_verify(db, u)
        if config.MAIL_DEV_ECHO and not config.SMTP_HOST:
            out["devLink"] = link
    return out


# ---------------- 로그인 ----------------
def _login_check(db: Session, u: User | None, pw: str):
    if u and u.locked_until and u.locked_until > now():
        left = int((u.locked_until - now()).total_seconds() // 60) + 1
        raise HTTPException(423, f"비밀번호를 5번 틀려서 잠겼어요. {left}분 뒤에 다시 시도해주세요")
    if not u or u.deleted or not check_pw(pw or "", u.pw_hash):
        if u and not u.deleted:
            u.failed_logins += 1
            if u.failed_logins >= 5:
                u.locked_until, u.failed_logins = now() + timedelta(minutes=LOCK_MIN), 0
            db.commit()
        raise HTTPException(401, "이메일 또는 비밀번호가 맞지 않아요")
    if u.suspended:
        raise HTTPException(403, "이용이 정지된 계정이에요. 관리자에게 문의해주세요")


@router.post("/auth/login")
def login(request: Request, response: Response, body: dict = Body(...), db: Session = Depends(get_db)):
    rate_limit(db, f"login-ip:{client_ip(request)}", 30, 10, "로그인 시도가 너무 많아요. 10분 뒤에 다시 시도해주세요")
    role = body.get("role")
    email = email_norm(body.get("email"))
    u = db.scalars(select(User).where(func.lower(User.email) == email)).first()
    if u and u.role != role and u.role != "admin" and check_pw(body.get("password") or "", u.pw_hash):
        other = "강사" if u.role == "instructor" else "선생님"
        raise HTTPException(409, f"이 이메일은 {other} 계정이에요. {other} 로그인으로 이동해주세요|{u.role}")
    if u and u.role == "admin":
        u = None  # 관리자는 관리자 로그인에서만
    _login_check(db, u, body.get("password"))
    if not u.email_verified:
        raise HTTPException(403, "메일함에서 이메일 주소 확인 링크를 먼저 눌러주세요|need_email")
    u.failed_logins, u.locked_until, u.last_login = 0, None, now()
    db.commit()
    set_session(response, u, keep=bool(body.get("keep", True)))
    return {"ok": True, "me": me_payload(db, u)}


@router.post("/auth/admin-login")
def admin_login(request: Request, response: Response, body: dict = Body(...), db: Session = Depends(get_db)):
    rate_limit(db, f"admin-ip:{client_ip(request)}", 20, 10, "로그인 시도가 너무 많아요. 10분 뒤에 다시 시도해주세요")
    email = email_norm(body.get("email"))
    u = db.scalars(select(User).where(func.lower(User.email) == email, User.role == "admin")).first()
    _login_check(db, u, body.get("password"))
    if not u.otp_secret or not pyotp.TOTP(u.otp_secret).verify(str(body.get("otp") or "").strip(), valid_window=1):
        u.failed_logins += 1
        if u.failed_logins >= 5:
            u.locked_until, u.failed_logins = now() + timedelta(minutes=LOCK_MIN), 0
        db.commit()
        raise HTTPException(401, "2단계 인증 코드가 맞지 않아요")
    u.failed_logins, u.locked_until, u.last_login = 0, None, now()
    db.commit()
    set_session(response, u, keep=False)
    return {"ok": True, "me": me_payload(db, u)}


@router.post("/auth/logout")
def logout(response: Response):
    clear_session(response)
    return {"ok": True}


# ---------------- 비밀번호 찾기 ----------------
@router.post("/auth/forgot")
def forgot(request: Request, body: dict = Body(...), db: Session = Depends(get_db)):
    email = email_norm(body.get("email"))
    rate_limit(db, f"forgot:{email}", 3, 60, "재설정 메일을 너무 많이 요청했어요. 1시간 뒤에 다시 시도해주세요")
    rate_limit(db, f"forgot-ip:{client_ip(request)}", 10, 60)
    u = db.scalars(select(User).where(func.lower(User.email) == email)).first()
    out = {"ok": True}  # 가입 여부는 알려 주지 않는다
    if u and not u.deleted and u.role != "admin":
        tok = make_token("reset", u.id, u.token_ver, minutes=60)
        link = f"{config.PUBLIC_BASE_URL}/reset?token={tok}"
        mailer.send(db, u.email, "비밀번호 재설정", f"아래 링크에서 새 비밀번호를 정해주세요(1시간 안).\n\n{link}\n\n"
                    "요청하지 않으셨다면 이 메일은 무시하셔도 돼요.", kind="reset_pw")
        if config.MAIL_DEV_ECHO and not config.SMTP_HOST:
            out["devLink"] = link
    return out


@router.post("/auth/reset")
def reset(body: dict = Body(...), db: Session = Depends(get_db)):
    data = read_token(body.get("token"), "reset")
    u = db.get(User, data["u"])
    if not u or u.token_ver != data.get("v"):
        bad("이미 쓴 링크예요. 다시 요청해주세요")
    pw_rule(body.get("password") or "")
    u.pw_hash, u.token_ver, u.email_verified = hash_pw(body["password"]), u.token_ver + 1, True
    u.failed_logins, u.locked_until = 0, None
    db.commit()
    return {"ok": True, "role": u.role}


@router.post("/me/password")
def change_pw(response: Response, body: dict = Body(...), u: User = Depends(current_user), db: Session = Depends(get_db)):
    if not check_pw(body.get("old") or "", u.pw_hash):
        bad("지금 비밀번호가 맞지 않아요")
    pw_rule(body.get("new") or "")
    u.pw_hash, u.token_ver = hash_pw(body["new"]), u.token_ver + 1
    db.commit()
    set_session(response, u)
    return {"ok": True}


# ---------------- 수신 거부 ----------------
@router.post("/auth/unsubscribe")
def unsubscribe(body: dict = Body(...), db: Session = Depends(get_db)):
    data = read_token(body.get("token"), "unsub")
    u = db.get(User, data["u"])
    if u:
        u.unsubscribed = not body.get("resubscribe")
        db.commit()
    return {"ok": True, "unsubscribed": bool(u and u.unsubscribed)}


@router.post("/me/mail")
def my_mail(body: dict = Body(...), u: User = Depends(current_user), db: Session = Depends(get_db)):
    u.unsubscribed = not bool(body.get("on"))
    db.commit()
    return {"ok": True}


# ---------------- 관리자 초대 받기 ----------------
@router.get("/auth/admin-invite")
def invite_info(token: str, db: Session = Depends(get_db)):
    data = read_token(token, "invite")
    u = db.get(User, data["u"])
    if not u or u.role != "admin" or u.pw_hash or u.token_ver != data.get("v", 0):
        bad("이미 쓴 초대 링크예요")
    uri = pyotp.TOTP(u.otp_secret).provisioning_uri(name=u.email, issuer_name="강사잇다 관리자")
    return {"email": u.email, "name": u.admin_name, "otpUri": uri, "otpSecret": u.otp_secret}


@router.post("/auth/admin-invite")
def invite_accept(body: dict = Body(...), db: Session = Depends(get_db)):
    data = read_token(body.get("token"), "invite")
    u = db.get(User, data["u"])
    if not u or u.role != "admin" or u.pw_hash or u.token_ver != data.get("v", 0):
        bad("이미 쓴 초대 링크예요")
    pw_rule(body.get("password") or "")
    if not pyotp.TOTP(u.otp_secret).verify(str(body.get("otp") or "").strip(), valid_window=1):
        bad("인증 앱의 6자리 코드가 맞지 않아요")
    u.pw_hash, u.email_verified = hash_pw(body["password"]), True
    db.commit()
    return {"ok": True}


# ---------------- 탈퇴 ----------------
@router.post("/me/withdraw")
def withdraw(response: Response, body: dict = Body(...), u: User = Depends(current_user), db: Session = Depends(get_db)):
    """개인정보는 지우고, 후기·글은 '탈퇴한 회원'으로 남긴다(명세서 9장)."""
    if u.role == "admin":
        bad("관리자는 다른 관리자가 계정을 정리해요")
    if not check_pw(body.get("password") or "", u.pw_hash):
        bad("비밀번호가 맞지 않아요")
    anonymize(db, u)
    db.commit()
    clear_session(response)
    return {"ok": True}


def anonymize(db: Session, u: User):
    from ..models import InstructorPlan, InstructorVideo, Slot
    old_email = email_norm(u.email)
    # 교사인증코드 신청서의 개인정보도 함께 지운다(처리 상태·날짜만 남김)
    for r in db.scalars(select(TeacherCodeRequest).where((TeacherCodeRequest.user_id == u.id)
                                                         | (TeacherCodeRequest.email == old_email))):
        r.email, r.name, r.phone, r.memo, r.code_hash = f"deleted-{u.id}@deleted.invalid", "탈퇴한 회원", "", "", ""
        if r.status in ("pending", "approved"):
            r.status = "rejected"
            r.reject_reason = "탈퇴"
    u.email = f"deleted-{u.id}@deleted.invalid"
    u.pw_hash, u.deleted, u.token_ver, u.unsubscribed = "", True, u.token_ver + 1, True
    if _eta_ready():
        from .eta import on_withdraw
        on_withdraw(db, u)  # 에타 글은 '탈퇴한 회원'으로 남기고, 공개 정보·공감·차단 지움, 대화방 닫음
    if u.teacher:
        t = u.teacher
        delete_file(db, t.doc_file_id)
        t.doc_file_id = None
        t.name, t.phone, t.doc_name, t.evaluator = "탈퇴한 회원", "", "", False
    if u.instructor:
        p = u.instructor
        delete_file(db, p.photo_file_id)
        p.photo_file_id = None
        p.name, p.phone, p.contact_email, p.appeal, p.strengths, p.careers = "탈퇴한 회원", "", "", "", "", []
        p.pro_until = None
        for row in db.scalars(select(InstructorPlan).where(InstructorPlan.instructor_id == p.user_id)):
            delete_file(db, row.file_id)
            db.delete(row)
        for row in db.scalars(select(InstructorVideo).where(InstructorVideo.instructor_id == p.user_id)):
            db.delete(row)
        for row in db.scalars(select(Slot).where(Slot.instructor_id == p.user_id)):
            db.delete(row)
        p.fields.clear()
