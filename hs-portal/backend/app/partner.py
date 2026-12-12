"""형제 서비스(기록해)를 위한 서버 간 계정 API.

계정의 원본은 언제나 UDJ 이다. 기록해는 자체 DB에 일지·구독을 두지만,
계정 자체는 이곳에 만들고 여기서 확인한다. 그래야 비밀번호 해시가 한 곳에만
있고, 탈퇴했을 때 양쪽에서 확실히 지워진다.

브라우저가 이 API 를 직접 부르지 않는다. 기록해 서버만 부른다.
그래서 공유 비밀키(PARTNER_SECRET)로 호출자를 확인한다.

backend/.env
    PARTNER_SECRET=충분히-긴-무작위-문자열
"""

import hmac
import os
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .auth import blocked_message, hash_password, suspended_now, verify_password
from .database import get_db
from .models import Role, School, SchoolSubject, SchoolVerification, User

router = APIRouter(prefix="/api/partner", tags=["partner"])

# 개인정보 보호법 제22조의2. main.py 와 같은 값이어야 한다.
CHILD_AGE_LIMIT = 14


def korean_age(birth, today=None) -> int:
    """만 나이."""
    from datetime import date as _date
    today = today or _date.today()
    years = today.year - birth.year
    if (today.month, today.day) < (birth.month, birth.day):
        years -= 1
    return years


def partner_secret() -> str:
    return (os.getenv("PARTNER_SECRET", "") or "").split("#", 1)[0].strip()


def require_partner(x_partner_secret: Optional[str] = Header(None)) -> None:
    """형제 서비스 서버인지 확인한다.

    비교는 hmac.compare_digest 로 한다. 문자열을 == 로 비교하면 앞에서부터
    다른 지점까지의 시간 차이로 키를 추측할 수 있다.
    """
    secret = partner_secret()
    if not secret:
        raise HTTPException(status_code=503, detail="연동이 설정되지 않았습니다.")
    if not x_partner_secret or not hmac.compare_digest(x_partner_secret, secret):
        raise HTTPException(status_code=401, detail="연동 인증에 실패했습니다.")


def profile_of(db: Session, user: User) -> dict:
    """기록해가 자기 DB 에 복사해 둘 정보.

    소속(학교·담당 교사·학급)은 로그인할 때마다 새로 넘겨준다. 그래야 UDJ 에서
    재학생 인증을 받거나 학년이 바뀌어도 기록해에 자동으로 반영된다.
    """
    v = (
        db.query(SchoolVerification)
        .filter(SchoolVerification.user_id == user.id)
        .order_by(SchoolVerification.id.desc())
        .first()
    )
    school = db.get(School, v.school_id) if v else None
    if not school and user.school_id:
        # 교사·학교 계정은 인증 절차 없이 school_id 가 직접 붙는다
        school = db.get(School, user.school_id)

    return {
        "udj_user_id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role.value,
        "phone": user.phone or "",
        "birth_date": user.birth_date.isoformat() if user.birth_date else None,
        "department": user.department or "",
        "grade": user.grade,
        "school_id": school.id if school else None,
        "school_name": school.name if school else "",
        # 학교급(high/middle). 기록해가 학교 계정 공지 알림 대상을 학교급으로 거른다.
        "school_level": (school.school_level or "high") if school else "",
        "verified": bool(v and v.status == "approved"),
        "verify_status": v.status if v else "",
        "teacher_udj_id": v.teacher_id if v else None,
        "class_name": (v.class_name if v else "") or user.class_name or "",
        "is_active": bool(user.is_active),
        # 운영자 정지(2026-11-24). 기록해·준비해가 로그인 중에도 몇 분마다 이 값을 보고 막는다.
        "blocked": bool(blocked_message(user)),
        "blocked_message": blocked_message(user),
        "suspended_until": user.suspended_until.isoformat() if suspended_now(user) else None,
    }


# 과목을 NEIS 에서 마지막으로 찾아본 때(학교별). 시간표가 없는 학교를
# 화면을 열 때마다 다시 묻지 않으려는 것이라 프로세스 메모리로 충분하다.
_SUBJECT_FILL_TRIED: dict = {}
_SUBJECT_FILL_COOLDOWN = 6 * 3600


def _fill_due(school_id: int) -> bool:
    import time
    now = time.monotonic()
    last = _SUBJECT_FILL_TRIED.get(school_id)
    if last is not None and now - last < _SUBJECT_FILL_COOLDOWN:
        return False
    _SUBJECT_FILL_TRIED[school_id] = now
    return True


@router.get("/schools/{school_id}/subjects", dependencies=[Depends(require_partner)])
def partner_school_subjects(school_id: int, db: Session = Depends(get_db)):
    """기록해가 학과·과목 드롭다운을 채울 때 부른다.

    기록해는 예전에 한 번 마이그레이션해 온 사본을 두고 있는데, 그 뒤로
    학과가 새로 생기거나 NEIS 시간표가 다시 들어오면 그 사본은 낡는다.
    여기서 그때그때 최신 값을 준다.

    학과 이름은 School.departments(줄바꿈 목록)에서 가져온다 — 이게
    학교마다 가장 먼저, 가장 안정적으로 채워지는 값이다. 과목명은
    SchoolSubject(NEIS 시간표 수집분)에서 가져오는데, 학교에 따라
    비어 있을 수 있다.
    """
    school = db.get(School, school_id)
    if not school:
        raise HTTPException(status_code=404, detail="학교를 찾을 수 없습니다.")

    departments = [d.strip() for d in (school.departments or "").splitlines() if d.strip()]
    rows = db.query(SchoolSubject).filter(SchoolSubject.school_id == school_id).all()
    if not rows and _fill_due(school_id):
        # 과목 수집(import_subjects)은 손으로 돌려야 해서 실제로는 몇 학교에만 들어가 있었다.
        # 비어 있는 학교는 처음 물어볼 때 NEIS 시간표에서 바로 모은다. 기록해가 12초를
        # 기다리므로 8초 안에서만 묻고, 못 찾으면 한동안 다시 묻지 않는다.
        try:
            from .import_subjects import collect_for_school
            key = os.getenv("NEIS_API_KEY", "").strip() or "sample"
            if collect_for_school(db, key, school, budget=8):
                rows = db.query(SchoolSubject).filter(SchoolSubject.school_id == school_id).all()
        except Exception:  # 수집 실패가 학과 목록까지 막으면 안 된다
            db.rollback()
    return {
        "school_name": school.name,
        "departments": departments,
        "subjects": [
            {"department": r.department or "", "grade": r.grade, "name": r.name}
            for r in rows
        ],
    }


@router.post("/login", dependencies=[Depends(require_partner)])
def partner_login(payload: dict, request: Request, db: Session = Depends(get_db)):
    """이메일·비밀번호를 확인하고 프로필을 돌려준다.

    실패 사유를 자세히 알려주지 않는다. 계정이 있는지 없는지가 새어 나가면
    가입 여부를 확인하는 데 쓰일 수 있다.

    2026-11-18: UDJ 웹 로그인과 같은 실패 횟수 제한을 건다(전에는 형제 서비스 창구로
    비밀번호를 끝없이 맞혀 볼 수 있었다). 형제 서버가 X-Real-IP 로 실제 요청자 IP 를 넘긴다.
    """
    import sys
    udj_main = sys.modules[__package__ + ".main"]
    email = str(payload.get("email") or "").strip()
    password = str(payload.get("password") or "")
    udj_main.check_login_allowed(db, request, email)
    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(password, user.password_hash):
        udj_main.record_login_fail(db, request, email)
        raise HTTPException(status_code=401, detail="이메일 또는 비밀번호가 맞지 않습니다.")
    udj_main.clear_login_fails(db, request, email)
    if not user.is_active or suspended_now(user):
        if not user.is_active and user.guardian_email and not user.guardian_consent_at:
            raise HTTPException(
                status_code=403,
                detail=f"보호자 동의가 아직 완료되지 않았습니다. {user.guardian_email} 로 보낸 메일을 확인해주세요.",
            )
        # 운영자 정지(무기한·기간, 2026-11-24). 기록해·준비해가 이 문구를 그대로 보여 준다.
        raise HTTPException(status_code=403, detail=blocked_message(user))
    return profile_of(db, user)


@router.get("/users/{udj_user_id}", dependencies=[Depends(require_partner)])
def partner_get_user(udj_user_id: int, db: Session = Depends(get_db)):
    """토큰을 갱신할 때 최신 소속 정보를 다시 받아가는 용도."""
    user = db.get(User, udj_user_id)
    if not user:
        raise HTTPException(status_code=404, detail="계정을 찾을 수 없습니다.")
    return profile_of(db, user)


@router.post("/users", dependencies=[Depends(require_partner)])
def partner_create_user(payload: dict, db: Session = Depends(get_db)):
    """기록해 화면에서 가입한 사람의 계정을 UDJ 에 만든다.

    휴대폰 인증은 기록해·준비해가 UDJ 의 인증 API(/api/phone/send-code·verify-code)를
    그대로 쓰고, 그때 받은 인증 토큰(phone_verification_token)을 여기서 확인·소모한다.
    UDJ 웹 가입(/api/auth/signup)과 같은 규칙이다(2026-11-18: 전에는 토큰을 확인하지 않아
    형제 서비스로 가입하면 문자 인증을 건너뛸 수 있었다). 만 14세 미만 처리도 UDJ 규칙을 따른다.
    """
    email = str(payload.get("email") or "").strip()
    if not email:
        raise HTTPException(status_code=400, detail="이메일이 필요합니다.")
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=400, detail="이미 가입된 이메일입니다.")

    birth = payload.get("birth_date")
    birth_date = datetime.fromisoformat(str(birth)).date() if birth else None
    is_child = bool(birth_date and korean_age(birth_date) < CHILD_AGE_LIMIT)
    guardian_email = str(payload.get("guardian_email") or "").strip()
    if is_child and not guardian_email:
        raise HTTPException(
            status_code=400,
            detail=f"만 {CHILD_AGE_LIMIT}세 미만은 법정대리인(보호자) 이메일이 필요합니다.",
        )

    if payload.get("staff_invite") is True:
        # 형제 서비스의 관리자(최종관리자·학교 총괄)가 선생님 계정을 만들어 초대 메일을 보내는 경우.
        # 본인이 가입하는 것이 아니어서 문자 인증을 할 수 없다. 이 창구는 PARTNER_SECRET 로만 부를 수 있어
        # 형제 서비스 서버가 관리자 권한을 확인한 뒤에만 이 값을 보낸다.
        verified_phone = str(payload.get("phone") or "")[:30]
    else:
        # 다른 확인을 다 통과한 뒤에 소모한다(앞에서 막히면 같은 토큰으로 다시 시도할 수 있게).
        from .main import consume_phone_token  # main 이 이 라우터를 불러오므로 여기서 가져온다
        verified_phone = consume_phone_token(
            db, str(payload.get("phone_verification_token") or ""), "signup", str(payload.get("phone") or "")
        )

    user = User(
        email=email,
        password_hash=hash_password(str(payload.get("password") or "")),
        name=str(payload.get("name") or "")[:60],
        role=Role.student,
        phone=verified_phone,
        birth_date=birth_date,
        guardian_email=guardian_email if is_child else "",
        privacy_consent_at=datetime.utcnow(),
        is_active=not is_child,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    mail_sent = False
    if is_child:
        # 2026-11-18: 전에는 계정만 잠가 두고 보호자 동의 메일을 보내지 않아, 형제 서비스로 가입한
        # 만 14세 미만 계정은 영영 쓸 수 없었다. UDJ 웹 가입(signup)과 똑같이 동의 요청을 만들어 보낸다.
        import secrets
        import sys
        from datetime import timedelta
        from .models import GuardianConsent
        udj_main = sys.modules[__package__ + ".main"]
        consent = GuardianConsent(
            user_id=user.id,
            guardian_email=guardian_email,
            token=secrets.token_urlsafe(32),
            expires_at=datetime.utcnow() + timedelta(days=udj_main.GUARDIAN_CONSENT_TTL_DAYS),
        )
        db.add(consent)
        db.commit()
        mail_sent = udj_main.send_guardian_consent_mail(user, consent)
    return {
        "profile": profile_of(db, user),
        "guardian_consent_required": is_child,
        "guardian_email": guardian_email if is_child else "",
        "mail_sent": mail_sent,
    }


@router.patch("/users/{udj_user_id}", dependencies=[Depends(require_partner)])
def partner_update_user(udj_user_id: int, payload: dict, db: Session = Depends(get_db)):
    """기록해 화면에서 고친 정보를 UDJ 에 반영한다.

    이메일과 권한은 바꾸지 않는다. 휴대폰번호는 본인확인 수단이라
    UDJ 의 번호 변경 절차(비밀번호 확인 + 문자 인증)를 거쳐야 한다.
    """
    user = db.get(User, udj_user_id)
    if not user:
        raise HTTPException(status_code=404, detail="계정을 찾을 수 없습니다.")

    if "name" in payload:
        name = str(payload["name"] or "").strip()
        if len(name) < 2:
            raise HTTPException(status_code=400, detail="이름은 2자 이상 입력해주세요.")
        user.name = name[:60]
    if "department" in payload:
        user.department = str(payload["department"] or "").strip()[:60]
    if "grade" in payload:
        g = payload["grade"]
        user.grade = int(g) if g else None
    db.commit()
    return profile_of(db, user)


@router.post("/users/{udj_user_id}/change-password", dependencies=[Depends(require_partner)])
def partner_change_password(udj_user_id: int, payload: dict, db: Session = Depends(get_db)):
    user = db.get(User, udj_user_id)
    if not user:
        raise HTTPException(status_code=404, detail="계정을 찾을 수 없습니다.")
    if not verify_password(str(payload.get("current_password") or ""), user.password_hash):
        raise HTTPException(status_code=400, detail="현재 비밀번호가 맞지 않습니다.")
    new_password = str(payload.get("new_password") or "")
    if len(new_password) < 8:
        raise HTTPException(status_code=400, detail="새 비밀번호는 8자 이상이어야 합니다.")
    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    db.commit()
    return {"ok": True}


@router.post("/users/{udj_user_id}/email-change/send", dependencies=[Depends(require_partner)])
def partner_email_change_send(udj_user_id: int, payload: dict, db: Session = Depends(get_db)):
    """가입 이메일 변경 1단계(기록해 내 정보에서). 규칙·문구는 우리동네 직업계고 화면과 같다."""
    import sys
    udj_main = sys.modules[__package__ + ".main"]   # 'app' 패키지가 두 서비스에 있어 정확히 집는다
    user = db.get(User, udj_user_id)
    if not user:
        raise HTTPException(status_code=404, detail="계정을 찾을 수 없습니다.")
    return udj_main.send_email_change_code(db, user, str(payload.get("current_password") or ""),
                                           str(payload.get("new_email") or ""))


@router.post("/users/{udj_user_id}/email-change/confirm", dependencies=[Depends(require_partner)])
def partner_email_change_confirm(udj_user_id: int, payload: dict, db: Session = Depends(get_db)):
    """가입 이메일 변경 2단계. 바뀐 프로필을 함께 돌려줘 기록해가 바로 맞출 수 있게 한다."""
    import sys
    udj_main = sys.modules[__package__ + ".main"]
    user = db.get(User, udj_user_id)
    if not user:
        raise HTTPException(status_code=404, detail="계정을 찾을 수 없습니다.")
    out = udj_main.confirm_email_change(db, None, user, str(payload.get("code") or ""))
    return {**out, "profile": profile_of(db, user)}


@router.post("/users/{udj_user_id}/delete", dependencies=[Depends(require_partner)])
def partner_delete_user(udj_user_id: int, payload: dict, db: Session = Depends(get_db)):
    """탈퇴. 기록해가 자기 쪽 자료를 먼저 지운 뒤 이곳을 부른다.

    계정이 한 곳에만 있으므로, 여기서 지우면 두 서비스 모두에서 로그인할 수 없다.
    """
    import sys
    # 이 모듈이 속한 패키지의 main 을 정확히 집는다.
    # 'app' 이라는 이름의 패키지가 두 서비스에 모두 있어, 상대 임포트만으로는
    # 다른 서비스의 main 을 잡을 수 있다.
    udj_main = sys.modules[__package__ + ".main"]

    user = db.get(User, udj_user_id)
    if not user:
        raise HTTPException(status_code=404, detail="계정을 찾을 수 없습니다.")
    if not verify_password(str(payload.get("password") or ""), user.password_hash):
        raise HTTPException(status_code=400, detail="비밀번호가 일치하지 않습니다.")

    class _Body:
        password = str(payload.get("password") or "")

    return udj_main.delete_my_account(payload=_Body(), db=db, user=user)


# ── 선생님 계정 관리 (기록해 화면에서 대신 호출) ──────────────────
# 계정 원본이 여기(UDJ) 뿐이라, 기록해에 화면을 옮겨도 실제 role·school_id
# 변경은 여기서만 할 수 있다. 아래 4개는 예전에 SchoolAdmin.jsx(UDJ 자체
# 화면)에 있던 것과 같은 로직이다 — 그 화면은 없앴고, 기록해 화면이 이
# API 를 통해 같은 일을 한다.


def _teacher_out(u: User) -> dict:
    return {
        "id": u.id,
        "email": u.email,
        "name": u.name,
        "class_name": u.class_name or "",
        "is_active": u.is_active,
        "created_at": u.created_at,
    }


@router.get("/schools/{school_id}/info", dependencies=[Depends(require_partner)])
def partner_school_info(school_id: int, db: Session = Depends(get_db)):
    """학교 이름·시·도. 기록해 지역 게시판이 학생의 시·도를 정할 때 부른다(2026-11-23)."""
    school = db.get(School, school_id)
    if not school:
        raise HTTPException(status_code=404, detail="학교를 찾을 수 없습니다.")
    return {"id": school.id, "name": school.name, "region": school.region or ""}


@router.get("/schools/{school_id}/teachers", dependencies=[Depends(require_partner)])
def partner_list_teachers(school_id: int, db: Session = Depends(get_db)):
    rows = (
        db.query(User)
        .filter(User.school_id == school_id, User.role == Role.teacher)
        .order_by(User.class_name, User.name)
        .all()
    )
    return [_teacher_out(t) for t in rows]


@router.get("/schools/{school_id}/teacher-candidates", dependencies=[Depends(require_partner)])
def partner_search_teacher_candidates(
    school_id: int, q: str, db: Session = Depends(get_db)
):
    """선생님 권한을 줄 대상을 찾는다. 이미 가입한 계정을 아이디·이름·연락처로 검색."""
    term = (q or "").strip()
    if len(term) < 2:
        raise HTTPException(status_code=400, detail="2글자 이상 입력해주세요.")
    rows = (
        db.query(User)
        .filter(
            User.role.in_([Role.student, Role.teacher]),
            # SQL 의 IN 은 NULL 을 절대 못 맞힌다(school_id IS NULL 인 학생도
            # 후보여야 하므로 이 조건만 따로 뺀다) — in_([None, school_id]) 로
            # 쓰면 school_id 가 없는 계정이 통째로 검색에서 빠지는 버그가 된다.
            or_(User.role == Role.teacher, User.school_id.is_(None), User.school_id == school_id),
            or_(
                User.email.ilike(f"%{term}%"),
                User.name.ilike(f"%{term}%"),
                User.phone.ilike(f"%{term}%"),
            ),
        )
        .limit(20)
        .all()
    )
    return [
        {
            "id": u.id,
            "email": u.email,
            "name": u.name,
            "phone": u.phone or "",
            "role": u.role.value,
            "class_name": u.class_name or "",
            "is_our_teacher": u.role == Role.teacher and u.school_id == school_id,
            "other_school": u.role == Role.teacher and u.school_id not in (None, school_id),
        }
        for u in rows
    ]


@router.post("/schools/{school_id}/teachers/grant", dependencies=[Depends(require_partner)])
def partner_grant_teacher(school_id: int, payload: dict, db: Session = Depends(get_db)):
    """이미 가입한 계정에 이 학교의 선생님 권한을 부여한다."""
    from .main import school_has_perk

    school = db.get(School, school_id)
    if not school:
        raise HTTPException(status_code=404, detail="학교를 찾을 수 없습니다.")
    if not school_has_perk(db, school, "teacher_accounts"):
        raise HTTPException(
            status_code=403,
            detail="선생님 계정 발급은 현재 플랜에서 제공하지 않습니다. 플랜을 확인해주세요.",
        )
    target = db.get(User, payload.get("user_id"))
    if not target:
        raise HTTPException(status_code=404, detail="계정을 찾을 수 없습니다.")
    if target.role in (Role.admin, Role.school):
        raise HTTPException(status_code=400, detail="관리자·학교 계정에는 부여할 수 없습니다.")
    if target.role == Role.teacher and target.school_id not in (None, school_id):
        raise HTTPException(status_code=400, detail="다른 학교의 선생님으로 등록된 계정입니다.")

    target.role = Role.teacher
    target.school_id = school_id
    target.class_name = str(payload.get("class_name") or "").strip()[:40]
    target.must_change_password = False
    db.commit()
    return {"ok": True, "teacher": _teacher_out(target)}


@router.put("/schools/{school_id}/teachers/{teacher_id}", dependencies=[Depends(require_partner)])
def partner_update_teacher(
    school_id: int, teacher_id: int, payload: dict, db: Session = Depends(get_db)
):
    """담당 학급 변경 / 활성·정지."""
    t = db.get(User, teacher_id)
    if not t or t.school_id != school_id or t.role != Role.teacher:
        raise HTTPException(status_code=404, detail="선생님 계정을 찾을 수 없습니다.")
    if payload.get("class_name") is not None:
        t.class_name = str(payload["class_name"]).strip()[:40]
    if payload.get("is_active") is not None:
        t.is_active = bool(payload["is_active"])
    db.commit()
    return {"ok": True, "teacher": _teacher_out(t)}


@router.delete("/schools/{school_id}/teachers/{teacher_id}", dependencies=[Depends(require_partner)])
def partner_revoke_teacher(school_id: int, teacher_id: int, db: Session = Depends(get_db)):
    """선생님 권한만 해제한다. 계정 자체는 남기고 일반 사용자로 되돌린다."""
    t = db.get(User, teacher_id)
    if not t or t.school_id != school_id or t.role != Role.teacher:
        raise HTTPException(status_code=404, detail="선생님 계정을 찾을 수 없습니다.")
    t.role = Role.student
    t.school_id = None
    t.class_name = ""
    db.commit()
    return {"ok": True}


# ── 재학생 인증 (기록해 선생님 화면에서 대신 호출) ──────────────────
# 예전에는 UDJ 의 /teacher 화면(선생님 워크스페이스)에서 했다. UDJ 에서
# 선생님 화면을 없애면서(2026-10) 이 일을 기록해 선생님 화면으로 옮겼다.
# 인증 기록(SchoolVerification)의 원본은 여전히 여기라 실제 처리는 여기서
# 하고, 기록해 서버가 누가 처리하는지(teacher_udj_id)를 함께 넘긴다.
# 로직은 지운 /api/teacher/students*, /api/teacher/verifications* 와 같다.


def _acting_teacher(db: Session, school_id: int, teacher_udj_id) -> User:
    """처리하는 선생님이 지금도 이 학교 선생님인지 다시 확인한다.

    기록해 토큰이 살아 있는 동안 학교가 선생님 권한을 해제했을 수 있다.
    """
    try:
        tid = int(teacher_udj_id or 0)
    except (TypeError, ValueError):
        tid = 0
    t = db.get(User, tid) if tid else None
    if t and t.is_active and t.role == Role.teacher and t.school_id == school_id:
        return t
    # 준비해 선생님(2026-11-29 사용자 결정: 권한은 플랫폼마다 따라간다). 준비해에서 이메일로 넣은 선생님은
    # 여기서는 학생 계정이라, 이 학교(UDJ 학교 ID)의 준비해 선생님·총괄인지 준비해에 직접 묻는다.
    if t and t.is_active and t.role == Role.student and _readyhae_teacher_school(t.id) == school_id:
        return t
    raise HTTPException(status_code=403, detail="이 학교 선생님 계정만 재학생 인증을 처리할 수 있습니다.")


def _readyhae_teacher_school(udj_user_id: int) -> Optional[int]:
    """준비해에서 이 계정이 선생님(총괄 포함)인 학교의 UDJ 학교 ID. 아니거나 물어보지 못하면 None(막는다)."""
    import requests

    base = (os.getenv("READYHAE_API_BASE", "") or "http://127.0.0.1:8400").split("#", 1)[0].strip().rstrip("/")
    try:
        res = requests.get(f"{base}/api/internal/chief/{int(udj_user_id)}", timeout=3,
                           headers={"X-Partner-Secret": partner_secret()})
        data = res.json() if res.status_code == 200 else {}
    except (requests.RequestException, ValueError):
        return None
    if isinstance(data, dict) and data.get("teacher") and data.get("udj_school_id"):
        return int(data["udj_school_id"])
    return None


def _verified_elsewhere(db: Session, user_id: int, school_id: int) -> bool:
    """다른 학교 재학생으로 인증된 학생인가. 그런 학생은 검색에도 안 보인다.

    profile_of 와 같은 기준(가장 최근 인증 기록)으로 본다.
    """
    v = (
        db.query(SchoolVerification)
        .filter(SchoolVerification.user_id == user_id)
        .order_by(SchoolVerification.id.desc())
        .first()
    )
    return bool(v and v.status == "approved" and v.school_id != school_id)


def _student_out(v: SchoolVerification) -> dict:
    u = v.user
    return {
        "verification_id": v.id,
        "user_id": v.user_id,
        "name": u.name if u else "",
        "email": u.email if u else "",
        "phone": (u.phone or "") if u else "",
        "status": v.status,
        "note": v.note or "",
        "class_name": v.class_name or "",
        "teacher_id": v.teacher_id,
        "teacher_name": v.teacher.name if v.teacher else "",
        "created_at": v.created_at,
        "decided_at": v.decided_at,
    }


@router.get("/schools/{school_id}/student-candidates", dependencies=[Depends(require_partner)])
def partner_search_students(
    school_id: int, q: str, teacher_udj_id: int, db: Session = Depends(get_db)
):
    """재학생으로 등록할 학생을 아이디(이메일)·이름·연락처로 찾는다."""
    me = _acting_teacher(db, school_id, teacher_udj_id)
    term = (q or "").strip()
    if len(term) < 2:
        raise HTTPException(status_code=400, detail="2글자 이상 입력해주세요.")
    rows = (
        db.query(User)
        .filter(
            User.role == Role.student,
            User.is_active.is_(True),
            # IN 은 NULL 을 못 맞히므로 IS NULL 을 따로 쓴다(위 선생님 검색과 같은 이유).
            or_(User.school_id.is_(None), User.school_id == school_id),
            or_(
                User.email.ilike(f"%{term}%"),
                User.name.ilike(f"%{term}%"),
                User.phone.ilike(f"%{term}%"),
            ),
        )
        .limit(40)
        .all()
    )
    out = []
    for u in rows:
        # 다른 학교 재학생의 이름·연락처가 이 학교 선생님에게 보이면 안 된다.
        # 준비해 선생님은 여기서 학생 계정이라 본인도 검색된다 — 빼 준다.
        if u.id == me.id or _verified_elsewhere(db, u.id, school_id):
            continue
        v = (
            db.query(SchoolVerification)
            .filter(SchoolVerification.user_id == u.id, SchoolVerification.school_id == school_id)
            .first()
        )
        out.append({
            "id": u.id,
            "email": u.email,
            "name": u.name,
            "phone": u.phone or "",
            "status": v.status if v else "",
            "registered": bool(v and v.status == "approved"),
            "class_name": (v.class_name if v else "") or "",
            "teacher_id": v.teacher_id if v else None,
            "teacher_name": v.teacher.name if v and v.teacher else "",
        })
        if len(out) >= 20:
            break
    return out


@router.get("/schools/{school_id}/verifications", dependencies=[Depends(require_partner)])
def partner_list_verifications(
    school_id: int, teacher_udj_id: int, status: str = "", db: Session = Depends(get_db)
):
    """이 학교의 재학생 인증 목록. status 로 대기(pending)·인증(approved) 등을 거른다."""
    _acting_teacher(db, school_id, teacher_udj_id)
    q = db.query(SchoolVerification).filter(SchoolVerification.school_id == school_id)
    if status:
        q = q.filter(SchoolVerification.status == status)
    rows = q.order_by(SchoolVerification.created_at.desc()).all()
    return [_student_out(v) for v in rows]


@router.post("/schools/{school_id}/students", dependencies=[Depends(require_partner)])
def partner_register_student(school_id: int, payload: dict, db: Session = Depends(get_db)):
    """학생을 이 학교 재학생으로 인증하고, 처리한 선생님의 학급에 넣는다."""
    t = _acting_teacher(db, school_id, payload.get("teacher_udj_id"))
    student = db.get(User, payload.get("user_id"))
    if not student or student.role != Role.student or not student.is_active:
        raise HTTPException(status_code=404, detail="학생 계정을 찾을 수 없습니다.")
    if student.id == t.id:
        raise HTTPException(status_code=400, detail="본인 계정은 재학생으로 등록할 수 없습니다.")
    if student.school_id not in (None, school_id) or _verified_elsewhere(db, student.id, school_id):
        raise HTTPException(status_code=400, detail="다른 학교 재학생으로 인증된 계정입니다.")
    class_name = str(payload.get("class_name") or t.class_name or "").strip()[:40]

    v = (
        db.query(SchoolVerification)
        .filter(SchoolVerification.user_id == student.id, SchoolVerification.school_id == school_id)
        .first()
    )
    if not v:
        v = SchoolVerification(user_id=student.id, school_id=school_id)
        db.add(v)
    v.status = "approved"
    v.class_name = class_name
    v.teacher_id = t.id
    v.decided_at = datetime.utcnow()
    db.commit()
    db.refresh(v)
    return {"ok": True, "student": _student_out(v)}


@router.post("/schools/{school_id}/verifications/{verification_id}/approve",
             dependencies=[Depends(require_partner)])
def partner_approve_verification(
    school_id: int, verification_id: int, payload: dict, db: Session = Depends(get_db)
):
    """학생이 낸 인증 신청을 승인한다. 승인한 선생님의 학급 학생이 된다."""
    t = _acting_teacher(db, school_id, payload.get("teacher_udj_id"))
    v = db.get(SchoolVerification, verification_id)
    if not v or v.school_id != school_id:
        raise HTTPException(status_code=404, detail="인증 신청을 찾을 수 없습니다.")
    if v.user_id == t.id:
        raise HTTPException(status_code=400, detail="본인 신청은 승인할 수 없습니다.")
    if _verified_elsewhere(db, v.user_id, school_id):
        raise HTTPException(status_code=400, detail="다른 학교 재학생으로 인증된 계정입니다.")
    v.status = "approved"
    v.class_name = str(payload.get("class_name") or t.class_name or "").strip()[:40]
    v.teacher_id = t.id
    v.decided_at = datetime.utcnow()
    db.commit()
    db.refresh(v)
    return {"ok": True, "student": _student_out(v)}


@router.post("/schools/{school_id}/verifications/{verification_id}/reject",
             dependencies=[Depends(require_partner)])
def partner_reject_verification(
    school_id: int, verification_id: int, payload: dict, db: Session = Depends(get_db)
):
    t = _acting_teacher(db, school_id, payload.get("teacher_udj_id"))
    v = db.get(SchoolVerification, verification_id)
    if not v or v.school_id != school_id:
        raise HTTPException(status_code=404, detail="인증 신청을 찾을 수 없습니다.")
    if v.status == "approved":
        # 이미 인증된 학생은 '거절'이 아니라 '인증 해제'로 뺀다. 신청 목록에서
        # 잘못 눌러 재학생이 빠지는 일을 막는다.
        raise HTTPException(status_code=400, detail="이미 인증된 학생입니다. 인증 해제를 이용해주세요.")
    v.status = "rejected"
    v.teacher_id = t.id
    v.decided_at = datetime.utcnow()
    db.commit()
    return {"ok": True, "user_id": v.user_id}


@router.delete("/schools/{school_id}/students/{user_id}", dependencies=[Depends(require_partner)])
def partner_unregister_student(
    school_id: int, user_id: int, teacher_udj_id: int, db: Session = Depends(get_db)
):
    """재학생 인증 해제. 인증한(담당) 선생님만 할 수 있다.

    예전 UDJ 화면은 같은 학교 선생님이면 누구나 해제할 수 있었는데, 다른 반
    학생을 실수로 빼면 그 학생의 일지가 담임에게 안 보이게 된다.
    """
    t = _acting_teacher(db, school_id, teacher_udj_id)
    v = (
        db.query(SchoolVerification)
        .filter(SchoolVerification.user_id == user_id, SchoolVerification.school_id == school_id)
        .first()
    )
    if not v:
        raise HTTPException(status_code=404, detail="등록 정보를 찾을 수 없습니다.")
    if v.status == "approved" and v.teacher_id not in (None, t.id):
        raise HTTPException(status_code=403, detail="담당 선생님만 인증을 해제할 수 있습니다.")
    db.delete(v)
    db.commit()
    return {"ok": True}


# ── 준비해(readyhae.ggm.kr) 창구 ─────────────────────────────────
# 준비해도 기록해처럼 계정 원본을 UDJ 에 둔다. 아래는 준비해에만 필요한 것:
#   · 학교 등록 때 UDJ 의 학교 목록(NEIS 수집분)을 검색·조회
#   · 선생님 계정을 만들 때 이미 가입된 이메일인지 확인
#   · 선생님 초대·비밀번호 찾기에서 새 비밀번호를 정해 주기
#     (본인 확인은 준비해가 메일 링크·인증코드로 끝낸 뒤 부른다)


def _school_public(s: School) -> dict:
    return {
        "id": s.id,
        "name": s.name,
        "category": s.category or "",
        "region": s.region or "",
        "address": s.address or "",
        "phone": s.phone or "",
        "website": s.website or "",
        "foundation": s.foundation or "",
        "coed": s.coed.value if s.coed else "",
        "dormitory": s.dormitory,
        "student_count": s.student_count,
        "employment_rate": s.employment_rate,
        "established_year": s.established_year,
        "atpt_code": s.atpt_code or "",
        "school_code": s.school_code or "",
        "departments": [d.strip() for d in (s.departments or "").splitlines() if d.strip()],
    }


@router.get("/readyhae/schools", dependencies=[Depends(require_partner)])
def partner_search_schools(q: str = "", db: Session = Depends(get_db)):
    """준비해 최종관리자가 학교를 등록할 때 이름으로 찾는다(고등학교만, 30개까지)."""
    q = (q or "").strip()
    if len(q) < 2:
        return []
    like = f"%{q}%"
    rows = (
        db.query(School)
        .filter(School.school_level == "high")
        .filter(or_(School.name.ilike(like), School.search_aliases.ilike(like)))
        .order_by(School.name)
        .limit(30)
        .all()
    )
    return [{"id": s.id, "name": s.name, "category": s.category or "", "region": s.region or "",
             "address": s.address or ""} for s in rows]


@router.get("/readyhae/schools/{school_id}", dependencies=[Depends(require_partner)])
def partner_school_public(school_id: int, db: Session = Depends(get_db)):
    s = db.get(School, school_id)
    if not s:
        raise HTTPException(status_code=404, detail="학교를 찾을 수 없습니다.")
    return _school_public(s)


@router.get("/readyhae/users/lookup", dependencies=[Depends(require_partner)])
def partner_lookup_user(email: str, db: Session = Depends(get_db)):
    """이 이메일로 가입된 계정이 있는지. 준비해 서버만 부르며 화면에 그대로 보이지 않는다."""
    user = db.query(User).filter(User.email == (email or "").strip()).first()
    if not user:
        return {"exists": False}
    return {"exists": True, "profile": profile_of(db, user)}


@router.post("/users/{udj_user_id}/set-password", dependencies=[Depends(require_partner)])
def partner_set_password(udj_user_id: int, payload: dict, db: Session = Depends(get_db)):
    """현재 비밀번호 없이 새 비밀번호를 정한다.

    부르는 쪽(준비해)이 메일로 보낸 일회용 링크·인증코드로 본인을 확인한 뒤에만
    부른다. 그래서 비밀키를 가진 형제 서버만 부를 수 있게 막아 둔다.
    """
    user = db.get(User, udj_user_id)
    if not user:
        raise HTTPException(status_code=404, detail="계정을 찾을 수 없습니다.")
    new_password = str(payload.get("new_password") or "")
    if len(new_password) < 8:
        raise HTTPException(status_code=400, detail="비밀번호는 8자 이상이어야 합니다.")
    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    db.commit()
    return {"ok": True}


# ── 우리업무(workwoori) 학교 계정 발급 (2026-11-26) ─────────────────────────
# 협력사(특성화고신문) 담당자가 다른 학교에 계정을 나눠 줄 때 우리업무 서버가 부른다.
# 학교 계정 하나(school-{학교ID}@udjschool.kr)로 우리동네 직업계고·기록해·준비해에 모두 들어간다.
# 학교 계정만 만들고 비밀번호를 다시 정한다 — 다른 역할의 계정은 여기서 건드리지 않는다.

ISSUE_EMAIL_DOMAIN = "udjschool.kr"


def _issue_email(school_id: int) -> str:
    return f"school-{school_id}@{ISSUE_EMAIL_DOMAIN}"


def _school_account_out(u: User) -> dict:
    return {"udj_user_id": u.id, "email": u.email, "name": u.name, "is_active": bool(u.is_active),
            "created_at": u.created_at.isoformat() if u.created_at else None,
            "blocked": bool(blocked_message(u))}


@router.get("/issue/schools/{school_id}", dependencies=[Depends(require_partner)])
def partner_issue_school(school_id: int, db: Session = Depends(get_db)):
    """학교 정보와 이미 있는 학교 계정들."""
    s = db.get(School, school_id)
    if not s:
        raise HTTPException(status_code=404, detail="학교를 찾을 수 없습니다.")
    accounts = (db.query(User).filter(User.role == Role.school, User.school_id == s.id)
                .order_by(User.id).all())
    return {"school": _school_public(s), "default_email": _issue_email(s.id),
            "accounts": [_school_account_out(u) for u in accounts]}


@router.post("/issue/schools/{school_id}/account", dependencies=[Depends(require_partner)])
def partner_issue_school_account(school_id: int, payload: dict, db: Session = Depends(get_db)):
    """학교 계정을 만든다. 이미 있으면 reset_password=True 일 때만 비밀번호를 바꾼다.

    payload: {"password": "...", "reset_password": false}
    """
    s = db.get(School, school_id)
    if not s:
        raise HTTPException(status_code=404, detail="학교를 찾을 수 없습니다.")
    password = str(payload.get("password") or "")
    if len(password) < 8 or len(password) > 64:
        raise HTTPException(status_code=400, detail="비밀번호는 8자 이상 64자 이하로 정해주세요.")
    email = _issue_email(s.id)
    user = db.query(User).filter(User.email == email).first()
    if user and (user.role != Role.school or user.school_id != s.id):
        # 같은 이메일을 다른 역할·학교가 쓰고 있으면 손대지 않는다(운영자가 확인할 일).
        raise HTTPException(status_code=409, detail=f"{email} 을(를) 다른 계정이 쓰고 있습니다. 운영자에게 알려주세요.")
    created = False
    if user is None:
        user = User(email=email, name=f"{s.name} 담당자"[:60], role=Role.school, school_id=s.id,
                    password_hash=hash_password(password), privacy_consent_at=datetime.utcnow())
        db.add(user)
        created = True
    elif payload.get("reset_password"):
        user.password_hash = hash_password(password)
        user.must_change_password = False
    else:
        raise HTTPException(status_code=409, detail="이 학교 계정은 이미 있습니다. 비밀번호를 다시 정하려면 '비밀번호 다시 정하기'를 고르세요.")
    if not user.is_active:
        user.is_active = True
    db.commit()
    db.refresh(user)
    return {"ok": True, "created": created, "profile": profile_of(db, user)}
