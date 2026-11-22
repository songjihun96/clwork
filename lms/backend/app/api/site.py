"""사이트 꾸미기(블록으로 만드는 공개 페이지).

공개(로그인 없이)  GET /api/site                 메뉴·첫 화면 있는지
                  GET /api/site/pages/{slug}      게시된 페이지
                  GET /api/site/courses           강의 목록 블록용(공개 강의만)
                  GET /api/site/images/{name}     페이지에 올린 이미지
관리(tenant.settings)  /api/admin/site/...         페이지 만들기·편집·게시·되돌리기·이미지 올리기·AI 로 글 만들기(ai-draft)

편집은 '사이트 꾸미기' 부가 기능이 있을 때만(강사 기관). 기능이 끊겨도 만든 페이지는 지우지 않고,
공개 화면만 기본 화면(로그인)으로 돌아간다.
"""

import secrets
from typing import Optional

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.db import utcnow
from ..core.deps import Principal, client_ip, require, tenant_db
from ..core.errors import bad_request, conflict, forbidden, not_found
from ..core.util import audit, to_dict
from ..models import Course, Product, SitePage, SitePageVersion, StoredFile, Tenant
from ..services import site as svc
from ..services.storage import DOC_TYPES, check_upload, ext_of, mime_for, storage, tenant_key

router = APIRouter(prefix="/api", tags=["site"])
KEEP_VERSIONS = 30
IMAGE_TYPES = {k: DOC_TYPES[k] for k in ("png", "jpg", "jpeg", "webp", "gif") if k in DOC_TYPES}
MAX_IMAGE = 5 * 1024 * 1024


def site_brief(db: Session, t: Tenant) -> Optional[dict]:
    """기관 정보(/api/auth/tenant)에 싣는 요약: 공개 첫 화면이 있는지, 메뉴."""
    if not svc.enabled(db, t):
        return None
    pages = list(db.scalars(select(SitePage).where(SitePage.published.isnot(None)).order_by(SitePage.sort, SitePage.id)))
    if not pages:
        return None
    return {"home": any(p.slug == "home" for p in pages),
            "menu": [{"slug": p.slug, "title": p.title} for p in pages if p.in_menu],
            "theme": svc.theme_of(t), "layout": svc.layout_of(t)}


# ── 공개 ───────────────────────────────────────────────────
@router.get("/site")
def site_info(db: Session = Depends(tenant_db)):
    return site_brief(db, db.info["tenant"]) or {"home": False, "menu": []}


@router.get("/site/pages/{slug}")
def public_page(slug: str, db: Session = Depends(tenant_db)):
    t = db.info["tenant"]
    if not svc.enabled(db, t):
        raise not_found("페이지")
    p = db.scalar(select(SitePage).where(SitePage.slug == slug, SitePage.published.isnot(None)))
    if p is None:
        raise not_found("페이지")
    return {"slug": p.slug, "title": p.title, "data": p.published, "published_at": p.published_at,
            "theme": svc.theme_of(t), "layout": svc.layout_of(t)}


@router.get("/site/courses")
def public_courses(ids: str = Query("", max_length=400), limit: int = Query(6, ge=1, le=24), db: Session = Depends(tenant_db)):
    """강의 목록 블록: 공개(게시된, 전체 공개) 강의만. ids 가 있으면 그 순서대로."""
    stmt = select(Course).where(Course.status == "published", Course.visibility == "tenant", Course.deleted_at.is_(None))
    want = [int(x) for x in ids.split(",") if x.strip().isdigit()][:24]
    if want:
        rows = {c.id: c for c in db.scalars(stmt.where(Course.id.in_(want)))}
        courses = [rows[i] for i in want if i in rows]
    else:
        courses = list(db.scalars(stmt.order_by(Course.id.desc()).limit(limit)))
    prices = {}
    for pr in db.scalars(select(Product).where(Product.active.is_(True), Product.kind == "course",
                                               Product.course_id.in_([c.id for c in courses] or [-1]))):
        prices[pr.course_id] = min(prices.get(pr.course_id, pr.price), pr.price)
    return {"items": [{"id": c.id, "title": c.title, "summary": c.summary, "level": c.level,
                       "thumbnail_url": f"/api/courses/{c.id}/thumbnail" if c.thumbnail_key else None,
                       "price": prices.get(c.id, c.price or 0)} for c in courses]}


@router.get("/site/images/{name}")
def site_image(name: str, db: Session = Depends(tenant_db)):
    if "/" in name or ".." in name:
        raise not_found("이미지")
    t = db.info["tenant"]
    key = tenant_key(t.id, "site", name)
    f = db.scalar(select(StoredFile).where(StoredFile.key == key, StoredFile.deleted_at.is_(None)))
    if f is None:
        raise not_found("이미지")
    return Response(storage().read_bytes(key), media_type=mime_for(key), headers={"Cache-Control": "public, max-age=86400"})


# ── 관리 ───────────────────────────────────────────────────
def _page_out(p: SitePage, full: bool = False) -> dict:
    out = {"id": p.id, "slug": p.slug, "title": p.title, "in_menu": p.in_menu, "sort": p.sort,
           "published_at": p.published_at, "updated_at": p.updated_at, "is_published": p.published is not None,
           "has_changes": p.published != p.draft}
    if full:
        out["draft"] = p.draft
    return out


def _get(db: Session, pid: int) -> SitePage:
    p = db.get(SitePage, pid)
    if p is None:
        raise not_found("페이지")
    return p


@router.get("/admin/site")
def admin_site(p: Principal = Depends(require("tenant.settings")), db: Session = Depends(tenant_db)):
    t = db.info["tenant"]
    from ..models import PlatformAddon
    addon = db.scalar(select(PlatformAddon).where(PlatformAddon.kind == "feature", PlatformAddon.feature == svc.FEATURE,
                                                  PlatformAddon.active.is_(True)))
    return {"enabled": svc.enabled(db, t), "instructor": bool(t.plan_id), "theme": svc.theme_of(t), "layout": svc.layout_of(t),
            "addon": {"key": addon.key, "name": addon.name, "annual_price": addon.annual_price} if addon else None,
            "pages": [_page_out(x) for x in db.scalars(select(SitePage).order_by(SitePage.sort, SitePage.id))],
            "max_pages": svc.MAX_PAGES, "ai_ready": _ai_ready(db, t)}


def _ai_ready(db, t) -> bool:
    from ..services import ai
    return ai.check_allowed(db, t, "site_page") is None


class NewPageIn(BaseModel):
    slug: str = Field(min_length=1, max_length=60)
    title: str = Field(min_length=1, max_length=100)
    in_menu: bool = True
    data: Optional[dict] = None    # 템플릿으로 시작할 때
    theme: Optional[dict] = None   # 템플릿의 테마도 함께 쓸 때


@router.post("/admin/site/pages")
def new_page(body: NewPageIn, request: Request, p: Principal = Depends(require("tenant.settings")), db: Session = Depends(tenant_db)):
    t = db.info["tenant"]
    svc.require_enabled(db, t)
    slug = body.slug.strip().lower()
    why = svc.slug_problem(slug)
    if why:
        raise bad_request(why)
    if (db.scalar(select(func.count()).select_from(SitePage)) or 0) >= svc.MAX_PAGES:
        raise bad_request(f"페이지는 {svc.MAX_PAGES}개까지 만들 수 있습니다.")
    sort = (db.scalar(select(func.max(SitePage.sort))) or 0) + 1
    draft = svc.clean(body.data) if body.data else svc.empty_page(body.title.strip(), home=slug == "home")
    if body.theme:
        t.settings = {**(t.settings or {}), "site_theme": svc.clean_theme(body.theme)}
    x = SitePage(slug=slug, title=body.title.strip(), in_menu=body.in_menu, sort=0 if slug == "home" else sort,
                 draft=draft, updated_by=p.id)
    db.add(x)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise conflict("같은 주소의 페이지가 이미 있습니다.")
    audit(db, p, "site.page_create", "site_page", x.id, f"페이지 만듦 {x.title} (/{x.slug})", ip=client_ip(request))
    db.commit()
    return _page_out(x, full=True)


class ThemeIn(BaseModel):
    theme: dict


@router.put("/admin/site/theme")
def save_theme(body: ThemeIn, request: Request, p: Principal = Depends(require("tenant.settings")), db: Session = Depends(tenant_db)):
    """사이트 전체 테마(색·글꼴·모서리·배경). 저장하면 게시된 페이지에도 바로 적용된다."""
    t = db.info["tenant"]
    svc.require_enabled(db, t)
    th = svc.clean_theme(body.theme)
    t.settings = {**(t.settings or {}), "site_theme": th}
    audit(db, p, "site.theme", "tenant", t.id, "사이트 테마 변경", th, ip=client_ip(request))
    db.commit()
    return th


class LayoutIn(BaseModel):
    layout: dict


@router.put("/admin/site/layout")
def save_layout(body: LayoutIn, request: Request, p: Principal = Depends(require("tenant.settings")), db: Session = Depends(tenant_db)):
    """사이트 머리(위쪽 버튼·투명 머리)와 바닥(문구·SNS)."""
    t = db.info["tenant"]
    svc.require_enabled(db, t)
    lay = svc.clean_layout(body.layout)
    t.settings = {**(t.settings or {}), "site_layout": lay}
    audit(db, p, "site.layout", "tenant", t.id, "사이트 머리·바닥 변경", ip=client_ip(request))
    db.commit()
    return lay


@router.get("/admin/site/preview/{slug}")
def preview(slug: str, p: Principal = Depends(require("tenant.settings")), db: Session = Depends(tenant_db)):
    """게시 전 미리보기: 편집 중(draft)인 내용을 공개 화면 모양 그대로."""
    t = db.info["tenant"]
    x = db.scalar(select(SitePage).where(SitePage.slug == slug))
    if x is None:
        raise not_found("페이지")
    return {"slug": x.slug, "title": x.title, "data": x.draft, "preview": True,
            "theme": svc.theme_of(t), "layout": svc.layout_of(t)}


@router.get("/admin/site/images")
def list_images(p: Principal = Depends(require("tenant.settings")), db: Session = Depends(tenant_db)):
    """올려 둔 이미지(다시 쓰기용). 최근 것부터."""
    rows = db.scalars(select(StoredFile).where(StoredFile.kind == "site_image", StoredFile.deleted_at.is_(None))
                      .order_by(StoredFile.id.desc()).limit(200))
    return {"items": [{"name": f.key.rsplit("/", 1)[-1], "url": f"/api/site/images/{f.key.rsplit('/', 1)[-1]}", "size": f.size,
                       "created_at": f.created_at} for f in rows]}


@router.delete("/admin/site/images/{name}")
def delete_image(name: str, request: Request, p: Principal = Depends(require("tenant.settings")), db: Session = Depends(tenant_db)):
    """보관함에서 지운다(이 이미지를 쓰던 블록에는 빈 자리가 남는다)."""
    if "/" in name or ".." in name:
        raise not_found("이미지")
    t = db.info["tenant"]
    key = tenant_key(t.id, "site", name)
    f = db.scalar(select(StoredFile).where(StoredFile.key == key, StoredFile.deleted_at.is_(None)))
    if f is None:
        raise not_found("이미지")
    f.deleted_at = utcnow()
    try:
        storage().delete(key)
    except Exception:  # 파일이 이미 없어도 목록에서는 뺀다
        pass
    audit(db, p, "site.image_delete", "stored_file", f.id, f"사이트 이미지 지움 {name}", ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.get("/admin/site/pages/{pid}")
def get_page(pid: int, p: Principal = Depends(require("tenant.settings")), db: Session = Depends(tenant_db)):
    t = db.info["tenant"]
    return {**_page_out(_get(db, pid), full=True), "enabled": svc.enabled(db, t), "theme": svc.theme_of(t)}


class DataIn(BaseModel):
    data: dict
    note: Optional[str] = Field(None, max_length=200)


@router.put("/admin/site/pages/{pid}/draft")
def save_draft(pid: int, body: DataIn, p: Principal = Depends(require("tenant.settings")), db: Session = Depends(tenant_db)):
    svc.require_enabled(db, db.info["tenant"])
    x = _get(db, pid)
    x.draft, x.updated_by = svc.clean(body.data), p.id
    db.commit()
    return _page_out(x)


@router.post("/admin/site/pages/{pid}/publish")
def publish(pid: int, body: DataIn, request: Request, p: Principal = Depends(require("tenant.settings")), db: Session = Depends(tenant_db)):
    svc.require_enabled(db, db.info["tenant"])
    x = _get(db, pid)
    data = svc.clean(body.data)
    x.draft, x.published, x.published_at, x.updated_by = data, data, utcnow(), p.id
    db.add(SitePageVersion(page_id=x.id, data=data, note=body.note, created_by=p.id))
    db.flush()
    old = list(db.scalars(select(SitePageVersion).where(SitePageVersion.page_id == x.id)
                          .order_by(SitePageVersion.id.desc()).offset(KEEP_VERSIONS)))
    for v in old:
        db.delete(v)
    audit(db, p, "site.publish", "site_page", x.id, f"페이지 게시 {x.title} (/{x.slug})", ip=client_ip(request))
    db.commit()
    return _page_out(x)


@router.post("/admin/site/pages/{pid}/unpublish")
def unpublish(pid: int, request: Request, p: Principal = Depends(require("tenant.settings")), db: Session = Depends(tenant_db)):
    x = _get(db, pid)
    x.published, x.published_at = None, None
    audit(db, p, "site.unpublish", "site_page", x.id, f"페이지 내림 {x.title}", ip=client_ip(request))
    db.commit()
    return _page_out(x)


class PagePatch(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=100)
    slug: Optional[str] = Field(None, min_length=1, max_length=60)
    in_menu: Optional[bool] = None
    sort: Optional[int] = Field(None, ge=0, le=1000)


@router.patch("/admin/site/pages/{pid}")
def patch_page(pid: int, body: PagePatch, p: Principal = Depends(require("tenant.settings")), db: Session = Depends(tenant_db)):
    svc.require_enabled(db, db.info["tenant"])
    x = _get(db, pid)
    d = body.model_dump(exclude_unset=True)
    if "slug" in d:
        s = d["slug"].strip().lower()
        if x.slug == "home" and s != "home":
            raise bad_request("첫 화면(home)의 주소는 바꿀 수 없습니다.")
        why = svc.slug_problem(s)
        if why:
            raise bad_request(why)
        d["slug"] = s
    for k, v in d.items():
        setattr(x, k, v.strip() if isinstance(v, str) else v)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict("같은 주소의 페이지가 이미 있습니다.")
    return _page_out(x)


@router.delete("/admin/site/pages/{pid}")
def delete_page(pid: int, request: Request, p: Principal = Depends(require("tenant.settings")), db: Session = Depends(tenant_db)):
    x = _get(db, pid)
    audit(db, p, "site.page_delete", "site_page", x.id, f"페이지 지움 {x.title} (/{x.slug})", ip=client_ip(request))
    db.delete(x)
    db.commit()
    return {"ok": True}


@router.get("/admin/site/pages/{pid}/versions")
def versions(pid: int, p: Principal = Depends(require("tenant.settings")), db: Session = Depends(tenant_db)):
    _get(db, pid)
    return {"items": [{"id": v.id, "created_at": v.created_at, "note": v.note, "blocks": len((v.data or {}).get("content") or [])}
                      for v in db.scalars(select(SitePageVersion).where(SitePageVersion.page_id == pid)
                                          .order_by(SitePageVersion.id.desc()))]}


@router.post("/admin/site/pages/{pid}/versions/{vid}/restore")
def restore(pid: int, vid: int, p: Principal = Depends(require("tenant.settings")), db: Session = Depends(tenant_db)):
    """예전 판을 '편집 중'으로 불러온다. 게시는 따로 눌러야 바뀐다."""
    svc.require_enabled(db, db.info["tenant"])
    x = _get(db, pid)
    v = db.get(SitePageVersion, vid)
    if v is None or v.page_id != x.id:
        raise not_found("판")
    x.draft = v.data
    db.commit()
    return _page_out(x, full=True)


@router.post("/admin/site/images")
def upload_image(file: UploadFile = File(...), p: Principal = Depends(require("tenant.settings")), db: Session = Depends(tenant_db)):
    t = db.info["tenant"]
    svc.require_enabled(db, t)
    head = file.file.read(16)
    why = check_upload(file.filename or "", head, IMAGE_TYPES)
    if why:
        raise bad_request(why)
    file.file.seek(0)
    data = file.file.read(MAX_IMAGE + 1)
    if len(data) > MAX_IMAGE:
        raise bad_request("이미지는 5MB 이하여야 합니다.")
    if t.storage_quota_mb:
        used = db.scalar(select(func.coalesce(func.sum(StoredFile.size), 0)).where(StoredFile.deleted_at.is_(None))) or 0
        if used + len(data) > t.storage_quota_mb * 1024 * 1024:
            raise forbidden("저장공간이 부족합니다. '이용권·연회비'에서 저장공간을 늘릴 수 있습니다.")
    name = f"{secrets.token_hex(8)}.{ext_of(file.filename)}"
    key = tenant_key(t.id, "site", name)
    storage().save_bytes(key, data)
    db.add(StoredFile(key=key, kind="site_image", size=len(data), owner_type="site", owner_id=None))
    db.commit()
    return {"url": f"/api/site/images/{name}"}


# ── AI 로 페이지 글 만들기 ─────────────────────────────────────
# AI 는 '글'만 쓴다(블록 배치·주소·사진은 화면이 정해진 틀로 만든다). 지어낸 후기·숫자는 쓰지 않게 한다.
AI_DRAFTS_PER_DAY = 10
PRESET_KEYS = ["modern", "coral", "gold", "forest", "night", "mono"]
SECTION_KEYS = ["features", "steps", "courses", "profile", "price", "faq", "cta", "contact"]


def _s(desc: str) -> dict:
    return {"type": "string", "description": desc}


def _arr(props: dict, desc: str) -> dict:
    return {"type": "array", "description": desc,
            "items": {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}}


AI_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "preset": {"type": "string", "enum": PRESET_KEYS, "description": "분위기에 맞는 색·글꼴 묶음"},
        "page_title": _s("브라우저 탭 제목(20자 안)"),
        "sections": {"type": "array", "items": {"type": "string", "enum": SECTION_KEYS}, "description": "배너 다음에 보일 구역 순서"},
        "hero": {"type": "object", "additionalProperties": False, "required": ["eyebrow", "title", "subtitle", "button_text"],
                 "properties": {"eyebrow": _s("제목 위 짧은 머리말(15자 안)"),
                                "title": _s("큰 제목(30자 안). 가장 중요한 낱말 하나를 ==이렇게== 감싼다"),
                                "subtitle": _s("한두 문장 설명"), "button_text": _s("버튼 글자(10자 안)")}},
        "features": {"type": "object", "additionalProperties": False, "required": ["title", "items"],
                     "properties": {"title": _s("구역 제목, 낱말 하나 ==강조== 가능"),
                                    "items": _arr({"icon": _s("이모지 하나"), "title": _s("짧은 제목"), "body": _s("한 문장")}, "3개")}},
        "steps": {"type": "object", "additionalProperties": False, "required": ["title", "items"],
                  "properties": {"title": _s("구역 제목"), "items": _arr({"title": _s("단계 이름"), "body": _s("한 문장")}, "3~4개")}},
        "profile": {"type": "object", "additionalProperties": False, "required": ["role", "bio", "career"],
                    "properties": {"role": _s("한 줄 소개(영문 대문자 또는 짧은 한국어)"), "bio": _s("강사 소개 두세 문장. 사실을 지어내지 말고 요청에 있는 것만"),
                                   "career": _s("요청에 나온 경력만 한 줄에 하나씩. 없으면 빈 문자열")}},
        "price": {"type": "object", "additionalProperties": False, "required": ["items"],
                  "properties": {"items": _arr({"name": _s("상품 이름"), "price": _s("요청에 가격이 없으면 '00,000원'"), "period": _s("예: / 3개월"),
                                                "features": _s("포함 내용, 한 줄에 하나")}, "1~3개")}},
        "faq": {"type": "object", "additionalProperties": False, "required": ["items"],
                "properties": {"items": _arr({"q": _s("질문"), "a": _s("한두 문장 답")}, "3~4개")}},
        "cta": {"type": "object", "additionalProperties": False, "required": ["title", "body", "button_text"],
                "properties": {"title": _s("마무리 제목, 낱말 하나 ==강조== 가능"), "body": _s("한 문장"), "button_text": _s("버튼 글자")}},
    },
    "required": ["preset", "page_title", "sections", "hero", "features", "steps", "profile", "price", "faq", "cta"],
}

AI_SYSTEM = """너는 한국어 온라인 강의 사이트의 첫 화면 글을 쓰는 카피라이터다.
강사가 적어 준 설명만 바탕으로, 수강생이 읽기 쉬운 짧고 분명한 문장을 쓴다.
- 존댓말(해요체), 과장·최상급 표현과 근거 없는 약속(합격 보장, 100% 등)은 쓰지 않는다.
- 수강생 수·합격률·평점 같은 숫자, 수상 경력, 언론 보도, 수강 후기는 강사가 적어 주지 않았으면 절대 지어내지 않는다.
- 가격이 없으면 '00,000원'으로 둔다. 연락처·주소·링크는 쓰지 않는다.
- sections 에는 강사 설명에 어울리는 구역만 고른다(courses 는 강의 목록이라 거의 늘 넣는다)."""


class AIDraftIn(BaseModel):
    prompt: str = Field(min_length=10, max_length=1500)


@router.post("/admin/site/ai-draft")
def ai_draft(body: AIDraftIn, p: Principal = Depends(require("tenant.settings")), db: Session = Depends(tenant_db)):
    """강사가 말로 적은 설명 → 첫 화면 글(JSON). 화면이 이 글로 블록을 만들고, 저장할 때 서버가 다시 검사한다."""
    from datetime import timedelta
    from ..models import AuditLog
    from ..services import ai
    t = db.info["tenant"]
    svc.require_enabled(db, t)
    why = ai.check_allowed(db, t, "site_page")
    if why:
        if "제공자" in why:
            why = "AI 기능이 아직 연결되지 않았습니다. '도우미로 만들기'로 만들어 주세요."
        raise bad_request(why, "ai_unavailable")
    since = utcnow() - timedelta(days=1)
    used = db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.tenant_id == t.id, AuditLog.action == "site.ai_draft", AuditLog.created_at >= since)) or 0
    if used >= AI_DRAFTS_PER_DAY:
        raise bad_request(f"AI 로 만들기는 하루 {AI_DRAFTS_PER_DAY}번까지입니다. 내일 다시 해 주세요.", "ai_daily_limit")
    r = ai.complete(db, t, p.id, "site_page", AI_SYSTEM, f"강사 설명:\n{body.prompt.strip()}", schema=AI_SCHEMA, max_tokens=6000)
    audit(db, p, "site.ai_draft", "site", None, "AI 로 첫 화면 글 만들기" + ("" if r.ok else " (실패)"))
    db.commit()
    if not r.ok:
        raise bad_request(r.error or "AI 를 지금 쓸 수 없습니다.", "ai_unavailable")
    d = r.data or {}
    if d.get("preset") not in PRESET_KEYS:
        d["preset"] = "modern"
    d["sections"] = [x for x in (d.get("sections") or []) if x in SECTION_KEYS] or ["features", "steps", "courses", "profile", "faq", "cta"]
    return {"draft": d, "left": max(AI_DRAFTS_PER_DAY - used - 1, 0)}
