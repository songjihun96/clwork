"""이용권 신청·처리.

학교(담당 선생님)가 사이트에서 신청 → 최종관리자가 신청서를 보고 전화로 연락해 금액·계좌 안내
→ 무통장 입금 확인 → 개통(새 학교는 학교 등록, 이미 있는 학교는 이용 기간 연장).
"""

from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from . import mailer
from .auth import require_staff, require_super
from .common import need_email, need_phone, need_text, parse_date
from .database import get_db
from .licensing import (
    FEATURES, PLAN_LABEL, STATUSES, features, license_state, period_for, pricing, quote, save_features,
    save_pricing, school_license_out,
)
from .models import LicenseApplication, MailLog, Member, School

router = APIRouter(prefix="/api", tags=["license"])


def _public_pricing(db: Session) -> dict:
    p = pricing(db)
    return {"months": p["months"], "flat_price": p["flat_price"], "per_student_price": p["per_student_price"],
            "min_students": p["min_students"], "flat_on": p["flat_on"], "per_student_on": p["per_student_on"],
            "notice": p["notice"]}


@router.get("/license/info")
def license_info(db: Session = Depends(get_db)):
    """신청 화면이 쓰는 가격·기간·안내(화면에 숫자를 박아 두지 않는다)."""
    return _public_pricing(db)


@router.get("/license/schools")
def search_schools(q: str = ""):
    """신청서의 학교 찾기(학교 이름·지역·주소는 공개 정보)."""
    from . import udj
    return [{"id": r["id"], "name": r["name"], "region": r.get("region", ""), "address": r.get("address", "")}
            for r in udj.search_schools(q)][:20]


class ApplyIn(BaseModel):
    udj_school_id: Optional[int] = None
    school_name: str
    region: str = ""
    contact_name: str
    contact_title: str = ""
    contact_phone: str
    contact_email: str = ""
    plan: str
    students: Optional[int] = None
    start_wish: Optional[str] = None
    memo: str = ""
    privacy_consent: bool = False


def _optional_member(db: Session, authorization: Optional[str]) -> Optional[Member]:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    from jose import JWTError, jwt
    from .auth import ALGORITHM, SECRET_KEY
    try:
        mid = int(jwt.decode(authorization.split(" ", 1)[1], SECRET_KEY, algorithms=[ALGORITHM]).get("sub"))
    except (JWTError, TypeError, ValueError):
        return None
    return db.get(Member, mid)



@router.post("/license/apply")
def apply(p: ApplyIn, db: Session = Depends(get_db), authorization: Optional[str] = Header(None)):
    """로그인하지 않아도 낼 수 있다. 로그인한 학교 선생님이면 그 학교 연장 신청으로 묶는다."""
    if not p.privacy_consent:
        raise HTTPException(status_code=400, detail="연락을 위한 개인정보 수집·이용에 동의해 주세요.")
    pr = pricing(db)
    if p.plan not in ("flat", "per_student") or not pr[f"{p.plan}_on"]:
        raise HTTPException(status_code=400, detail="요금제를 다시 골라 주세요.")
    students = None
    if p.plan == "per_student":
        students = int(p.students or 0)
        if students < 1:
            raise HTTPException(status_code=400, detail="이용할 학생 수를 넣어 주세요.")
        if pr["min_students"] and students < pr["min_students"]:
            raise HTTPException(status_code=400, detail=f"인원제는 {pr['min_students']}명부터 신청할 수 있어요.")
    phone = need_phone(p.contact_phone, "담당자 연락처")
    email = need_email(p.contact_email) if (p.contact_email or "").strip() else ""
    me = _optional_member(db, authorization)
    school_id = None
    if me and me.role == "teacher" and me.school_id:
        school_id = me.school_id
    elif p.udj_school_id:
        s = db.query(School).filter(School.udj_school_id == p.udj_school_id).first()
        school_id = s.id if s else None
    # 같은 학교·연락처로 하루에 여러 번 누른 신청은 하나로 본다(전화 확인이 두 번 가지 않게)
    since = datetime.utcnow() - timedelta(days=1)
    for a in db.query(LicenseApplication).filter(LicenseApplication.created_at >= since,
                                                 LicenseApplication.school_name == p.school_name.strip()[:80]).all():
        if a.contact_phone == phone and a.status in ("received", "contacted"):
            raise HTTPException(status_code=400, detail="같은 학교·연락처로 이미 접수된 신청이 있어요. 담당자가 곧 연락드려요.")
    a = LicenseApplication(
        udj_school_id=p.udj_school_id, school_id=school_id, school_name=need_text(p.school_name, "학교 이름", 80),
        region=(p.region or "").strip()[:40], contact_name=need_text(p.contact_name, "담당자 이름", 60),
        contact_title=(p.contact_title or "").strip()[:60], contact_phone=phone, contact_email=email,
        plan=p.plan, students=students, start_wish=parse_date(p.start_wish),
        amount=quote(db, p.plan, students), memo=(p.memo or "").strip()[:2000],
        applicant_id=me.id if me else None,
    )
    db.add(a)
    db.commit()
    db.refresh(a)
    _notify_supers(db, a)
    return {"ok": True, "id": a.id, "amount": a.amount, "notice": pr["notice"]}


def _notify_supers(db: Session, a: LicenseApplication) -> None:
    """최종관리자에게 새 신청을 메일로 알린다(연락처는 메일에 넣지 않는다 — 관리자 화면에서 본다)."""
    targets = [m.email for m in db.query(Member).filter(Member.role == "super", Member.is_active.is_(True)).all() if m.email]
    if not targets:
        return
    body = (f"준비해 이용권 신청이 들어왔어요.\n\n학교: {a.school_name}\n요금제: {PLAN_LABEL.get(a.plan, a.plan)}"
            + (f" ({a.students}명)" if a.students else "") + f"\n담당자: {a.contact_name} {a.contact_title}\n\n"
            f"연락처와 자세한 내용은 최종관리자 화면 → 이용권 신청에서 확인하세요.\n{mailer.site_url()}/super/applications")
    log = MailLog(kind="account", subject=f"이용권 신청: {a.school_name}"[:200], recipients=len(targets))
    db.add(log)
    db.commit()
    mailer.send_many_later(log.id, targets, f"[준비해] 이용권 신청 — {a.school_name}", body)


# ── 학교 관리자: 우리 학교 이용권 ──────────────────────────────

@router.get("/school/license")
def my_school_license(db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    s = db.get(School, m.school_id)
    last = (db.query(LicenseApplication).filter(LicenseApplication.school_id == s.id)
            .order_by(LicenseApplication.id.desc()).first())
    return {**school_license_out(db, s), "school": s.name,
            "last_application": ({"status": STATUSES.get(last.status, last.status),
                                  "created_at": last.created_at.isoformat()} if last else None)}


# ── 최종관리자 ────────────────────────────────────────────────

@router.get("/super/license-settings")
def get_settings(db: Session = Depends(get_db), m: Member = Depends(require_super)):
    return {"pricing": pricing(db), "features": features(db),
            "feature_list": [{"key": k, "name": n, "desc": d} for k, n, d in FEATURES]}


class SettingsIn(BaseModel):
    pricing: Optional[dict] = None
    features: Optional[dict] = None


@router.put("/super/license-settings")
def put_settings(p: SettingsIn, db: Session = Depends(get_db), m: Member = Depends(require_super)):
    if p.pricing is not None:
        save_pricing(db, p.pricing, m.name)
    if p.features is not None:
        save_features(db, p.features, m.name)
    return get_settings(db, m)


def application_out(db: Session, a: LicenseApplication) -> dict:
    s = db.get(School, a.school_id) if a.school_id else None
    return {
        "id": a.id, "udj_school_id": a.udj_school_id, "school_id": a.school_id, "school_name": a.school_name,
        "region": a.region, "contact_name": a.contact_name, "contact_title": a.contact_title,
        "contact_phone": a.contact_phone, "contact_email": a.contact_email,
        "plan": a.plan, "plan_label": PLAN_LABEL.get(a.plan, a.plan), "students": a.students,
        "start_wish": a.start_wish.isoformat() if a.start_wish else None, "amount": a.amount, "memo": a.memo,
        "status": a.status, "status_label": STATUSES.get(a.status, a.status), "admin_note": a.admin_note,
        "handled_by": a.handled_by, "created_at": a.created_at.isoformat(),
        "updated_at": a.updated_at.isoformat() if a.updated_at else None,
        "school": ({"id": s.id, "name": s.name, **school_license_out(db, s)} if s else None),
    }


@router.get("/super/applications")
def list_applications(db: Session = Depends(get_db), m: Member = Depends(require_super)):
    rows = db.query(LicenseApplication).order_by(LicenseApplication.id.desc()).all()
    return {"applications": [application_out(db, a) for a in rows], "statuses": STATUSES}


class AppEdit(BaseModel):
    status: Optional[str] = None
    admin_note: Optional[str] = None
    amount: Optional[int] = None
    school_id: Optional[int] = None


@router.patch("/super/applications/{aid}")
def edit_application(aid: int, p: AppEdit, db: Session = Depends(get_db), m: Member = Depends(require_super)):
    a = db.get(LicenseApplication, aid)
    if not a:
        raise HTTPException(status_code=404, detail="신청을 찾을 수 없습니다.")
    if p.status is not None:
        if p.status not in STATUSES:
            raise HTTPException(status_code=400, detail="상태를 다시 골라 주세요.")
        if p.status == "done" and not (p.school_id or a.school_id):
            raise HTTPException(status_code=400, detail="개통할 학교가 정해지지 않았어요. '학교 등록' 또는 '이용권 열기'로 개통해 주세요.")
        a.status = p.status
    if p.admin_note is not None:
        a.admin_note = p.admin_note.strip()[:2000]
    if p.amount is not None:
        a.amount = max(0, int(p.amount))
    if p.school_id is not None:
        if not db.get(School, p.school_id):
            raise HTTPException(status_code=400, detail="학교를 찾을 수 없습니다.")
        a.school_id = p.school_id
    a.handled_by, a.updated_at = m.name, datetime.utcnow()
    db.commit()
    return application_out(db, a)


class OpenIn(BaseModel):
    start: Optional[str] = None     # 비우면 지금 이용권이 끝난 다음 날(없으면 오늘)


@router.post("/super/applications/{aid}/open")
def open_license(aid: int, p: OpenIn, db: Session = Depends(get_db), m: Member = Depends(require_super)):
    """이미 준비해에 있는 학교의 이용권을 연다(연장). 새 학교는 '학교 등록'으로 연다."""
    a = db.get(LicenseApplication, aid)
    if not a:
        raise HTTPException(status_code=404, detail="신청을 찾을 수 없습니다.")
    s = db.get(School, a.school_id) if a.school_id else None
    if not s:
        raise HTTPException(status_code=400, detail="아직 준비해에 없는 학교예요. '학교 등록'으로 개통해 주세요.")
    start = parse_date(p.start)
    if not start:
        state = license_state(s)
        start = (s.period_end + timedelta(days=1)) if state in ("active", "scheduled") and s.period_end else date.today()
    new_start, new_end = period_for(db, start)
    # 이어지는 연장이면 시작일은 원래 것을 둔다(이용 중 학교의 시작일이 미래로 바뀌어 '시작 전'이 되지 않게)
    if license_state(s) == "active" and s.period_start and s.period_end and new_start == s.period_end + timedelta(days=1):
        new_start = s.period_start
    s.period_start, s.period_end = new_start, new_end
    s.plan = a.plan
    s.seats = a.students if a.plan == "per_student" else None
    a.status, a.handled_by, a.updated_at = "done", m.name, datetime.utcnow()
    db.commit()
    return application_out(db, a)


class SchoolLicenseIn(BaseModel):
    plan: Optional[str] = None
    seats: Optional[int] = None
    seats_clear: Optional[bool] = None


@router.patch("/super/schools/{school_id}/license")
def edit_school_license(school_id: int, p: SchoolLicenseIn, db: Session = Depends(get_db),
                        m: Member = Depends(require_super)):
    """학교 수정 화면에서 요금제·인원을 직접 고칠 때(기간은 기존 '학교 수정'의 이용 기간)."""
    s = db.get(School, school_id)
    if not s:
        raise HTTPException(status_code=404, detail="학교를 찾을 수 없습니다.")
    if p.plan is not None:
        if p.plan not in ("", "flat", "per_student"):
            raise HTTPException(status_code=400, detail="요금제를 다시 골라 주세요.")
        s.plan = p.plan
    if p.seats_clear or s.plan != "per_student":
        s.seats = None
    elif p.seats is not None:
        s.seats = max(1, int(p.seats))
    db.commit()
    return {"ok": True, **school_license_out(db, s)}
