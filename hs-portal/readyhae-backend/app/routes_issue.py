"""우리업무(workwoori) 학교 계정 발급 창구 (2026-11-26).

협력사(특성화고신문) 담당자가 우리업무 화면에서 학교 계정을 발급하면, 우리업무 서버가
이 창구를 불러 준비해에 학교를 등록하고 그 학교 계정(UDJ role=school)을 총괄로 붙인다.
브라우저는 부르지 않는다 — UDJ partner API 와 같은 공유 비밀키(PARTNER_SECRET)로만 열린다.

하는 일은 최종관리자가 손으로 하던 등록(2026-11-19 진경여고·제천산업고, 11-25 경주디자인고)과 같다:
학교 등록(UDJ 학교 정보·학과) → 학교 계정을 총괄로 연결.
학교 코드는 여기서 만들지 않는다(2026-11-26 사용자 결정) — 총괄이 학교 관리 '회원 관리'를 열면 저절로 생긴다.
이미 등록된 학교는 이용 기간·학과를 건드리지 않고 학교 계정만 연결한다.
"""

import hmac
import secrets
from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from . import udj
from .common import parse_date
from .content import guess_content
from .database import get_db
from .models import ContentSet, Major, Member, School
from .public_data import fetch_school
from .routes_auth import link_school_account, new_member
from .routes_school import apply_public


def require_issuer(x_partner_secret: Optional[str] = Header(None)) -> None:
    secret = udj.partner_secret()
    if not secret:
        raise HTTPException(status_code=503, detail="연동이 설정되지 않았습니다.")
    if not x_partner_secret or not hmac.compare_digest(x_partner_secret, secret):
        raise HTTPException(status_code=401, detail="연동 인증에 실패했습니다.")


router = APIRouter(prefix="/api/internal/issue", tags=["issue"], dependencies=[Depends(require_issuer)])

PREFIX_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"


def _new_prefix(db: Session) -> str:
    """학교 코드 접두어(영문 대문자 3글자). 손으로 정하던 것(JKG·GJD 등)과 겹치지 않게 무작위로."""
    taken = {p for (p,) in db.query(School.code_prefix).all()}
    for _ in range(200):
        p = "".join(secrets.choice(PREFIX_LETTERS) for _ in range(3))
        if p not in taken:
            return p
    raise HTTPException(status_code=500, detail="학교 코드 접두어를 만들지 못했습니다. 다시 시도해주세요.")


def _status(db: Session, school: Optional[School]) -> dict:
    if not school:
        return {"registered": False}
    chief = (db.query(Member).filter(Member.school_id == school.id, Member.role == "teacher",
                                     Member.is_chief.is_(True)).first())
    majors = db.query(Major).filter(Major.school_id == school.id).order_by(Major.order).all()
    return {
        "registered": True, "school_id": school.id, "name": school.name,
        "period_start": school.period_start.isoformat() if school.period_start else None,
        "period_end": school.period_end.isoformat() if school.period_end else None,
        "majors": [m.name for m in majors],
        "chief": {"email": chief.email, "name": chief.name, "udj_user_id": chief.udj_user_id} if chief else None,
    }


@router.get("/schools/{udj_school_id}")
def issue_status(udj_school_id: int, db: Session = Depends(get_db)):
    """준비해에 등록됐는지와, 등록 전이면 UDJ 에 있는 학과(등록 때 넣을 후보)."""
    school = db.query(School).filter(School.udj_school_id == udj_school_id).first()
    out = _status(db, school)
    if not school:
        try:
            out["majors_hint"] = list(udj.school_public(udj_school_id).get("departments") or [])
        except HTTPException:
            out["majors_hint"] = []
    return out


class ProvisionIn(BaseModel):
    udj_school_id: int
    udj_user_id: int                 # 학교 계정(UDJ role=school)
    period_start: Optional[str] = None
    period_end: Optional[str] = None
    majors: List[str] = []
    by: str = ""                     # 발급한 사람(우리업무 이름) — 학교 코드 만든 사람으로 남긴다


@router.post("/schools")
def provision(p: ProvisionIn, db: Session = Depends(get_db)):
    profile = udj.fetch_profile(p.udj_user_id)
    if not profile:
        raise HTTPException(status_code=404, detail="학교 계정을 찾을 수 없습니다.")
    if profile.get("role") != "school" or profile.get("school_id") != p.udj_school_id:
        raise HTTPException(status_code=400, detail="이 학교의 학교 계정이 아닙니다.")

    by = (p.by or "우리업무")[:40]
    school = db.query(School).filter(School.udj_school_id == p.udj_school_id).first()
    created = False
    if not school:
        start = parse_date(p.period_start) or date.today()
        end = parse_date(p.period_end)
        if not end:
            raise HTTPException(status_code=400, detail="준비해 이용 기간 끝 날짜를 정해주세요.")
        if end < start:
            raise HTTPException(status_code=400, detail="이용 기간 끝이 시작보다 빠릅니다.")
        names = []
        for n in p.majors:
            n = (n or "").strip()[:60]
            if n and n not in names:
                names.append(n)
        if not names:
            raise HTTPException(status_code=400, detail="학과를 하나 이상 넣어주세요.")
        data = fetch_school(p.udj_school_id)
        keys = {c.key for c in db.query(ContentSet).all()}
        school = School(udj_school_id=p.udj_school_id, name=(data.get("name") or profile.get("school_name") or "")[:80],
                        field="", period_start=start, period_end=end, code_prefix=_new_prefix(db),
                        basic={}, disclosure={}, edits={}, plan="", seats=None)
        if not school.name:
            raise HTTPException(status_code=400, detail="학교 이름을 알 수 없습니다.")
        db.add(school)
        db.flush()
        for i, n in enumerate(names):
            k = guess_content(n)
            db.add(Major(school_id=school.id, name=n, content_key=k if k in keys else "", order=i))
        db.commit()
        apply_public(db, school, data)
        db.commit()
        created = True

    m = db.query(Member).filter(Member.udj_user_id == p.udj_user_id).first()
    if not m:
        m = new_member(profile, "student")
        db.add(m)
        db.commit()
        db.refresh(m)
    link_school_account(db, m, school)
    db.refresh(school)
    return {**_status(db, school), "created": created}


# ── 기록해가 묻는 '준비해에서 이 사람의 권한' (2026-11-29) ──────────────
# 준비해 최종관리자·총괄이 이메일로 넣은 선생님은 UDJ 에서는 학생 계정이라, 기록해가 UDJ 프로필만 보면
# 학생 화면을 띄웠다. 사용자 결정(2026-11-29): 권한은 플랫폼마다 따라간다 —
# 준비해 총괄 = 기록해 학교 관리자, 준비해 선생님 = 기록해 선생님.
# 기록해가 로그인·내 정보 갱신 때 이 창구로 묻는다(UDJ role 은 그대로 둔다).
chief_router = APIRouter(prefix="/api/internal", tags=["internal"], dependencies=[Depends(require_issuer)])


@chief_router.get("/chief/{udj_user_id}")
def chief_of(udj_user_id: int, db: Session = Depends(get_db)):
    """이 UDJ 계정이 준비해 어느 학교의 총괄·선생님이면 그 학교의 UDJ 학교 ID.
    chief=총괄, teacher=선생님(총괄 포함). 둘 다 아니면 chief=false, teacher=false."""
    m = (db.query(Member).filter(Member.udj_user_id == udj_user_id, Member.role == "teacher",
                                 Member.is_active.is_(True)).first())
    school = db.get(School, m.school_id) if m and m.school_id else None
    if not school or not school.udj_school_id:
        return {"chief": False, "teacher": False}
    return {"chief": bool(m.is_chief), "teacher": True, "udj_school_id": school.udj_school_id,
            "school_name": school.name}
