"""학교 계정 발급 (2026-11-26).

협력사 '특성화고신문' 계정(강승구 선생님 등)이 다른 학교에 우리동네 직업계고·기록해·준비해
계정을 직접 나눠 줄 수 있게 하는 화면의 서버 쪽.

**학교 계정 하나로 세 서비스에 다 들어간다.** 계정의 원본은 UDJ(우리동네 직업계고)이고,
기록해는 UDJ 계정으로 로그인하면 저절로 들어가진다. 준비해만은 학교가 먼저 등록돼 있어야
학교 계정이 로그인된다(없으면 막힘). 그래서 발급은 두 단계다:

  1) UDJ partner API → 학교 계정(school-{학교ID}@udjschool.kr) 만들기 / 비밀번호 다시 정하기
  2) 준비해 내부 API → 학교 등록(처음이면)·학교 계정을 총괄로 연결(학교 코드는 만들지 않음)

두 서버 모두 공유 비밀키(PARTNER_SECRET)로만 열린다. 키는 이 프로세스 안에만 두고 브라우저에
내려보내지 않는다. 이용권(UDJ 플랜·기록해 좌석·준비해 기간 연장)은 여기서 주지 않는다 —
돈이 걸린 일이라 운영자가 따로 한다. 준비해는 처음 등록할 때만 이용 기간을 정한다.

누가 쓰나: 관리자, 그리고 소속 기업 이름이 WORK_SCHOOL_ISSUE_ORGS(기본 '특성화고신문')인
협업기업 계정.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .database import get_db
from .models import WorkOrg, WorkSchoolIssue, WorkUser
from .work import current_user, kst_str

router = APIRouter(prefix="/api/work/school-issue", tags=["school-issue"])


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name, "") or default).split("#", 1)[0].strip()


def _norm(s: str) -> str:
    return "".join((s or "").split())


def issuer_orgs() -> set:
    return {_norm(x) for x in _env("WORK_SCHOOL_ISSUE_ORGS", "특성화고신문").split(",") if _norm(x)}


SITES = [
    {"name": "우리동네 직업계고", "url": "https://udjschool.ggm.kr"},
    {"name": "기록해", "url": "https://diary.ggm.kr"},
    {"name": "준비해", "url": "https://readyhae.ggm.kr"},
]


def can_issue(db: Session, user: WorkUser) -> bool:
    if user.role == "admin":
        return True
    if user.role != "partner" or not user.org_id:
        return False
    org = db.get(WorkOrg, user.org_id)
    return bool(org and org.is_active and _norm(org.name) in issuer_orgs())


def issuer(user: WorkUser = Depends(current_user), db: Session = Depends(get_db)) -> WorkUser:
    if not can_issue(db, user):
        raise HTTPException(status_code=403, detail="학교 계정 발급 권한이 없습니다.")
    return user


# ─────────────────────────────────────────────────────────────────────────────
# 형제 서버 부르기
# ─────────────────────────────────────────────────────────────────────────────

def _call(base: str, method: str, path: str, body: Optional[dict] = None, params: Optional[dict] = None):
    secret = _env("PARTNER_SECRET")
    if not secret:
        raise HTTPException(status_code=503,
                            detail="계정 연동이 설정되지 않았습니다(work-backend/.env 의 PARTNER_SECRET).")
    url = base.rstrip("/") + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "X-Partner-Secret": secret, "Content-Type": "application/json", "User-Agent": "work-backend"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8") or "null")
    except urllib.error.HTTPError as e:
        detail = "요청을 처리하지 못했습니다."
        try:
            d = json.loads(e.read().decode("utf-8")).get("detail")
            if isinstance(d, str):
                detail = d
        except Exception:
            pass
        raise HTTPException(status_code=e.code if 400 <= e.code < 500 else 502, detail=detail)
    except (urllib.error.URLError, TimeoutError, OSError):
        raise HTTPException(status_code=503, detail="계정 서버에 연결하지 못했습니다. 잠시 후 다시 해 주세요.")


def udj(method: str, path: str, body: Optional[dict] = None, params: Optional[dict] = None):
    return _call(_env("UDJ_API_BASE", "http://127.0.0.1:8000") + "/api/partner", method, path, body, params)


def readyhae(method: str, path: str, body: Optional[dict] = None):
    return _call(_env("READYHAE_API_BASE", "http://127.0.0.1:8400") + "/api/internal/issue", method, path, body)


# ─────────────────────────────────────────────────────────────────────────────
# 화면이 부르는 것
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/access")
def access(user: WorkUser = Depends(current_user), db: Session = Depends(get_db)):
    """메뉴를 보여 줄지. 권한 없으면 ok=False(403 대신 — 메뉴 판단용)."""
    return {"ok": can_issue(db, user)}


@router.get("/schools")
def search(q: str = "", user: WorkUser = Depends(issuer)):
    q = (q or "").strip()
    if len(q) < 2:
        return []
    return udj("GET", "/readyhae/schools", params={"q": q[:40]})


@router.get("/schools/{udj_school_id}")
def school_detail(udj_school_id: int, user: WorkUser = Depends(issuer)):
    info = udj("GET", f"/issue/schools/{udj_school_id}")
    try:
        rh = readyhae("GET", f"/schools/{udj_school_id}")
    except HTTPException as e:
        rh = {"error": e.detail}
    default = next((a for a in info["accounts"] if a["email"] == info["default_email"]), None)
    today = date.today()
    return {
        "school": info["school"], "email": info["default_email"], "account": default,
        "other_accounts": [a for a in info["accounts"] if a["email"] != info["default_email"]],
        "readyhae": rh,
        "default_period": {"start": today.isoformat(), "end": date(today.year + 1, 12, 31).isoformat()},
        "sites": SITES,
    }


class IssueIn(BaseModel):
    # create: 새로 만들기 / reset: 비밀번호 다시 정하기 / keep: 계정 그대로 두고 준비해만 연결
    mode: str = Field(pattern="^(create|reset|keep)$")
    password: str = Field(default="", max_length=64)
    readyhae: bool = True
    period_start: Optional[str] = None
    period_end: Optional[str] = None
    majors: List[str] = []


@router.post("/schools/{udj_school_id}")
def issue(udj_school_id: int, body: IssueIn, user: WorkUser = Depends(issuer), db: Session = Depends(get_db)):
    info = udj("GET", f"/issue/schools/{udj_school_id}")
    school = info["school"]
    existing = next((a for a in info["accounts"] if a["email"] == info["default_email"]), None)

    if body.mode == "create" and existing:
        raise HTTPException(status_code=409, detail="이 학교 계정은 이미 있습니다. 화면을 새로 열어 주세요.")
    if body.mode in ("reset", "keep") and not existing:
        raise HTTPException(status_code=409, detail="이 학교 계정이 아직 없습니다. 화면을 새로 열어 주세요.")

    password = ""
    if body.mode == "keep":
        udj_user_id = existing["udj_user_id"]
    else:
        password = body.password.strip()
        if len(password) < 8:
            raise HTTPException(status_code=400, detail="비밀번호는 8자 이상으로 정해 주세요.")
        r = udj("POST", f"/issue/schools/{udj_school_id}/account",
                {"password": password, "reset_password": body.mode == "reset"})
        udj_user_id = r["profile"]["udj_user_id"]

    # 계정은 이미 만들어졌다. 준비해가 실패해도 기록은 남기고, 화면에 실패를 알린다.
    rh, rh_error = None, ""
    if body.readyhae:
        try:
            rh = readyhae("POST", "/schools", {
                "udj_school_id": udj_school_id, "udj_user_id": udj_user_id,
                "period_start": body.period_start, "period_end": body.period_end,
                "majors": body.majors, "by": user.name,
            })
        except HTTPException as e:
            rh_error = str(e.detail)

    log = WorkSchoolIssue(
        udj_school_id=udj_school_id, school_name=(school.get("name") or "")[:120],
        account_email=info["default_email"], action=body.mode,
        readyhae_registered=bool(rh and rh.get("created")),
        readyhae_code=(rh or {}).get("school_code", "") or "",
        note=(f"준비해 실패: {rh_error}" if rh_error else ("" if body.readyhae else "준비해 연결 안 함"))[:300],
        issued_by=user.id, issued_by_name=user.name[:60],
    )
    db.add(log)
    db.commit()
    return {
        "school": school, "email": info["default_email"], "password": password, "mode": body.mode,
        "readyhae": rh, "readyhae_error": rh_error, "sites": SITES,
    }


@router.get("/log")
def issue_log(user: WorkUser = Depends(issuer), db: Session = Depends(get_db)):
    """발급 기록. 관리자는 전부, 협업기업은 같은 회사 사람이 한 것만."""
    q = db.query(WorkSchoolIssue)
    if user.role != "admin":
        ids = [u.id for u in db.query(WorkUser).filter(WorkUser.org_id == user.org_id).all()]
        q = q.filter(WorkSchoolIssue.issued_by.in_(ids or [-1]))
    rows = q.order_by(WorkSchoolIssue.id.desc()).limit(100).all()
    return [{
        "id": r.id, "at": kst_str(r.created_at), "school_name": r.school_name, "udj_school_id": r.udj_school_id,
        "email": r.account_email, "action": r.action, "readyhae_registered": r.readyhae_registered,
        "readyhae_code": r.readyhae_code, "note": r.note, "by": r.issued_by_name,
    } for r in rows]
