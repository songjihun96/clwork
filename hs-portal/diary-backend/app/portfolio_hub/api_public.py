"""모듈 4 — 개인 포트폴리오 공개 페이지, 공유 링크(만료·폐기), QR, 신고, 사이트맵.

공개 여부는 여기(백엔드)에서 매 요청 확인한다. 프런트가 숨기는 것만으로는 막지 않는다.
  - /api/pf/public/{public_id}  : page_visibility == public 일 때만. 공개 활동만.
  - /api/pf/shared/{token}      : 살아 있는 공유 링크. 응답에 noindex.
공유 토큰은 secrets.token_urlsafe(32)(약 256비트) 원문을 **한 번만** 돌려주고,
DB 에는 SHA-256 해시만 둔다. DB 가 새어도 링크를 다시 만들 수 없다.
"""

from __future__ import annotations

import hashlib
import io
import os
import secrets
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Response
from sqlalchemy.orm import Session

from ..auth import require_student
from ..database import get_db
from ..models import User
from . import service as S
from .api_activities import build_timeline
from .models import PfActivity, PfMedia, PfProfile, PfReport, PfShareLink

router = APIRouter(prefix="/api/pf", tags=["portfolio-hub"])

SITE_URL = (os.getenv("DIARY_SITE_URL", "") or "https://diary.ggm.kr").rstrip("/")


def site_url() -> str:
    return (os.getenv("DIARY_SITE_URL", "") or SITE_URL).rstrip("/")


# ── 내 공개 페이지 설정 ──────────────────────────────────────

def profile_out(db: Session, p: PfProfile, user: Optional[User] = None, owner_view=True,
                token: str = "") -> dict:
    avatar = db.get(PfMedia, p.avatar_media_id) if p.avatar_media_id else None
    if avatar is not None and not owner_view and avatar.admin_hidden:
        avatar = None
    avatar_url = ""
    if avatar is not None:
        avatar_url = f"/api/pf/media/{avatar.id}?variant=web" + (
            f"&t={token}" if token else ("" if owner_view else f"&p={p.public_id}"))
    out = {
        "public_id": p.public_id, "display_name": p.display_name, "headline": p.headline,
        "bio": p.bio, "skills": S.jload(p.skills_json, []), "links": S.jload(p.links_json, []),
        "show_timeline": bool(p.show_timeline), "show_gallery": bool(p.show_gallery),
        "avatar_url": avatar_url,
    }
    if owner_view:
        out.update({
            "contact_email": p.contact_email, "contact_phone": p.contact_phone,
            "show_contact": bool(p.show_contact), "show_school": bool(p.show_school),
            "page_visibility": p.page_visibility, "allow_indexing": bool(p.allow_indexing),
            "avatar_media_id": p.avatar_media_id, "featured": S.jload(p.featured_json, []),
            "admin_hidden": bool(p.admin_hidden), "hidden_reason": p.hidden_reason or "",
            "public_url": f"{site_url()}/p/{p.public_id}",
            "school_name": user.school_name if user else "",
        })
    else:
        # 공개 화면에는 학생이 켠 항목만 나간다.
        if p.show_contact:
            out["contact_email"] = p.contact_email
            out["contact_phone"] = p.contact_phone
        if p.show_school and user is not None:
            out["school_name"] = user.school_name or ""
            out["department"] = user.department or ""
    return out


@router.get("/profile")
def get_profile(db: Session = Depends(get_db), user: User = Depends(require_student)):
    return profile_out(db, S.get_or_create_profile(db, user), user)


@router.put("/profile")
def update_profile(payload: dict = Body(...), db: Session = Depends(get_db),
                   user: User = Depends(require_student)):
    p = S.get_or_create_profile(db, user)
    for key, limit in (("display_name", 60), ("headline", 150), ("contact_phone", 30)):
        if key in payload:
            setattr(p, key, str(payload[key] or "").strip()[:limit])
    if "bio" in payload:
        p.bio = str(payload["bio"] or "")[:5000]
    if "contact_email" in payload:
        email = str(payload["contact_email"] or "").strip()[:120]
        if email and ("@" not in email or " " in email):
            raise HTTPException(status_code=400, detail="이메일 형식이 올바르지 않습니다.")
        p.contact_email = email
    if "skills" in payload:
        p.skills_json = S.jdump(S.clean_list(payload["skills"], 20, 30))
    if "links" in payload:
        p.links_json = S.jdump(S.clean_links(payload["links"]))
    for key in ("show_contact", "show_school", "show_timeline", "show_gallery", "allow_indexing"):
        if key in payload:
            setattr(p, key, bool(payload[key]))
    if "page_visibility" in payload:
        if payload["page_visibility"] not in S.VISIBILITIES:
            raise HTTPException(status_code=400, detail="올바르지 않은 공개 범위입니다.")
        p.page_visibility = payload["page_visibility"]
    if p.page_visibility != "public":
        p.allow_indexing = False      # 비공개·링크 전용은 검색엔진 노출 불가
    if "featured" in payload:
        ids = [int(i) for i in (payload["featured"] or [])][:6]
        mine = {a.id for a in db.query(PfActivity.id).filter(PfActivity.owner_id == user.id,
                                                             PfActivity.id.in_(ids or [0]))}
        p.featured_json = S.jdump([i for i in ids if i in mine])
    db.commit()
    return profile_out(db, p, user)


# ── 공유 링크 ───────────────────────────────────────────────

def link_out(l: PfShareLink, token: str = "") -> dict:
    now = datetime.utcnow()
    state = "active"
    if l.revoked_at:
        state = "revoked"
    elif l.expires_at and l.expires_at <= now:
        state = "expired"
    out = {"id": l.id, "scope": l.scope, "activity_id": l.activity_id, "label": l.label,
           "hint": l.token_hint, "expires_at": l.expires_at, "revoked_at": l.revoked_at,
           "view_count": l.view_count, "last_viewed_at": l.last_viewed_at,
           "created_at": l.created_at, "state": state}
    if token:
        out["token"] = token
        out["url"] = f"{site_url()}/pf-share/{token}"
    return out


@router.get("/share-links")
def list_links(db: Session = Depends(get_db), user: User = Depends(require_student)):
    rows = (db.query(PfShareLink).filter(PfShareLink.owner_id == user.id)
            .order_by(PfShareLink.id.desc()).all())
    return [link_out(l) for l in rows]


@router.post("/share-links")
def create_link(payload: dict = Body(...), db: Session = Depends(get_db),
                user: User = Depends(require_student)):
    scope = payload.get("scope") or "profile"
    if scope not in ("profile", "activity"):
        raise HTTPException(status_code=400, detail="공유 범위가 올바르지 않습니다.")
    activity_id = None
    if scope == "activity":
        a = S.own_activity(db, user, int(payload.get("activity_id") or 0))
        if a.visibility == "private":
            a.visibility = "link"     # 학생이 직접 공유를 만들었으므로 링크 공개로 바꾼다
        activity_id = a.id
    else:
        prof = S.get_or_create_profile(db, user)
        if prof.page_visibility == "private":
            prof.page_visibility = "link"
    days = payload.get("expires_in_days")
    expires_at = None
    if days not in (None, "", 0, "0"):
        try:
            days = int(days)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="만료 기간은 숫자(일)로 넣어주세요.")
        if not 1 <= days <= 365:
            raise HTTPException(status_code=400, detail="만료 기간은 1~365일 사이로 정해주세요.")
        expires_at = datetime.utcnow() + timedelta(days=days)
    if db.query(PfShareLink).filter(PfShareLink.owner_id == user.id,
                                    PfShareLink.revoked_at.is_(None)).count() >= 50:
        raise HTTPException(status_code=400, detail="공유 링크가 너무 많습니다. 안 쓰는 링크를 해제해주세요.")
    token = secrets.token_urlsafe(32)
    l = PfShareLink(owner_id=user.id, scope=scope, activity_id=activity_id,
                    token_hash=S.hash_token(token), token_hint=token[:4],
                    label=str(payload.get("label") or "")[:60], expires_at=expires_at)
    db.add(l)
    db.commit()
    db.refresh(l)
    return link_out(l, token)


@router.delete("/share-links/{link_id}")
def revoke_link(link_id: int, db: Session = Depends(get_db),
                user: User = Depends(require_student)):
    l = db.get(PfShareLink, link_id)
    if not l or l.owner_id != user.id:
        raise HTTPException(status_code=404, detail="링크를 찾을 수 없습니다.")
    if not l.revoked_at:
        l.revoked_at = datetime.utcnow()
    db.commit()
    return {"ok": True}


@router.get("/qr")
def qr_png(url: str = Query(..., max_length=500), user: User = Depends(require_student)):
    """우리 사이트 주소만 QR 로 만든다(아무 주소나 찍어 주는 도구가 되지 않게)."""
    if not url.startswith(site_url() + "/"):
        raise HTTPException(status_code=400, detail="이 서비스의 주소만 QR 코드로 만들 수 있습니다.")
    try:
        import segno
    except ImportError:
        raise HTTPException(status_code=503, detail="QR 코드 기능이 준비되지 않았습니다(segno 설치 필요).")
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="png", scale=8, border=2)
    return Response(content=buf.getvalue(), media_type="image/png",
                    headers={"Cache-Control": "private, max-age=3600"})


# ── 공개 화면(로그인 없이) ────────────────────────────────────

def _page_payload(db: Session, prof: PfProfile, ctx: str, link: Optional[PfShareLink],
                  token: str = "") -> dict:
    owner = db.get(User, prof.owner_id)
    q = db.query(PfActivity).filter(PfActivity.owner_id == prof.owner_id,
                                    PfActivity.admin_hidden.is_(False))
    if ctx == "public":
        q = q.filter(PfActivity.visibility == "public")
    else:
        q = q.filter(PfActivity.visibility.in_(("public", "link")))
    rows = q.all()
    ids = [a.id for a in rows]
    tags, media = S.tags_of(db, ids), S.media_of(db, ids, public_only=True)
    p_param = prof.public_id if ctx == "public" else ""

    def out(a, full=False):
        o = S.activity_out(db, a, tags.get(a.id), media.get(a.id), full=full, token=token,
                           owner_view=False)
        if p_param:
            _rewrite_urls(o, p_param)
        return o

    by_id = {a.id: a for a in rows}
    featured_ids = [i for i in S.jload(prof.featured_json, []) if i in by_id]
    if not featured_ids:
        featured_ids = [a.id for a in rows if a.is_featured][:6]
    activities = sorted(rows, key=lambda a: (a.start_date or a.created_at.date()), reverse=True)
    page = {
        "profile": profile_out(db, prof, owner, owner_view=False, token=token),
        "featured": [out(by_id[i]) for i in featured_ids],
        "activities": [out(a, full=True) for a in activities],
        "categories": S.categories(db),
        "indexable": ctx == "public" and bool(prof.allow_indexing),
    }
    if prof.show_timeline:
        tl = build_timeline(db, rows, tags, media, "year", "start", "desc", token=token,
                            owner_view=False)
        if p_param:
            for g in tl["groups"]:
                for it in g["items"]:
                    _rewrite_urls(it, p_param)
        page["timeline"] = tl
    if prof.show_gallery:
        gallery = []
        for a in activities:
            for it in page_images(out(a, full=True)):
                gallery.append({**it, "activity_id": a.id, "activity_title": a.title})
        page["gallery"] = gallery[:60]
    page["achievements"] = [{"id": a.id, "title": a.title, "achievements": a.achievements}
                            for a in activities if (a.achievements or "").strip()]
    return page


def page_images(o: dict):
    return o.get("images") or []


def _rewrite_urls(o: dict, public_id: str) -> None:
    """공개 페이지에서는 사진 주소에 p=public_id 를 붙여 서버가 공개 여부를 확인하게 한다."""
    def fix(m):
        if not m:
            return
        for k in ("url", "thumbnail_url"):
            if m.get(k):
                m[k] = m[k] + f"&p={public_id}"
    fix(o.get("cover"))
    for m in o.get("images") or []:
        fix(m)
    for m in o.get("files") or []:
        fix(m)


@router.get("/public/{public_id}")
def public_page(public_id: str, response: Response, db: Session = Depends(get_db)):
    prof = db.query(PfProfile).filter(PfProfile.public_id == public_id).first()
    if not prof or prof.page_visibility != "public" or prof.admin_hidden:
        raise HTTPException(status_code=404, detail="공개되지 않은 포트폴리오입니다.")
    page = _page_payload(db, prof, "public", None)
    if not page["indexable"]:
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return page


@router.get("/shared/{token}")
def shared_page(token: str, response: Response, db: Session = Depends(get_db)):
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["Referrer-Policy"] = "no-referrer"
    link = S.resolve_share(db, token)
    if not link:
        raise HTTPException(status_code=404, detail="만료되었거나 해제된 공유 링크입니다.")
    prof = db.query(PfProfile).filter(PfProfile.owner_id == link.owner_id).first()
    if prof is None or prof.admin_hidden:
        raise HTTPException(status_code=404, detail="만료되었거나 해제된 공유 링크입니다.")
    link.view_count = (link.view_count or 0) + 1
    link.last_viewed_at = datetime.utcnow()
    db.commit()
    if link.scope == "activity":
        a = db.get(PfActivity, link.activity_id) if link.activity_id else None
        if not S.activity_visible(a, "share", link):
            raise HTTPException(status_code=404, detail="만료되었거나 해제된 공유 링크입니다.")
        media = S.media_of(db, [a.id], public_only=True)
        owner = db.get(User, a.owner_id)
        return {"scope": "activity", "expires_at": link.expires_at,
                "profile": profile_out(db, prof, owner, owner_view=False, token=token),
                "activity": S.activity_out(db, a, S.tags_of(db, [a.id]).get(a.id),
                                           media.get(a.id), full=True, token=token,
                                           owner_view=False)}
    if prof.page_visibility == "private":
        raise HTTPException(status_code=404, detail="만료되었거나 해제된 공유 링크입니다.")
    page = _page_payload(db, prof, "share", link, token=token)
    page["scope"] = "profile"
    page["expires_at"] = link.expires_at
    page["indexable"] = False
    return page


@router.get("/public/{public_id}/activities/{activity_id}")
def public_activity(public_id: str, activity_id: int, response: Response,
                    db: Session = Depends(get_db)):
    prof = db.query(PfProfile).filter(PfProfile.public_id == public_id).first()
    a = db.get(PfActivity, activity_id)
    if (not prof or prof.page_visibility != "public" or prof.admin_hidden or not a
            or a.owner_id != prof.owner_id or not S.activity_visible(a, "public")):
        raise HTTPException(status_code=404, detail="공개되지 않은 포트폴리오입니다.")
    if not prof.allow_indexing:
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
    o = S.activity_out(db, a, S.tags_of(db, [a.id]).get(a.id),
                       S.media_of(db, [a.id], public_only=True).get(a.id), full=True,
                       owner_view=False)
    _rewrite_urls(o, public_id)
    return o


REPORT_REASONS = {"privacy": "개인정보 노출", "inappropriate": "부적절한 사진·내용",
                  "copyright": "저작권 침해", "false": "허위 내용", "other": "기타"}


@router.post("/report")
def report(payload: dict = Body(...), request: Request = None, db: Session = Depends(get_db)):
    """공개 페이지 신고. 로그인 없이 가능하며, 같은 IP 는 하루 10건까지."""
    target_type = payload.get("target_type")
    if target_type not in ("profile", "activity", "media"):
        raise HTTPException(status_code=400, detail="신고 대상이 올바르지 않습니다.")
    reason = payload.get("reason") if payload.get("reason") in REPORT_REASONS else "other"
    try:
        target_id = int(payload.get("target_id") or 0)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="신고 대상이 올바르지 않습니다.")
    owner_id = None
    if target_type == "profile":
        prof = db.query(PfProfile).filter(PfProfile.public_id == str(payload.get("public_id") or "")).first()
        if not prof or prof.page_visibility == "private":
            raise HTTPException(status_code=404, detail="대상을 찾을 수 없습니다.")
        target_id, owner_id = prof.id, prof.owner_id
    elif target_type == "activity":
        a = db.get(PfActivity, target_id)
        if not a or a.visibility == "private":
            raise HTTPException(status_code=404, detail="대상을 찾을 수 없습니다.")
        owner_id = a.owner_id
    else:
        m = db.get(PfMedia, target_id)
        if not m:
            raise HTTPException(status_code=404, detail="대상을 찾을 수 없습니다.")
        owner_id = m.owner_id
    ip = ""
    if request is not None:
        ip = (request.headers.get("x-forwarded-for", "").split(",")[0].strip()
              or (request.client.host if request.client else ""))
    rh = hashlib.sha256(("pfreport:" + ip).encode()).hexdigest()
    since = datetime.utcnow() - timedelta(days=1)
    if db.query(PfReport).filter(PfReport.reporter_hash == rh, PfReport.created_at >= since).count() >= 10:
        raise HTTPException(status_code=429, detail="신고가 너무 많습니다. 내일 다시 시도해주세요.")
    db.add(PfReport(target_type=target_type, target_id=target_id, owner_id=owner_id,
                    reason=reason, detail=str(payload.get("detail") or "")[:500],
                    reporter_hash=rh))
    db.commit()
    return {"ok": True, "message": "신고가 접수되었습니다. 확인 후 조치하겠습니다."}


@router.get("/sitemap.xml")
def sitemap(db: Session = Depends(get_db)):
    """공개 + 검색 허용 페이지만 싣는다. 링크 전용·비공개는 절대 싣지 않는다."""
    rows = (db.query(PfProfile).filter(PfProfile.page_visibility == "public",
                                       PfProfile.allow_indexing.is_(True),
                                       PfProfile.admin_hidden.is_(False)).limit(5000).all())
    from xml.sax.saxutils import escape
    items = "".join(
        f"<url><loc>{escape(site_url())}/p/{escape(p.public_id)}</loc>"
        f"<lastmod>{(p.updated_at or p.created_at):%Y-%m-%d}</lastmod></url>" for p in rows)
    xml = ('<?xml version="1.0" encoding="UTF-8"?>'
           f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{items}</urlset>')
    return Response(content=xml, media_type="application/xml")
