"""가입·로그인·메일 확인·비밀번호 찾기·관리자 OTP·수신 거부·탈퇴."""
from datetime import timedelta

import pyotp
from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Request, Response, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import config, mailer
from ..badges import badges
from ..db import get_db
from ..models import Instructor, Teacher, User, VerifyCode
from ..security import (check_pw, clear_session, client_ip, code_hash, current_user, current_user_optional,
                        hash_pw, make_token, new_code, pw_rule, rate_limit, read_token, set_session)
from ..services import fields_map, get_setting, is_pro, photo_url, public_settings
from ..storage import DOC_EXT, delete_file, save_upload
from ..util import EMAIL_RE, LEVELS, REGIONS, TRACKS, bad, clean, ds, email_norm, now

router = APIRouter(prefix="/api", tags=["auth"])
LOCK_MIN = 10


def _domain_ok(db: Session, email: str) -> bool:
    d = email.split("@")[-1].lower()
    return any(d == x or d.endswith("." + x) for x in get_setting(db, "edu_domains") or [])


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


# ---------------- 선생님 가입 ----------------
@router.post("/auth/teacher/send-code")
def send_code(request: Request, body: dict = Body(...), db: Session = Depends(get_db)):
    email = email_norm(body.get("email"))
    if not EMAIL_RE.match(email):
        bad("이메일을 확인해주세요")
    if not _domain_ok(db, email):
        bad("교육청 도메인 메일만 코드 인증이 가능해요. 서류 인증을 골라주세요")
    _email_free(db, email)
    rate_limit(db, f"code:{email}", 5, 60, "인증코드를 너무 많이 요청했어요. 1시간 뒤에 다시 시도해주세요")
    rate_limit(db, f"code-ip:{client_ip(request)}", 20, 60, "인증코드를 너무 많이 요청했어요. 잠시 뒤에 다시 시도해주세요")
    for old in db.scalars(select(VerifyCode).where(VerifyCode.email == email, VerifyCode.used.is_(False))):
        old.used = True
    code = new_code()
    db.add(VerifyCode(email=email, code_hash=code_hash(email, code), expires_at=now() + timedelta(minutes=10)))
    db.commit()
    mailer.send(db, email, "교사 인증코드", f"강사잇다 교사 인증코드는 {code} 이에요.\n10분 안에 가입 화면에 입력해주세요.",
                kind="teacher_code")
    out = {"ok": True}
    if config.MAIL_DEV_ECHO and not config.SMTP_HOST:
        out["devCode"] = code
    return out


def _check_code(db: Session, email: str, code: str):
    vc = db.scalars(select(VerifyCode).where(VerifyCode.email == email, VerifyCode.used.is_(False))
                    .order_by(VerifyCode.id.desc())).first()
    if not vc or vc.expires_at < now():
        bad("인증코드가 없거나 시간이 지났어요. 다시 받아주세요")
    if vc.attempts >= 5:
        vc.used = True
        db.commit()
        bad("인증코드를 5번 틀렸어요. 새 코드를 받아주세요")
    if code_hash(email, (code or "").strip()) != vc.code_hash:
        vc.attempts += 1
        db.commit()
        bad(f"인증코드가 맞지 않아요 ({vc.attempts}/5)")
    vc.used = True


@router.post("/auth/signup/teacher")
def signup_teacher(request: Request, response: Response, db: Session = Depends(get_db),
                   name: str = Form(...), school: str = Form(...), track: str = Form(...), level: str = Form(...),
                   region: str = Form(...), phone: str = Form(""), email: str = Form(...), password: str = Form(...),
                   job_years: int = Form(0), method: str = Form(...), code: str = Form(""),
                   agree_terms: str = Form(""), agree_privacy: str = Form(""), agree_marketing: str = Form(""),
                   doc: UploadFile | None = File(None)):
    rate_limit(db, f"signup:{client_ip(request)}", 10, 60)
    email = email_norm(email)
    name, school = clean(name, 50), clean(school, 100)
    if not name or not school or not EMAIL_RE.match(email):
        bad("이름, 학교명, 이메일을 확인해주세요")
    if track not in TRACKS or level not in LEVELS[track]:
        bad("학교급을 확인해주세요")
    if region not in REGIONS:
        bad("지역을 골라주세요")
    if agree_terms != "1" or agree_privacy != "1":
        bad("이용약관과 개인정보 수집·이용에 동의해주세요")
    pw_rule(password)
    _email_free(db, email)
    if track == "voc" and "중학교" in school:
        bad("직업계고 선생님 가입이에요. 중학교 선생님은 위에서 '중학교 선생님'을 골라주세요")
    u = User(role="teacher", email=email, pw_hash=hash_pw(password), agreed_at=now(),
             agree_marketing=agree_marketing == "1")
    t = Teacher(name=name, school=school, school_type=level, track=track, region=region, phone=clean(phone, 40),
                job_years=max(0, min(45, int(job_years or 0))), verify_method=method)
    if method == "email":
        if not _domain_ok(db, email):
            bad("교육청 메일이 아니에요. 서류 인증을 골라주세요")
        _check_code(db, email, code)
        t.verify, t.verified_at, u.email_verified = "approved", now(), True
    elif method == "doc":
        if not doc or not doc.filename:
            bad("인증 서류를 첨부해주세요")
        t.verify = "pending"
    else:
        bad("인증 방법을 골라주세요")
    db.add(u)
    db.flush()
    t.user_id = u.id
    if method == "doc":
        f = save_upload(db, doc, "teacher_doc", u.id, DOC_EXT, 10)
        t.doc_file_id, t.doc_name = f.id, f.orig_name
    db.add(t)
    db.commit()
    out = {"ok": True, "verified": t.verify == "approved"}
    if u.email_verified:
        set_session(response, u)
    else:
        link = _send_verify(db, u)
        out["needEmail"] = True
        if config.MAIL_DEV_ECHO and not config.SMTP_HOST:
            out["devLink"] = link
    return out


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
