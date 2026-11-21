"""외부 연동: 연동 상태판·기관 API 키·인사 시스템 동기화·xAPI(LRS)·SCORM·LTI 1.3.

지원 범위(정직하게)
  SCORM 1.2 / 2004  패키지(zip) 올리기 → imsmanifest.xml 해석 → 실행(iframe) → 런타임 API(window.API /
                    API_1484_11)로 cmi 값을 받아 저장·완료 판정. ADL 적합성 테스트는 돌리지 않았다.
  xAPI              내부 LRS: 학습 사건을 문장으로 저장, /api/xapi/statements 로 넣기·조회. 외부 LRS 로 전달(설정 시).
  LTI 1.3           이 LMS 를 '도구'로 붙이는 쪽: 플랫폼 등록, OIDC 로그인 시작, id_token 검증 후 로그인.
                    실제 플랫폼(무들·캔버스 등)과의 상호 운용 시험은 하지 않았다.
"""

import base64
import io
import json
import re
import secrets
import uuid
import xml.etree.ElementTree as ET
import zipfile
from datetime import timedelta
from typing import List, Optional
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, File, Form, Header, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core import config
from ..core.db import TenantScope, get_db, utcnow
from ..core.deps import Principal, build_principal, principal, require, tenant_db
from ..core.errors import ApiError, bad_request, forbidden, not_found
from ..core.security import random_token, sha256, sign_media, verify_media
from ..core.db import unscoped
from ..core.util import NOT_READY_FOR_TENANT, audit, paginate, to_dict
from ..models import (ApiKey, Course, Department, IntegrationSetting, Lesson,
                      LtiPlatform, ScormAttempt, ScormPackage, StoredFile, Tenant,
                      User, UserRole, XapiStatement)
from ..services import access, ai, notify, payments, progress
from ..services.storage import storage, tenant_key
from ..services.tenants import role_by_key

router = APIRouter(prefix="/api", tags=["integrations"])


def _row(name, ready, need, tested=None, note=None):
    return {"name": name, "status": "connected" if ready else "pending", "requires": None if ready else need,
            "tested": tested, "note": note}


def detailed_status(db: Session) -> list:
    """플랫폼 운영자용: 서버 설정 이름·모델·인프라까지. 기관 화면에는 내보내지 않는다."""
    row = _row
    ch = notify.channel_status()
    ps = payments.status()
    pv = ai.providers_status()
    return [
        row("Google 로그인", bool(config.OAUTH["google"]["client_id"]), "GOOGLE_CLIENT_ID·GOOGLE_CLIENT_SECRET"),
        row("Kakao 로그인", bool(config.OAUTH["kakao"]["client_id"]), "KAKAO_CLIENT_ID·KAKAO_CLIENT_SECRET"),
        row("Naver 로그인", bool(config.OAUTH["naver"]["client_id"]), "NAVER_CLIENT_ID·NAVER_CLIENT_SECRET"),
        row("이메일(SMTP)", ch["email"]["ready"], ch["email"]["reason"]),
        row("문자(SMS)", ch["sms"]["ready"], ch["sms"]["reason"]),
        row("카카오 알림톡", ch["kakao"]["ready"], ch["kakao"]["reason"]),
        row("웹 푸시", ch["push"]["ready"], ch["push"]["reason"]),
        row("토스페이먼츠", ps["toss"]["ready"], ps["toss"]["reason"],
            note="테스트 키" if ps["toss"].get("test_mode") else None),
        row("모의 결제(개발용)", ps["mock"]["ready"], ps["mock"]["reason"]),
        row("Anthropic API", pv["anthropic"]["configured"], "ANTHROPIC_API_KEY", note=pv["anthropic"]["model"]),
        row("OpenAI API(음성 인식)", pv["openai"]["configured"], "OPENAI_API_KEY", note=pv["openai"]["stt_model"]),
        row("객체 저장소(S3/NCP)", config.STORAGE_BACKEND == "s3", "STORAGE_BACKEND=s3, S3_* (지금은 로컬 디스크)"),
        row("CDN", bool(config.CDN_BASE_URL), "CDN_BASE_URL 과 CDN 쪽 토큰 인증 설정"),
        row("약관·개인정보 운영자 정보", bool(config.SITE_OPERATOR and config.PRIVACY_OFFICER and (config.PRIVACY_OFFICER_CONTACT or config.SITE_CONTACT)),
            "SITE_OPERATOR·SITE_CONTACT·PRIVACY_OFFICER·PRIVACY_OFFICER_CONTACT (/terms·/privacy 에 들어감)",
            note=f"시행일 {config.LEGAL_EFFECTIVE_DATE}"),
        row("일정 구독(ICS)", True, None, note="Google·Outlook 캘린더에서 '주소로 추가'"),
        row("Google Calendar API 직접 동기화", False, "Google OAuth 동의 화면 검수·캘린더 범위 승인이 필요해 구현하지 않음(ICS 구독으로 대체)"),
        row("인사 시스템 동기화 API", True, None, note="기관 API 키(hr.sync)로 /api/integrations/hr/sync 호출"),
        row("xAPI 내부 LRS", True, None),
        row("xAPI 외부 LRS 전달", bool(config.XAPI_FORWARD_ENDPOINT), "XAPI_FORWARD_ENDPOINT·XAPI_FORWARD_AUTH"),
        row("SCORM 1.2 / 2004", True, None, tested=False, note="패키지 실행·기록 구현, ADL 적합성 테스트 미실시"),
        row("LTI 1.3 (도구)", bool(db.scalar(unscoped(select(LtiPlatform.id).limit(1)))), "외부 플랫폼 등록 필요", tested=False,
            note="실제 플랫폼과 상호 운용 시험 미실시"),
    ]


def tenant_status(db: Session) -> list:
    """기관 관리자용: 기관이 쓸 수 있는 기능과 '사용 가능/준비 안 됨'만."""
    ch = notify.channel_status()
    ps = payments.status()
    pv = ai.providers_status()
    wait = NOT_READY_FOR_TENANT

    def row(name, ready, note=None, ready_note=None):
        return {"name": name, "status": "connected" if ready else "pending", "requires": None if ready else (note or wait),
                "tested": None, "note": ready_note if ready else None}
    return [
        row("Google 로그인", bool(config.OAUTH["google"]["client_id"])),
        row("카카오 로그인", bool(config.OAUTH["kakao"]["client_id"])),
        row("네이버 로그인", bool(config.OAUTH["naver"]["client_id"])),
        row("이메일 발송", ch["email"]["ready"]),
        row("문자 발송", ch["sms"]["ready"]),
        row("카카오 알림톡", ch["kakao"]["ready"]),
        row("웹 푸시 알림", ch["push"]["ready"]),
        row("온라인 결제", ps["toss"]["ready"]),
        row("AI 기능(학습 도우미·요약·문제 만들기)", pv["anthropic"]["configured"] or pv["openai"]["configured"]),
        row("자동 자막(음성 인식)", pv["openai"]["configured"]),
        row("일정 구독(캘린더)", True, ready_note="Google·Outlook 캘린더에서 '주소로 추가'"),
        row("인사 시스템 동기화", True, ready_note="아래 'API 키'에서 인사 동기화 키를 만들어 연결"),
        row("학습 기록 내보내기(xAPI)", True),
        row("SCORM 콘텐츠", True),
        row("LTI 1.3 연결", bool(db.scalar(select(LtiPlatform.id).limit(1))), note="아래 'LTI 플랫폼'에서 외부 플랫폼을 등록하면 쓸 수 있습니다."),
    ]


@router.get("/admin/integrations")
def status(p: Principal = Depends(require("integration.manage")), db: Session = Depends(tenant_db)):
    """연동별 '사용 가능 / 준비 안 됨'. 비밀값은 물론 서버 설정 이름도 기관에는 내보내지 않는다(플랫폼 관리자만 자세히)."""
    items = detailed_status(db) if p.is_platform_admin else tenant_status(db)
    settings = {s.key: s for s in db.scalars(select(IntegrationSetting).where(IntegrationSetting.tenant_id == db.info["tenant"].id))}
    return {"items": items, "settings": {k: {"enabled": s.enabled, "config": s.config, "last_test_ok": s.last_test_ok,
                                             "last_tested_at": s.last_tested_at} for k, s in settings.items()}}


@router.post("/admin/integrations/email/test")
def test_email(p: Principal = Depends(require("integration.manage")), db: Session = Depends(tenant_db)):
    """관리자 본인 메일로 시험 발송(실제 SMTP 로 보낸다)."""
    if not notify.channel_ready("email"):
        raise ApiError(503, "not_configured", "SMTP 설정이 없습니다.")
    if not p.user.email:
        raise bad_request("내 계정에 이메일이 없습니다.")
    try:
        notify._send_email(p.user.email, "[LMS] 연동 시험", "이메일 연동 시험입니다.")
        ok, msg = True, "보냈습니다."
    except Exception as exc:  # noqa: BLE001
        ok, msg = False, str(exc)[:200]
    s = _setting(db, "email")
    s.last_tested_at, s.last_test_ok, s.last_test_message = utcnow(), ok, msg
    db.commit()
    return {"ok": ok, "message": msg}


def _setting(db: Session, key: str) -> IntegrationSetting:
    tid = db.info["tenant"].id
    s = db.scalar(select(IntegrationSetting).where(IntegrationSetting.tenant_id == tid, IntegrationSetting.key == key))
    if s is None:
        s = IntegrationSetting(tenant_id=tid, key=key)
        db.add(s)
        db.flush()
    return s


# ── 기관 API 키 ─────────────────────────────────────────────
class ApiKeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    scopes: List[str] = Field(min_length=1)


API_SCOPES = {"hr.sync", "xapi.read", "xapi.write", "reports.read"}


@router.get("/admin/api-keys")
def list_keys(p: Principal = Depends(require("integration.manage")), db: Session = Depends(tenant_db)):
    return {"items": [to_dict(k, exclude=("key_hash",)) for k in db.scalars(select(ApiKey).order_by(ApiKey.id.desc()))],
            "scopes": sorted(API_SCOPES)}


@router.post("/admin/api-keys")
def create_key(body: ApiKeyIn, p: Principal = Depends(require("integration.manage")), db: Session = Depends(tenant_db)):
    bad = set(body.scopes) - API_SCOPES
    if bad:
        raise bad_request(f"없는 범위: {', '.join(bad)}")
    raw = "lms_" + random_token(30)
    k = ApiKey(name=body.name, prefix=raw[:10], key_hash=sha256(raw), scopes=body.scopes, created_by=p.id)
    db.add(k)
    audit(db, p, "integration.api_key", "api_key", None, f"API 키 발급 {body.name} {body.scopes}")
    db.commit()
    return {"id": k.id, "key": raw, "notice": "이 키는 지금 한 번만 보여 줍니다. 안전한 곳에 보관하세요."}


@router.delete("/admin/api-keys/{kid}")
def revoke_key(kid: int, p: Principal = Depends(require("integration.manage")), db: Session = Depends(tenant_db)):
    k = db.get(ApiKey, kid)
    if k is None:
        raise not_found("API 키")
    k.revoked_at = utcnow()
    audit(db, p, "integration.api_key_revoke", "api_key", kid, f"API 키 폐기 {k.name}")
    db.commit()
    return {"ok": True}


def api_key_auth(scope: str):
    def dep(db: Session = Depends(tenant_db), authorization: Optional[str] = Header(None),
            x_api_key: Optional[str] = Header(None)) -> ApiKey:
        raw = x_api_key or ""
        if not raw and authorization and authorization.lower().startswith("basic "):
            try:
                raw = base64.b64decode(authorization[6:]).decode().split(":", 1)[-1]
            except Exception:
                raw = ""
        if not raw and authorization and authorization.lower().startswith("bearer lms_"):
            raw = authorization[7:]
        k = db.scalar(select(ApiKey).where(ApiKey.key_hash == sha256(raw))) if raw else None
        if k is None or k.revoked_at or scope not in (k.scopes or []):
            raise ApiError(401, "invalid_api_key", "API 키가 없거나 권한이 없습니다.")
        k.last_used_at = utcnow()
        return k
    return dep


# ── 인사 시스템 동기화 ──────────────────────────────────────
class HrDept(BaseModel):
    code: str = Field(max_length=60)
    name: str = Field(max_length=120)
    parent_code: Optional[str] = None


class HrUser(BaseModel):
    external_id: str = Field(max_length=120)
    login_id: str = Field(max_length=120)
    name: str = Field(max_length=100)
    email: Optional[str] = None
    phone: Optional[str] = None
    department_code: Optional[str] = None
    job_title: Optional[str] = None
    employee_no: Optional[str] = None
    active: bool = True


class HrSyncIn(BaseModel):
    departments: List[HrDept] = []
    users: List[HrUser] = Field(default_factory=list, max_length=20000)
    deactivate_missing: bool = False


@router.post("/integrations/hr/sync")
def hr_sync(body: HrSyncIn, key: ApiKey = Depends(api_key_auth("hr.sync")), db: Session = Depends(tenant_db)):
    """인사 시스템이 부서·직원 목록을 밀어 넣는다. external_id 로 맞춰 생성·수정한다(멱등)."""
    depts = {d.code: d for d in db.scalars(select(Department)) if d.code}
    stats = {"dept_created": 0, "dept_updated": 0, "user_created": 0, "user_updated": 0, "user_deactivated": 0, "errors": []}
    for d in body.departments:
        cur = depts.get(d.code)
        if cur is None:
            cur = Department(code=d.code, name=d.name)
            db.add(cur)
            db.flush()
            depts[d.code] = cur
            stats["dept_created"] += 1
        elif cur.name != d.name:
            cur.name = d.name
            stats["dept_updated"] += 1
    for d in body.departments:
        if d.parent_code:
            depts[d.code].parent_id = depts[d.parent_code].id if d.parent_code in depts else None
    by_ext = {u.external_id: u for u in db.scalars(select(User).where(User.external_id.isnot(None)))}
    by_login = {u.login_id: u for u in db.scalars(select(User))}
    learner = role_by_key(db, "learner")
    seen = set()
    from ..core.security import hash_password
    for hu in body.users:
        seen.add(hu.external_id)
        u = by_ext.get(hu.external_id) or by_login.get(hu.login_id)
        dept = depts.get(hu.department_code) if hu.department_code else None
        if hu.department_code and dept is None:
            stats["errors"].append({"external_id": hu.external_id, "error": f"없는 부서 {hu.department_code}"})
        if u is None:
            u = User(login_id=hu.login_id, name=hu.name, external_id=hu.external_id, password_hash=hash_password(random_token(16)))
            db.add(u)
            db.flush()
            db.add(UserRole(user_id=u.id, role_id=learner.id))
            stats["user_created"] += 1
        else:
            stats["user_updated"] += 1
        u.external_id, u.name, u.email, u.phone = hu.external_id, hu.name, hu.email, hu.phone
        u.job_title, u.employee_no = hu.job_title, hu.employee_no
        if dept:
            u.department_id = dept.id
        if not hu.active and u.status == "active":
            u.status = "suspended"
            stats["user_deactivated"] += 1
        elif hu.active and u.status == "suspended":
            u.status = "active"
    if body.deactivate_missing:
        for ext, u in by_ext.items():
            if ext not in seen and u.status == "active":
                u.status = "suspended"
                stats["user_deactivated"] += 1
    audit(db, None, "integration.hr_sync", "api_key", key.id, f"인사 동기화: {json.dumps({k: v for k, v in stats.items() if k != 'errors'})}",
          tenant_id=db.info["tenant"].id)
    db.commit()
    return stats


# ── xAPI (내부 LRS) ─────────────────────────────────────────
def _xapi_principal(request: Request, db: Session):
    """사용자 토큰(본인 기록만) 또는 xapi.* 범위 API 키."""
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer ") and not auth[7:].startswith("lms_"):
        from ..core.deps import principal as user_principal
        return user_principal(request, db), None
    return None, auth


@router.post("/xapi/statements")
async def xapi_put(request: Request, db: Session = Depends(tenant_db)):
    body = await request.json()
    stmts = body if isinstance(body, list) else [body]
    p, _ = _xapi_principal(request, db)
    if p is None:
        api_key_auth("xapi.write")(db, request.headers.get("authorization"), request.headers.get("x-api-key"))
    ids = []
    for st in stmts[:500]:
        if not isinstance(st, dict) or "verb" not in st or "object" not in st or "actor" not in st:
            raise bad_request("xAPI 문장에는 actor·verb·object 가 필요합니다.")
        sid = str(st.get("id") or uuid.uuid4())
        st["id"] = sid
        verb = (st["verb"] or {}).get("id", "")
        obj = (st["object"] or {}).get("id", "")
        if not verb or not obj:
            raise bad_request("verb.id 와 object.id 가 필요합니다.")
        actor_uid = p.id if p else None
        if p:
            st["actor"] = {"objectType": "Agent", "name": p.user.name,
                           "account": {"homePage": config.PUBLIC_BASE_URL, "name": f"user-{p.id}"}}
        if db.scalar(select(XapiStatement.id).where(XapiStatement.statement_id == sid)):
            ids.append(sid)
            continue
        st.setdefault("timestamp", utcnow().isoformat())
        db.add(XapiStatement(statement_id=sid, actor_user_id=actor_uid, verb=verb[:200], object_id=obj[:500], statement=st,
                             stored_at=utcnow(), source="external"))
        ids.append(sid)
    db.commit()
    return ids


@router.get("/xapi/statements")
def xapi_get(request: Request, verb: Optional[str] = None, activity: Optional[str] = None, limit: int = 100,
             since: Optional[str] = None, db: Session = Depends(tenant_db)):
    p, _ = _xapi_principal(request, db)
    stmt = select(XapiStatement)
    if p is None:
        api_key_auth("xapi.read")(db, request.headers.get("authorization"), request.headers.get("x-api-key"))
    else:
        stmt = stmt.where(XapiStatement.actor_user_id == p.id)
    if verb:
        stmt = stmt.where(XapiStatement.verb == verb)
    if activity:
        stmt = stmt.where(XapiStatement.object_id == activity)
    rows = db.scalars(stmt.order_by(XapiStatement.id.desc()).limit(min(limit, 500))).all()
    return {"statements": [r.statement for r in rows], "more": ""}


# ── SCORM ───────────────────────────────────────────────────
def _parse_manifest(z: zipfile.ZipFile):
    names = z.namelist()
    if "imsmanifest.xml" not in names:
        raise bad_request("imsmanifest.xml 이 없는 패키지입니다(SCORM zip 이 아님).")
    root = ET.fromstring(z.read("imsmanifest.xml"))
    ns = {"": root.tag.split("}")[0].strip("{")} if root.tag.startswith("{") else {}
    tagq = lambda t: f"{{{ns['']}}}{t}" if ns else t
    schema_ver = "".join((e.text or "") for e in root.iter() if e.tag.endswith("schemaversion")).strip()
    version = "2004" if ("2004" in schema_ver or "CAM 1.3" in schema_ver) else "1.2"
    resources = {}
    for res in root.iter(tagq("resource")):
        rid = res.get("identifier")
        href = res.get("href")
        stype = next((v for k, v in res.attrib.items() if k.lower().endswith("scormtype")), "")
        resources[rid] = (href, stype)
    launch, title = None, None
    for org in root.iter(tagq("organization")):
        t = org.find(tagq("title"))
        title = (t.text if t is not None else None) or title
        for item in org.iter(tagq("item")):
            ref = item.get("identifierref")
            if ref in resources and resources[ref][0]:
                launch = resources[ref][0]
                break
        if launch:
            break
    if not launch:
        launch = next((h for h, s in resources.values() if h and s.lower() == "sco"), None) or next(
            (h for h, _ in resources.values() if h), None)
    if not launch:
        raise bad_request("실행할 시작 파일(SCO)을 찾지 못했습니다.")
    return version, launch, title or "SCORM 콘텐츠", {"schemaversion": schema_ver, "resources": len(resources)}


@router.post("/admin/scorm")
def upload_scorm(file: UploadFile = File(...), title: Optional[str] = Form(None),
                 p: Principal = Depends(require("content.manage", "course.manage")), db: Session = Depends(tenant_db)):
    raw = file.file.read(500 * 1024 * 1024 + 1)
    if len(raw) > 500 * 1024 * 1024:
        raise bad_request("SCORM 패키지는 500MB 이하여야 합니다.")
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise bad_request("zip 파일이 아닙니다.")
    version, launch, mtitle, meta = _parse_manifest(z)
    pkg = ScormPackage(title=title or mtitle, version=version, storage_prefix="", launch_path=launch, manifest=meta,
                       uploaded_by=p.id)
    db.add(pkg)
    db.flush()
    prefix = tenant_key(pkg.tenant_id, "scorm", str(pkg.id))
    total = 0
    for info in z.infolist():
        if info.is_dir():
            continue
        name = info.filename.replace("\\", "/")
        if name.startswith("/") or ".." in name.split("/"):
            raise bad_request("패키지 안에 잘못된 경로가 있습니다.")
        if info.file_size > 300 * 1024 * 1024:
            raise bad_request("패키지 안 파일이 너무 큽니다.")
        total += storage().save_bytes(f"{prefix}/{name}", z.read(info))
    pkg.storage_prefix = prefix
    db.add(StoredFile(key=prefix, kind="scorm", size=total, owner_type="scorm", owner_id=pkg.id))
    audit(db, p, "scorm.upload", "scorm", pkg.id, f"SCORM {version} 업로드 {pkg.title}")
    db.commit()
    return to_dict(pkg)


@router.get("/admin/scorm")
def list_scorm(p: Principal = Depends(require("content.manage", "course.manage")), db: Session = Depends(tenant_db)):
    return {"items": [to_dict(x) for x in db.scalars(select(ScormPackage).order_by(ScormPackage.id.desc()))]}


@router.get("/scorm/lessons/{lid}/launch")
def scorm_launch(lid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    l = db.get(Lesson, lid)
    if l is None or l.kind != "scorm" or not l.scorm_package_id:
        raise not_found("SCORM 차시")
    ok, why = access.can_view(db, p, db.get(Course, l.course_id))
    if not ok:
        raise forbidden(why)
    pkg = db.get(ScormPackage, l.scorm_package_id)
    att = db.scalar(select(ScormAttempt).where(ScormAttempt.user_id == p.id, ScormAttempt.lesson_id == lid))
    token = sign_media(f"scorm{pkg.id}", p.id)
    return {"version": pkg.version, "title": pkg.title,
            "launch_url": f"/api/media/scorm/{pkg.id}/{token}/{pkg.launch_path}",
            "cmi": att.cmi if att else {}, "learner": {"id": f"user-{p.id}", "name": p.user.name}}


@router.get("/media/scorm/{pkg_id}/{token}/{path:path}")
def scorm_file(pkg_id: int, token: str, path: str, db: Session = Depends(get_db)):
    """토큰을 경로에 넣어 콘텐츠 안의 상대 경로(이미지·스크립트)도 같은 서명을 쓰게 한다."""
    db.info["tenant_scope"] = TenantScope(None, platform=True)
    uid = verify_media(f"scorm{pkg_id}", token)
    pkg = db.get(ScormPackage, pkg_id)
    user = db.get(User, uid) if uid else None
    if pkg is None or user is None or (not user.is_platform_admin and user.tenant_id != pkg.tenant_id):
        raise forbidden("콘텐츠 주소가 만료되었습니다.")
    clean = path.split("?")[0]
    if ".." in clean.split("/"):
        raise forbidden()
    key = f"{pkg.storage_prefix}/{clean}"
    st = storage()
    if not st.exists(key):
        raise not_found("파일")
    import mimetypes
    mime = mimetypes.guess_type(clean)[0] or "application/octet-stream"
    return Response(st.read_bytes(key), media_type=mime, headers={"Cache-Control": "private, max-age=600",
                                                                  "X-Frame-Options": "SAMEORIGIN"})


class ScormCommitIn(BaseModel):
    cmi: dict
    session_seconds: float = Field(0, ge=0, le=86400)


@router.post("/scorm/lessons/{lid}/commit")
def scorm_commit(lid: int, body: ScormCommitIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    l = db.get(Lesson, lid)
    if l is None or l.kind != "scorm":
        raise not_found("SCORM 차시")
    c = db.get(Course, l.course_id)
    ok, why = access.can_view(db, p, c)
    if not ok:
        raise forbidden(why)
    pkg = db.get(ScormPackage, l.scorm_package_id)
    att = db.scalar(select(ScormAttempt).where(ScormAttempt.user_id == p.id, ScormAttempt.lesson_id == lid))
    if att is None:
        att = ScormAttempt(user_id=p.id, lesson_id=lid, package_id=pkg.id, cmi={})
        db.add(att)
    cmi = {str(k)[:255]: str(v)[:4096] for k, v in list(body.cmi.items())[:2000]}
    att.cmi = {**(att.cmi or {}), **cmi}
    m = att.cmi
    if pkg.version == "1.2":
        status_ = m.get("cmi.core.lesson_status")
        att.completion_status = "completed" if status_ in ("completed", "passed") else status_
        att.success_status = "passed" if status_ == "passed" else ("failed" if status_ == "failed" else None)
        raw = m.get("cmi.core.score.raw")
    else:
        att.completion_status = m.get("cmi.completion_status")
        att.success_status = m.get("cmi.success_status")
        raw = m.get("cmi.score.scaled") or m.get("cmi.score.raw")
    try:
        att.score = float(raw) if raw not in (None, "") else att.score
    except ValueError:
        pass
    was_done = progress.get_or_create_progress(db, p.id, l, 0).completed
    att.total_time_seconds += body.session_seconds
    done = att.completion_status == "completed" or att.success_status == "passed"
    vp = progress.get_or_create_progress(db, p.id, l, 0)
    vp.last_watched_at, vp.watched_seconds = utcnow(), att.total_time_seconds
    if done and not was_done:
        vp.completed, vp.completed_at, vp.ratio = True, utcnow(), 1.0
        progress.log_activity(db, p.id, "lesson.completed", f"{l.title} 학습 완료(SCORM)", c.id, "lesson", l.id)
        from ..services.events import activity_iri, xapi
        xapi(db, p.user, "completed", activity_iri("lesson", l.id), l.title, {"completion": True})
    db.flush()
    progress.touch_enrollments(db, p.id, c.id)
    db.commit()
    return {"completion_status": att.completion_status, "success_status": att.success_status, "score": att.score}


# ── LTI 1.3 (도구) ──────────────────────────────────────────
class LtiIn(BaseModel):
    issuer: str = Field(max_length=300)
    client_id: str = Field(max_length=200)
    deployment_id: Optional[str] = Field(None, max_length=200)
    auth_login_url: str = Field(max_length=500)
    auth_token_url: Optional[str] = Field(None, max_length=500)
    jwks_url: str = Field(max_length=500)


@router.get("/admin/lti/platforms")
def lti_platforms(p: Principal = Depends(require("integration.manage")), db: Session = Depends(tenant_db)):
    from ..services.tenants import tenant_url
    t = db.info["tenant"]
    return {"items": [to_dict(x) for x in db.scalars(select(LtiPlatform))],
            "tool": {"login_initiation_url": tenant_url(db, t, "/api/lti/login"),
                     "redirect_uri": tenant_url(db, t, "/api/lti/launch")}}


@router.post("/admin/lti/platforms")
def add_lti(body: LtiIn, p: Principal = Depends(require("integration.manage")), db: Session = Depends(tenant_db)):
    for u in (body.auth_login_url, body.jwks_url):
        if not u.startswith("https://"):
            raise bad_request("LTI 주소는 https 여야 합니다.")
    x = LtiPlatform(**body.model_dump())
    db.add(x)
    audit(db, p, "integration.lti", "lti", None, f"LTI 플랫폼 등록 {body.issuer}")
    db.commit()
    return to_dict(x)


_lti_states = {}


@router.api_route("/lti/login", methods=["GET", "POST"])
async def lti_login(request: Request, db: Session = Depends(tenant_db)):
    """OIDC 3자 로그인 시작: 플랫폼이 부르면 플랫폼 인증 주소로 되돌려 보낸다."""
    params = dict(request.query_params)
    if request.method == "POST":
        params.update({k: v for k, v in (await request.form()).items()})
    from ..services.tenants import tenant_url
    plat = db.scalar(select(LtiPlatform).where(LtiPlatform.issuer == params.get("iss"), LtiPlatform.active.is_(True)))
    if plat is None:
        raise forbidden("등록되지 않은 LTI 플랫폼입니다.")
    state, nonce = random_token(16), random_token(16)
    _lti_states[state] = (plat.id, nonce, utcnow())
    q = {"scope": "openid", "response_type": "id_token", "response_mode": "form_post", "prompt": "none",
         "client_id": plat.client_id, "redirect_uri": tenant_url(db, db.info["tenant"], "/api/lti/launch"),
         "login_hint": params.get("login_hint", ""), "state": state, "nonce": nonce}
    if params.get("lti_message_hint"):
        q["lti_message_hint"] = params["lti_message_hint"]
    return RedirectResponse(f"{plat.auth_login_url}?{urlencode(q)}", status_code=302)


@router.post("/lti/launch")
async def lti_launch(request: Request, db: Session = Depends(tenant_db)):
    """id_token 을 플랫폼 JWKS 로 검증하고, 같은 이메일의 기관 사용자로 로그인시킨다."""
    form = await request.form()
    st = _lti_states.pop(form.get("state", ""), None)
    if not st or utcnow() - st[2] > timedelta(minutes=10):
        raise forbidden("LTI 요청이 만료되었습니다.")
    plat = db.get(LtiPlatform, st[0])
    import jwt
    try:
        signing_key = jwt.PyJWKClient(plat.jwks_url).get_signing_key_from_jwt(form.get("id_token", ""))
        claims = jwt.decode(form["id_token"], signing_key.key, algorithms=["RS256"], audience=plat.client_id, issuer=plat.issuer)
    except Exception as exc:  # noqa: BLE001
        raise forbidden(f"LTI 토큰 검증 실패: {exc.__class__.__name__}")
    if claims.get("nonce") != st[1]:
        raise forbidden("LTI nonce 가 맞지 않습니다.")
    dep = claims.get("https://purl.imsglobal.org/spec/lti/claim/deployment_id")
    if plat.deployment_id and dep != plat.deployment_id:
        raise forbidden("등록되지 않은 배포(deployment)입니다.")
    email = (claims.get("email") or "").lower()
    user = db.scalar(select(User).where(func.lower(User.email) == email)) if email else None
    if user is None or user.status != "active":
        raise forbidden("이 LMS 기관에 같은 이메일의 계정이 없습니다. 관리자에게 계정 생성을 요청하세요.")
    from .auth import _issue_session
    token = _issue_session(db, user, db.info["tenant"], request, None, "LTI")
    db.commit()
    html = f"<script>localStorage.setItem('lms_token', {json.dumps(token)});location.href='/';</script>"
    return HTMLResponse(html)
