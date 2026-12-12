"""관리자: 사용자·부서·역할·초대·세션·일괄 처리."""

import csv
import io
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core import rbac
from ..core.db import utcnow
from ..core.deps import Principal, client_ip, require, tenant_db
from ..core.errors import bad_request, conflict, forbidden, not_found
from ..core.security import hash_password, password_problem, random_token
from ..core.util import apply, audit, paginate
from ..models import (CourseInstructor, Curriculum, Department, Enrollment,
                      Invitation, PrivacyRequest, Role, User, UserDevice,
                      UserRole, UserSession)
from ..services import events
from ..services.privacy import anonymize_user
from ..services.tenants import role_by_key
from .auth import user_out

router = APIRouter(prefix="/api/admin", tags=["admin-org"])


def _get_user(db: Session, p: Principal, uid: int, perm: str = "user.read") -> User:
    u = db.get(User, uid)
    if u is None:
        raise not_found("사용자")
    if not p.can_for_user(perm, u):
        raise forbidden("담당 범위 밖의 사용자입니다.")
    return u


def _roles_of(db: Session, uid: int) -> list:
    return [{"id": ur.id, "role_id": ur.role_id, "key": ur.role.key, "name": ur.role.name, "scope": ur.role.scope,
             "department_id": ur.department_id}
            for ur in db.scalars(select(UserRole).where(UserRole.user_id == uid))]


# ── 사용자 ──────────────────────────────────────────────────
@router.get("/users")
def list_users(q: Optional[str] = None, status: Optional[str] = None, department_id: Optional[int] = None,
               role: Optional[str] = None, inactive_days: Optional[int] = None, sort: str = "-created_at",
               page: int = 1, size: int = 20,
               p: Principal = Depends(require("user.read")), db: Session = Depends(tenant_db)):
    stmt = select(User)
    f = p.user_filter("user.read")
    if f is not None:
        stmt = stmt.where(f)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(User.name.ilike(like), User.login_id.ilike(like), User.email.ilike(like),
                              User.employee_no.ilike(like)))
    if status:
        stmt = stmt.where(User.status == status)
    else:
        stmt = stmt.where(User.status != "withdrawn")
    if department_id:
        stmt = stmt.where(User.department_id == department_id)
    if role:
        stmt = stmt.where(User.id.in_(select(UserRole.user_id).join(Role).where(Role.key == role)))
    if inactive_days:
        cutoff = utcnow() - timedelta(days=inactive_days)
        stmt = stmt.where(or_(User.last_active_at.is_(None), User.last_active_at < cutoff))
    col = {"name": User.name, "created_at": User.created_at, "last_active_at": User.last_active_at,
           "login_id": User.login_id}.get(sort.lstrip("-"), User.created_at)
    stmt = stmt.order_by(col.desc() if sort.startswith("-") else col.asc(), User.id)
    res = paginate(db, stmt, page, size, mapper=user_out)
    for it in res["items"]:
        it["roles"] = _roles_of(db, it["id"])
    return res


class UserIn(BaseModel):
    login_id: str = Field(min_length=2, max_length=120, pattern=r"^[A-Za-z0-9._@-]+$")
    name: str = Field(min_length=1, max_length=100)
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(None, max_length=30)
    password: Optional[str] = Field(None, min_length=8, max_length=200)
    department_id: Optional[int] = None
    employee_no: Optional[str] = Field(None, max_length=60)
    job_title: Optional[str] = Field(None, max_length=100)
    roles: List[str] = ["learner"]


class UserPatch(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(None, max_length=30)
    department_id: Optional[int] = None
    employee_no: Optional[str] = Field(None, max_length=60)
    job_title: Optional[str] = Field(None, max_length=100)


def _check_dept_scope(p: Principal, dept_id: Optional[int], perm: str = "user.manage"):
    if p.scope_of(perm) == "department" and dept_id not in p.dept_ids:
        raise forbidden("담당 부서에만 배정할 수 있습니다.")


@router.post("/users")
def create_user(body: UserIn, request: Request, p: Principal = Depends(require("user.manage")), db: Session = Depends(tenant_db)):
    _check_dept_scope(p, body.department_id)
    if db.scalar(select(User.id).where(User.login_id == body.login_id)):
        raise conflict("이미 있는 아이디입니다.", "login_taken")
    tenant = db.info["tenant"]
    if tenant.max_users and (db.scalar(select(func.count()).select_from(User).where(User.status != "withdrawn")) or 0) >= tenant.max_users:
        raise forbidden("기관 사용자 수 한도에 도달했습니다.")
    temp = None
    if body.password:
        why = password_problem(body.password)
        if why:
            raise bad_request(why, "weak_password")
    else:
        temp = random_token(9)
    u = User(login_id=body.login_id, name=body.name, email=str(body.email) if body.email else None, phone=body.phone,
             department_id=body.department_id, employee_no=body.employee_no, job_title=body.job_title,
             password_hash=hash_password(body.password or temp))
    db.add(u)
    db.flush()
    _set_roles(db, p, u, body.roles)
    audit(db, p, "user.create", "user", u.id, f"사용자 등록 {u.login_id}", ip=client_ip(request))
    db.commit()
    out = user_out(u)
    if temp:
        out["temporary_password"] = temp  # 한 번만 보여 준다
    return out


def _set_roles(db: Session, p: Principal, u: User, keys: List[str], dept_for_scoped: Optional[int] = None):
    if any(k != "learner" for k in keys) and not p.can("role.manage"):
        raise forbidden("역할을 지정할 권한이 없습니다.")
    for k in keys:
        role = role_by_key(db, k)
        if role is None:
            raise bad_request(f"없는 역할입니다: {k}")
        exists = db.scalar(select(UserRole.id).where(UserRole.user_id == u.id, UserRole.role_id == role.id))
        if not exists:
            db.add(UserRole(user_id=u.id, role_id=role.id,
                            department_id=(dept_for_scoped or u.department_id) if role.scope == "department" else None))


@router.get("/users/{uid}")
def get_user(uid: int, p: Principal = Depends(require("user.read")), db: Session = Depends(tenant_db)):
    u = _get_user(db, p, uid)
    out = user_out(u)
    out["roles"] = _roles_of(db, uid)
    out["sessions"] = [{"id": s.id, "device_id": s.device_id, "ip": s.ip, "user_agent": s.user_agent,
                        "created_at": s.created_at, "last_seen_at": s.last_seen_at}
                       for s in db.scalars(select(UserSession).where(UserSession.user_id == uid, UserSession.revoked_at.is_(None),
                                                                     UserSession.expires_at > utcnow()))]
    out["devices"] = [{"id": d.id, "device_id": d.device_id, "label": d.label, "last_seen_at": d.last_seen_at,
                       "blocked": d.blocked} for d in db.scalars(select(UserDevice).where(UserDevice.user_id == uid))]
    out["enrollments"] = [{"id": e.id, "curriculum_id": e.curriculum_id, "course_id": e.course_id, "status": e.status,
                           "progress": e.progress, "due_at": e.due_at}
                          for e in db.scalars(select(Enrollment).where(Enrollment.user_id == uid))]
    return out


@router.patch("/users/{uid}")
def update_user(uid: int, body: UserPatch, request: Request, p: Principal = Depends(require("user.manage")),
                db: Session = Depends(tenant_db)):
    u = _get_user(db, p, uid, "user.manage")
    data = body.model_dump(exclude_unset=True)
    if "email" in data and data["email"]:
        data["email"] = str(data["email"])
    if "department_id" in data:
        _check_dept_scope(p, data["department_id"])
    changes = apply(u, data, data.keys())
    audit(db, p, "user.update", "user", u.id, f"사용자 정보 변경 {u.login_id}", changes, ip=client_ip(request))
    db.commit()
    return user_out(u)


class StatusIn(BaseModel):
    status: str = Field(pattern="^(active|suspended)$")
    reason: Optional[str] = Field(None, max_length=300)


@router.post("/users/{uid}/status")
def set_status(uid: int, body: StatusIn, request: Request, p: Principal = Depends(require("user.manage")),
               db: Session = Depends(tenant_db)):
    u = _get_user(db, p, uid, "user.manage")
    if u.id == p.id:
        raise bad_request("자기 계정은 정지할 수 없습니다.")
    if u.status == "withdrawn":
        raise bad_request("탈퇴한 계정은 복구할 수 없습니다.")
    before = u.status
    u.status = body.status
    if body.status == "suspended":
        _revoke_all(db, u.id, "forced")
    audit(db, p, "user.status", "user", u.id, f"계정 {('정지' if body.status == 'suspended' else '복구')}: {body.reason or ''}",
          {"status": [before, body.status]}, ip=client_ip(request))
    db.commit()
    return user_out(u)


def _revoke_all(db: Session, uid: int, reason: str) -> int:
    n = 0
    for s in db.scalars(select(UserSession).where(UserSession.user_id == uid, UserSession.revoked_at.is_(None))):
        s.revoked_at, s.revoke_reason = utcnow(), reason
        n += 1
    return n


@router.post("/users/{uid}/force-logout")
def force_logout(uid: int, request: Request, p: Principal = Depends(require("user.manage")), db: Session = Depends(tenant_db)):
    u = _get_user(db, p, uid, "user.manage")
    n = _revoke_all(db, u.id, "forced")
    audit(db, p, "user.force_logout", "user", u.id, f"강제 로그아웃 {n}건", ip=client_ip(request))
    db.commit()
    return {"revoked": n}


@router.post("/users/{uid}/reset-password")
def reset_password(uid: int, request: Request, p: Principal = Depends(require("user.manage")), db: Session = Depends(tenant_db)):
    u = _get_user(db, p, uid, "user.manage")
    temp = random_token(9)
    u.password_hash = hash_password(temp)
    u.failed_logins, u.locked_until = 0, None
    _revoke_all(db, u.id, "password_reset")
    audit(db, p, "user.reset_password", "user", u.id, "임시 비밀번호 발급", ip=client_ip(request))
    db.commit()
    return {"temporary_password": temp}


class DeviceIn(BaseModel):
    blocked: Optional[bool] = None
    remove: bool = False


@router.post("/users/{uid}/devices/{did}")
def manage_device(uid: int, did: int, body: DeviceIn, p: Principal = Depends(require("user.manage")),
                  db: Session = Depends(tenant_db)):
    _get_user(db, p, uid, "user.manage")
    d = db.get(UserDevice, did)
    if not d or d.user_id != uid:
        raise not_found("기기")
    if body.remove:
        db.delete(d)
    elif body.blocked is not None:
        d.blocked = body.blocked
    audit(db, p, "user.device", "user", uid, f"기기 {'삭제' if body.remove else ('차단' if body.blocked else '차단 해제')}")
    db.commit()
    return {"ok": True}


class RoleAssignIn(BaseModel):
    role_key: str
    department_id: Optional[int] = None


@router.post("/users/{uid}/roles")
def add_role(uid: int, body: RoleAssignIn, request: Request, p: Principal = Depends(require("role.manage")),
             db: Session = Depends(tenant_db)):
    u = _get_user(db, p, uid, "user.read")
    role = role_by_key(db, body.role_key)
    if role is None:
        raise not_found("역할")
    dept = body.department_id if role.scope == "department" else None
    if role.scope == "department" and not (dept or u.department_id):
        raise bad_request("부서 관리자 역할에는 담당 부서가 필요합니다.")
    if not db.scalar(select(UserRole.id).where(UserRole.user_id == uid, UserRole.role_id == role.id,
                                               UserRole.department_id == (dept or (u.department_id if role.scope == "department" else None)))):
        db.add(UserRole(user_id=uid, role_id=role.id, department_id=(dept or u.department_id) if role.scope == "department" else None))
    audit(db, p, "role.assign", "user", uid, f"역할 부여 {role.name}", ip=client_ip(request))
    db.commit()
    return {"roles": _roles_of(db, uid)}


@router.delete("/users/{uid}/roles/{urid}")
def remove_role(uid: int, urid: int, request: Request, p: Principal = Depends(require("role.manage")),
                db: Session = Depends(tenant_db)):
    ur = db.get(UserRole, urid)
    if not ur or ur.user_id != uid:
        raise not_found("역할 배정")
    if uid == p.id and ur.role.key == "tenant_admin":
        raise bad_request("자기 자신의 기관 관리자 역할은 지울 수 없습니다.")
    name = ur.role.name
    db.delete(ur)
    audit(db, p, "role.revoke", "user", uid, f"역할 회수 {name}", ip=client_ip(request))
    db.commit()
    return {"roles": _roles_of(db, uid)}


# ── 일괄 처리 ───────────────────────────────────────────────
BULK_COLUMNS = ["login_id", "name", "email", "phone", "department_code", "employee_no", "job_title", "role", "password"]
KOREAN_HEADERS = {"아이디": "login_id", "이름": "name", "이메일": "email", "전화번호": "phone", "부서코드": "department_code",
                  "사번": "employee_no", "직책": "job_title", "역할": "role", "비밀번호": "password"}


def _read_table(upload: UploadFile) -> List[dict]:
    raw = upload.file.read(10 * 1024 * 1024 + 1)
    if len(raw) > 10 * 1024 * 1024:
        raise bad_request("파일이 10MB 를 넘습니다.")
    name = (upload.filename or "").lower()
    rows = []
    if name.endswith(".xlsx"):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        ws = wb.worksheets[0]
        it = ws.iter_rows(values_only=True)
        header = [str(h or "").strip() for h in next(it, [])]
        for r in it:
            if any(v not in (None, "") for v in r):
                rows.append({header[i]: ("" if v is None else str(v).strip()) for i, v in enumerate(r) if i < len(header)})
    else:
        text = None
        for enc in ("utf-8-sig", "cp949"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise bad_request("CSV 글자 인코딩을 읽을 수 없습니다(UTF-8 또는 CP949).")
        rows = [{(k or "").strip(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(io.StringIO(text))]
    return [{KOREAN_HEADERS.get(k, k): v for k, v in r.items()} for r in rows]


@router.post("/users/bulk")
def bulk_users(request: Request, file: UploadFile = File(...), mode: str = Form("create"), dry_run: bool = Form(True),
               curriculum_id: Optional[int] = Form(None),
               p: Principal = Depends(require("user.manage")), db: Session = Depends(tenant_db)):
    """CSV·XLSX 로 회원 일괄 등록(create)·수정(update)·비활성화(deactivate).
    dry_run=true 면 저장하지 않고 행별 검사 결과만 돌려준다."""
    if mode not in ("create", "update", "deactivate"):
        raise bad_request("mode 는 create, update, deactivate 중 하나입니다.")
    rows = _read_table(file)
    if not rows:
        raise bad_request("데이터 행이 없습니다.")
    if len(rows) > 5000:
        raise bad_request("한 번에 5,000행까지 처리할 수 있습니다.")
    depts = {d.code: d for d in db.scalars(select(Department)) if d.code}
    existing = {u.login_id: u for u in db.scalars(select(User))}
    emails = {(u.email or "").lower() for u in existing.values() if u.email}
    seen, results, ok, fail = set(), [], 0, 0
    temp_passwords = []
    cur = db.get(Curriculum, curriculum_id) if curriculum_id else None
    for i, r in enumerate(rows, start=2):
        errs = []
        lid = (r.get("login_id") or "").strip()
        if not lid:
            errs.append("아이디가 비었습니다")
        if lid in seen:
            errs.append("파일 안에서 아이디가 중복됩니다")
        seen.add(lid)
        dept = None
        if r.get("department_code"):
            dept = depts.get(r["department_code"])
            if dept is None:
                errs.append(f"없는 부서코드 {r['department_code']}")
        if dept and p.scope_of("user.manage") == "department" and dept.id not in p.dept_ids:
            errs.append("담당 부서가 아닙니다")
        u = existing.get(lid)
        if mode == "create":
            if u:
                errs.append("이미 있는 아이디입니다(중복 사용자)")
            if not r.get("name"):
                errs.append("이름이 비었습니다")
            em = (r.get("email") or "").lower()
            if em and em in emails:
                errs.append("이미 쓰는 이메일입니다(중복 사용자)")
            if r.get("password") and password_problem(r["password"]):
                errs.append(password_problem(r["password"]))
            role_key = r.get("role") or "learner"
            if role_key not in rbac.DEFAULT_ROLES and not role_by_key(db, role_key):
                errs.append(f"없는 역할 {role_key}")
            if role_key != "learner" and not p.can("role.manage"):
                errs.append("역할을 지정할 권한이 없습니다")
        else:
            if not u:
                errs.append("없는 아이디입니다")
            elif not p.can_for_user("user.manage", u):
                errs.append("담당 범위 밖의 사용자입니다")
        if errs:
            fail += 1
            results.append({"row": i, "login_id": lid, "ok": False, "errors": errs})
            continue
        ok += 1
        results.append({"row": i, "login_id": lid, "ok": True, "errors": []})
        if dry_run:
            continue
        if mode == "create":
            temp = r.get("password") or random_token(9)
            u = User(login_id=lid, name=r["name"], email=r.get("email") or None, phone=r.get("phone") or None,
                     department_id=dept.id if dept else None, employee_no=r.get("employee_no") or None,
                     job_title=r.get("job_title") or None, password_hash=hash_password(temp))
            db.add(u)
            db.flush()
            _set_roles(db, p, u, [r.get("role") or "learner"])
            if not r.get("password"):
                temp_passwords.append({"login_id": lid, "temporary_password": temp})
            existing[lid] = u
            if u.email:
                emails.add(u.email.lower())
        elif mode == "update":
            data = {k: r[k] for k in ("name", "email", "phone", "employee_no", "job_title") if r.get(k)}
            if dept:
                data["department_id"] = dept.id
            apply(u, data, data.keys())
        else:
            u.status = "suspended"
            _revoke_all(db, u.id, "forced")
        if cur and mode != "deactivate":
            _enroll(db, p, u.id, cur, None, "bulk")
    if not dry_run:
        audit(db, p, f"user.bulk_{mode}", "user", None, f"일괄 {mode}: 성공 {ok}, 실패 {fail}", ip=client_ip(request))
        db.commit()
    return {"dry_run": dry_run, "mode": mode, "total": len(rows), "success": ok, "failed": fail, "rows": results,
            "temporary_passwords": temp_passwords}


@router.get("/users-template.csv")
def bulk_template(p: Principal = Depends(require("user.manage"))):
    from fastapi.responses import Response
    body = "﻿" + ",".join(["아이디", "이름", "이메일", "전화번호", "부서코드", "사번", "직책", "역할", "비밀번호"]) + "\n" \
           "hong01,홍길동,hong@example.com,010-1234-5678,SALES,1001,대리,learner,\n"
    return Response(body, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=users-template.csv"})


def _enroll(db: Session, p: Principal, uid: int, cur: Curriculum, due_at: Optional[datetime], source: str) -> Optional[Enrollment]:
    en = db.scalar(select(Enrollment).where(Enrollment.user_id == uid, Enrollment.curriculum_id == cur.id))
    if en:
        if en.status == "canceled":
            en.status = "not_started"
        if due_at:
            en.due_at = due_at
        return None
    due = due_at or ((utcnow() + timedelta(days=cur.default_due_days)) if cur.default_due_days else cur.end_at)
    en = Enrollment(user_id=uid, curriculum_id=cur.id, source=source, assigned_by=p.id, due_at=due, starts_at=cur.start_at)
    db.add(en)
    db.flush()
    events.enrollment_assigned(db, en, cur.title)
    return en


# ── 부서·팀 ─────────────────────────────────────────────────
class DeptIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    parent_id: Optional[int] = None
    kind: str = Field("department", pattern="^(department|team)$")
    code: Optional[str] = Field(None, max_length=60)
    sort: int = 0


@router.get("/departments")
def list_departments(p: Principal = Depends(require("user.read", "dept.manage", "analytics.read")),
                     db: Session = Depends(tenant_db)):
    counts = dict(db.execute(select(User.department_id, func.count()).where(User.status == "active")
                             .group_by(User.department_id)).all())
    managers = {}
    for ur in db.scalars(select(UserRole).join(Role).where(Role.scope == "department")):
        managers.setdefault(ur.department_id, []).append(ur.user_id)
    rows = db.scalars(select(Department).order_by(Department.sort, Department.name)).all()
    return {"items": [{"id": d.id, "name": d.name, "parent_id": d.parent_id, "kind": d.kind, "code": d.code, "sort": d.sort,
                       "members": counts.get(d.id, 0), "manager_ids": managers.get(d.id, [])} for d in rows]}


@router.post("/departments")
def create_department(body: DeptIn, p: Principal = Depends(require("dept.manage")), db: Session = Depends(tenant_db)):
    if body.parent_id and not db.get(Department, body.parent_id):
        raise not_found("상위 부서")
    if body.code and db.scalar(select(Department.id).where(Department.code == body.code)):
        raise conflict("이미 있는 부서코드입니다.")
    d = Department(**body.model_dump())
    db.add(d)
    db.flush()
    audit(db, p, "dept.create", "department", d.id, f"부서 생성 {d.name}")
    db.commit()
    return {"id": d.id}


@router.patch("/departments/{did}")
def update_department(did: int, body: DeptIn, p: Principal = Depends(require("dept.manage")), db: Session = Depends(tenant_db)):
    d = db.get(Department, did)
    if d is None:
        raise not_found("부서")
    data = body.model_dump(exclude_unset=True)
    # 자기 자신이나 자기 하위 부서를 상위로 두면 순환이 생긴다
    pid = data.get("parent_id")
    while pid:
        if pid == did:
            raise bad_request("하위 부서를 상위 부서로 지정할 수 없습니다.")
        pid = db.get(Department, pid).parent_id if db.get(Department, pid) else None
    changes = apply(d, data, data.keys())
    audit(db, p, "dept.update", "department", d.id, f"부서 수정 {d.name}", changes)
    db.commit()
    return {"ok": True}


@router.delete("/departments/{did}")
def delete_department(did: int, p: Principal = Depends(require("dept.manage")), db: Session = Depends(tenant_db)):
    d = db.get(Department, did)
    if d is None:
        raise not_found("부서")
    if db.scalar(select(func.count()).select_from(User).where(User.department_id == did, User.status != "withdrawn")):
        raise conflict("소속 사용자가 있는 부서는 지울 수 없습니다. 먼저 사용자를 옮기세요.")
    if db.scalar(select(Department.id).where(Department.parent_id == did)):
        raise conflict("하위 부서가 있는 부서는 지울 수 없습니다.")
    audit(db, p, "dept.delete", "department", did, f"부서 삭제 {d.name}")
    db.delete(d)
    db.commit()
    return {"ok": True}


# ── 역할 ────────────────────────────────────────────────────
class RoleIn(BaseModel):
    key: str = Field(min_length=2, max_length=60, pattern=r"^[a-z0-9_]+$")
    name: str = Field(min_length=1, max_length=120)
    scope: str = Field("tenant", pattern="^(tenant|department|own_courses)$")
    permissions: List[str] = []


@router.get("/roles")
def list_roles(p: Principal = Depends(require("role.manage", "user.read")), db: Session = Depends(tenant_db)):
    counts = dict(db.execute(select(UserRole.role_id, func.count()).group_by(UserRole.role_id)).all())
    return {"permissions": rbac.PERMISSIONS,
            "items": [{"id": r.id, "key": r.key, "name": r.name, "scope": r.scope, "system": r.system,
                       "permissions": r.permissions, "members": counts.get(r.id, 0)}
                      for r in db.scalars(select(Role).order_by(Role.id))]}


@router.post("/roles")
def create_role(body: RoleIn, p: Principal = Depends(require("role.manage")), db: Session = Depends(tenant_db)):
    bad = set(body.permissions) - rbac.ALL
    if bad:
        raise bad_request(f"없는 권한: {', '.join(sorted(bad))}")
    if role_by_key(db, body.key):
        raise conflict("이미 있는 역할 키입니다.")
    r = Role(key=body.key, name=body.name, scope=body.scope, permissions=sorted(set(body.permissions)))
    db.add(r)
    db.flush()
    audit(db, p, "role.create", "role", r.id, f"역할 생성 {r.name}", {"permissions": r.permissions})
    db.commit()
    return {"id": r.id}


@router.patch("/roles/{rid}")
def update_role(rid: int, body: RoleIn, p: Principal = Depends(require("role.manage")), db: Session = Depends(tenant_db)):
    r = db.get(Role, rid)
    if r is None:
        raise not_found("역할")
    bad = set(body.permissions) - rbac.ALL
    if bad:
        raise bad_request(f"없는 권한: {', '.join(sorted(bad))}")
    if r.key == "tenant_admin" and "role.manage" not in body.permissions:
        raise bad_request("기관 관리자 역할에서 역할 관리 권한을 뺄 수 없습니다(관리 불능 방지).")
    changes = apply(r, {"name": body.name, "scope": body.scope if not r.system else r.scope,
                        "permissions": sorted(set(body.permissions))}, ["name", "scope", "permissions"])
    audit(db, p, "role.update", "role", r.id, f"역할 권한 변경 {r.name}", changes)
    db.commit()
    return {"ok": True}


@router.delete("/roles/{rid}")
def delete_role(rid: int, p: Principal = Depends(require("role.manage")), db: Session = Depends(tenant_db)):
    r = db.get(Role, rid)
    if r is None:
        raise not_found("역할")
    if r.system:
        raise bad_request("기본 역할은 지울 수 없습니다.")
    audit(db, p, "role.delete", "role", r.id, f"역할 삭제 {r.name}")
    db.delete(r)
    db.commit()
    return {"ok": True}


# ── 초대 ────────────────────────────────────────────────────
class InviteIn(BaseModel):
    email: Optional[EmailStr] = None
    role_key: str = "learner"
    department_id: Optional[int] = None
    curriculum_ids: List[int] = []
    max_uses: int = Field(1, ge=1, le=10000)
    expires_days: Optional[int] = Field(14, ge=1, le=365)
    send_email: bool = False


@router.get("/invitations")
def list_invitations(page: int = 1, size: int = 20, p: Principal = Depends(require("user.manage")),
                     db: Session = Depends(tenant_db)):
    from ..core.util import to_dict
    from ..services.tenants import tenant_url
    base = tenant_url(db, db.info["tenant"], "/signup?code=")   # 공용 주소면 ?tenant= 까지 붙은 링크
    def out(inv):
        d = to_dict(inv)
        d["link"] = base.replace("code=", f"code={inv.code}", 1)
        return d
    return paginate(db, select(Invitation).order_by(Invitation.id.desc()), page, size, mapper=out)


@router.post("/invitations")
def create_invitation(body: InviteIn, p: Principal = Depends(require("user.manage")), db: Session = Depends(tenant_db)):
    if body.role_key != "learner" and not p.can("role.manage"):
        raise forbidden("학습자가 아닌 역할로 초대하려면 역할 관리 권한이 필요합니다.")
    if not role_by_key(db, body.role_key):
        raise bad_request("없는 역할입니다.")
    _check_dept_scope(p, body.department_id) if p.scope_of("user.manage") == "department" else None
    inv = Invitation(code=random_token(10), email=str(body.email) if body.email else None, role_key=body.role_key,
                     department_id=body.department_id, curriculum_ids=body.curriculum_ids, max_uses=body.max_uses,
                     expires_at=utcnow() + timedelta(days=body.expires_days) if body.expires_days else None, created_by=p.id)
    db.add(inv)
    db.flush()
    from ..services.tenants import tenant_url
    link = tenant_url(db, db.info["tenant"], f"/signup?code={inv.code}")
    audit(db, p, "invitation.create", "invitation", inv.id, f"초대 생성 ({body.role_key}, {body.max_uses}회)")
    if body.send_email and inv.email:
        from ..models import NotificationDelivery
        db.add(NotificationDelivery(user_id=None, channel="email", template_key="user.invite", dedupe_key=f"invite:{inv.id}",
                                    to_address=inv.email, subject=f"{db.info['tenant'].name} 초대",
                                    body=f"아래 주소에서 가입해 주세요.\n{link}", scheduled_at=utcnow()))
    db.commit()
    return {"id": inv.id, "code": inv.code, "link": link}


@router.delete("/invitations/{iid}")
def revoke_invitation(iid: int, p: Principal = Depends(require("user.manage")), db: Session = Depends(tenant_db)):
    inv = db.get(Invitation, iid)
    if inv is None:
        raise not_found("초대")
    inv.revoked = True
    audit(db, p, "invitation.revoke", "invitation", iid, "초대 취소")
    db.commit()
    return {"ok": True}


# ── 개인정보 요청 처리 ──────────────────────────────────────
@router.get("/privacy-requests")
def privacy_requests(status: Optional[str] = "pending", p: Principal = Depends(require("user.manage")),
                     db: Session = Depends(tenant_db)):
    stmt = select(PrivacyRequest).order_by(PrivacyRequest.id.desc())
    if status:
        stmt = stmt.where(PrivacyRequest.status == status)
    return {"items": [{"id": r.id, "user_id": r.user_id, "kind": r.kind, "status": r.status, "note": r.note,
                       "created_at": r.created_at} for r in db.scalars(stmt.limit(200))]}


class PrivacyHandleIn(BaseModel):
    action: str = Field(pattern="^(approve|reject)$")
    note: Optional[str] = Field(None, max_length=1000)


@router.post("/privacy-requests/{rid}")
def handle_privacy(rid: int, body: PrivacyHandleIn, request: Request, p: Principal = Depends(require("user.manage")),
                   db: Session = Depends(tenant_db)):
    r = db.get(PrivacyRequest, rid)
    if r is None or r.status != "pending":
        raise not_found("요청")
    if body.action == "approve" and r.kind == "delete":
        anonymize_user(db, db.get(User, r.user_id))
    r.status = "done" if body.action == "approve" else "rejected"
    r.handled_by, r.handled_at, r.note = p.id, utcnow(), body.note or r.note
    audit(db, p, "privacy.handle", "user", r.user_id, f"개인정보 {r.kind} 요청 {r.status}", ip=client_ip(request))
    db.commit()
    return {"ok": True}
