"""모듈 8 — 관리자: 전체·사용자별 조회, 검색·필터, 카테고리, 신고, 공개 제한,
부적절한 사진 숨김, 저장 용량·AI·PDF 통계, 업로드 제한 설정, 조치 로그.

기존 RBAC(require_admin)를 그대로 쓴다. 관리자에게도 필요 이상 개인정보를 보이지
않는다 — 이름은 가리고(홍*동), 연락처·자기소개 본문·비공개 활동 본문은 내려주지
않는다. 모든 조치는 기존 AuditLog 에 남긴다(pf.admin.*).
"""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from ..auth import require_admin
from ..database import get_db
from ..models import AuditLog, Setting, User
from . import service as S
from .models import (PfActivity, PfAiHistory, PfExport, PfMedia, PfProfile, PfReport,
                     PfShareLink)

router = APIRouter(prefix="/api/pf/admin", tags=["portfolio-hub-admin"])


def _audit(db: Session, request: Request, admin: User, action: str, target_type: str,
           target_id, detail: str = "") -> None:
    ip = ""
    if request is not None:
        ip = (request.headers.get("x-forwarded-for", "").split(",")[0].strip()
              or (request.client.host if request.client else ""))
    db.add(AuditLog(actor_id=admin.id, actor_email=(admin.email or "")[:120], actor_role="admin",
                    action=f"pf.admin.{action}"[:60], target_type=target_type[:40],
                    target_id=str(target_id)[:40], detail=detail[:300], ip=ip[:45]))


@router.get("/stats")
def stats(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    now = datetime.utcnow()
    d7, d30 = now - timedelta(days=7), now - timedelta(days=30)
    storage_total = int(db.query(func.coalesce(func.sum(PfMedia.size_bytes), 0)).scalar() or 0)
    top = (db.query(PfMedia.owner_id, func.sum(PfMedia.size_bytes), func.count(PfMedia.id))
           .group_by(PfMedia.owner_id).order_by(func.sum(PfMedia.size_bytes).desc()).limit(10).all())
    users = {u.id: u for u in db.query(User).filter(User.id.in_([t[0] for t in top] or [0]))}
    ai_by_kind = dict(db.query(PfAiHistory.kind, func.count(PfAiHistory.id))
                      .filter(PfAiHistory.created_at >= d30).group_by(PfAiHistory.kind).all())
    ai_by_status = dict(db.query(PfAiHistory.status, func.count(PfAiHistory.id))
                        .filter(PfAiHistory.created_at >= d30).group_by(PfAiHistory.status).all())
    return {
        "activities": {
            "total": db.query(PfActivity).count(),
            "public": db.query(PfActivity).filter(PfActivity.visibility == "public").count(),
            "link": db.query(PfActivity).filter(PfActivity.visibility == "link").count(),
            "hidden": db.query(PfActivity).filter(PfActivity.admin_hidden.is_(True)).count(),
            "new_7d": db.query(PfActivity).filter(PfActivity.created_at >= d7).count(),
            "authors": db.query(func.count(func.distinct(PfActivity.owner_id))).scalar() or 0,
        },
        "profiles": {
            "public": db.query(PfProfile).filter(PfProfile.page_visibility == "public").count(),
            "indexable": db.query(PfProfile).filter(PfProfile.allow_indexing.is_(True)).count(),
        },
        "share_links": {
            "active": db.query(PfShareLink).filter(PfShareLink.revoked_at.is_(None)).count(),
            "views": int(db.query(func.coalesce(func.sum(PfShareLink.view_count), 0)).scalar() or 0),
        },
        "storage": {
            "total_mb": round(storage_total / 1024 / 1024, 2),
            "images": db.query(PfMedia).filter(PfMedia.kind == "image").count(),
            "files": db.query(PfMedia).filter(PfMedia.kind == "file").count(),
            "top_users": [{"owner_id": oid, "name": S.mask_name(users[oid].name if oid in users else ""),
                           "school": users[oid].school_name if oid in users else "",
                           "mb": round((b or 0) / 1024 / 1024, 2), "count": c} for oid, b, c in top],
        },
        "ai_30d": {"by_kind": ai_by_kind, "by_status": ai_by_status,
                   "total": sum(ai_by_kind.values())},
        "pdf": {
            "total": db.query(PfExport).count(),
            "last_30d": db.query(PfExport).filter(PfExport.created_at >= d30).count(),
            "failed_30d": db.query(PfExport).filter(PfExport.created_at >= d30,
                                                    PfExport.status == "failed").count(),
            "avg_pages": round(float(db.query(func.avg(PfExport.page_count))
                                     .filter(PfExport.status == "done").scalar() or 0), 1),
        },
        "reports_open": db.query(PfReport).filter(PfReport.status == "open").count(),
    }


@router.get("/activities")
def list_all(q: str = "", owner_id: int = 0, school: str = "", category: str = "",
             visibility: str = "", hidden: str = "", page: int = Query(1, ge=1),
             size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db),
             admin: User = Depends(require_admin)):
    qry = db.query(PfActivity, User).join(User, User.id == PfActivity.owner_id)
    if q.strip():
        like = f"%{q.strip()}%"
        qry = qry.filter(or_(PfActivity.title.ilike(like), User.name.ilike(like)))
    if owner_id:
        qry = qry.filter(PfActivity.owner_id == owner_id)
    if school.strip():
        qry = qry.filter(User.school_name.ilike(f"%{school.strip()}%"))
    if category:
        qry = qry.filter(PfActivity.category == category)
    if visibility in S.VISIBILITIES:
        qry = qry.filter(PfActivity.visibility == visibility)
    if hidden in ("1", "0"):
        qry = qry.filter(PfActivity.admin_hidden.is_(hidden == "1"))
    total = qry.count()
    rows = qry.order_by(PfActivity.id.desc()).offset((page - 1) * size).limit(size).all()
    ids = [a.id for a, _ in rows]
    counts = dict(db.query(PfMedia.activity_id, func.count(PfMedia.id))
                  .filter(PfMedia.activity_id.in_(ids or [0])).group_by(PfMedia.activity_id).all())
    items = []
    for a, u in rows:
        items.append({
            "id": a.id, "title": a.title, "category": a.category,
            "category_label": S.category_label(db, a.category), "visibility": a.visibility,
            "status": a.status, "admin_hidden": bool(a.admin_hidden), "hidden_reason": a.hidden_reason,
            "media_count": counts.get(a.id, 0), "created_at": a.created_at,
            "owner": {"id": u.id, "name": S.mask_name(u.name), "school": u.school_name or "",
                      "grade": u.grade},
        })
    return {"items": items, "total": total, "page": page, "size": size,
            "pages": max(1, (total + size - 1) // size)}


@router.get("/activities/{activity_id}")
def view_one(activity_id: int, request: Request, db: Session = Depends(get_db),
             admin: User = Depends(require_admin)):
    """조치 판단용 열람. 비공개 활동은 본문을 내려주지 않고, 열람 자체를 기록한다."""
    a = db.get(PfActivity, activity_id)
    if not a:
        raise HTTPException(status_code=404, detail="포트폴리오를 찾을 수 없습니다.")
    media = S.media_of(db, [a.id]).get(a.id, [])
    out = S.activity_out(db, a, S.tags_of(db, [a.id]).get(a.id), media,
                         full=a.visibility != "private", owner_view=True)
    out["images_admin"] = [{"id": m.id, "thumbnail_url": f"/api/pf/admin/media/{m.id}",
                            "admin_hidden": bool(m.admin_hidden), "caption": m.caption}
                           for m in media if m.kind == "image"]
    if a.visibility == "private":
        out["notice"] = "비공개 포트폴리오라 본문은 표시하지 않습니다."
    _audit(db, request, admin, "view", "pf_activity", a.id)
    db.commit()
    return out


@router.get("/media/{media_id}")
def admin_media(media_id: int, request: Request, db: Session = Depends(get_db),
                admin: User = Depends(require_admin)):
    """신고된 사진 확인용(썸네일만). 열람을 기록한다."""
    from fastapi.responses import FileResponse
    from . import storage
    m = db.get(PfMedia, media_id)
    if not m or m.kind != "image":
        raise HTTPException(status_code=404, detail="사진을 찾을 수 없습니다.")
    path = storage.path_of(m.thumb_key or m.web_key)
    if path is None:
        raise HTTPException(status_code=404, detail="사진을 찾을 수 없습니다.")
    _audit(db, request, admin, "media_view", "pf_media", m.id)
    db.commit()
    return FileResponse(path, media_type="image/webp", headers={"Cache-Control": "no-store"})


@router.post("/activities/{activity_id}/restrict")
def restrict(activity_id: int, request: Request, payload: dict = Body(default={}),
             db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    a = db.get(PfActivity, activity_id)
    if not a:
        raise HTTPException(status_code=404, detail="포트폴리오를 찾을 수 없습니다.")
    hide = bool(payload.get("hidden", True))
    reason = str(payload.get("reason") or "").strip()[:300]
    if hide and not reason:
        raise HTTPException(status_code=400, detail="공개 제한 사유를 적어주세요(학생에게 보입니다).")
    a.admin_hidden = hide
    a.hidden_reason = reason if hide else ""
    _audit(db, request, admin, "restrict" if hide else "unrestrict", "pf_activity", a.id, reason)
    db.commit()
    return {"ok": True, "admin_hidden": a.admin_hidden}


@router.post("/media/{media_id}/hide")
def hide_media(media_id: int, request: Request, payload: dict = Body(default={}),
               db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    m = db.get(PfMedia, media_id)
    if not m:
        raise HTTPException(status_code=404, detail="파일을 찾을 수 없습니다.")
    m.admin_hidden = bool(payload.get("hidden", True))
    _audit(db, request, admin, "media_hide" if m.admin_hidden else "media_unhide", "pf_media",
           m.id, str(payload.get("reason") or "")[:300])
    db.commit()
    return {"ok": True, "admin_hidden": m.admin_hidden}


@router.post("/profiles/{owner_id}/restrict")
def restrict_profile(owner_id: int, request: Request, payload: dict = Body(default={}),
                     db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    p = db.query(PfProfile).filter(PfProfile.owner_id == owner_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="공개 페이지를 찾을 수 없습니다.")
    p.admin_hidden = bool(payload.get("hidden", True))
    p.hidden_reason = str(payload.get("reason") or "")[:300] if p.admin_hidden else ""
    _audit(db, request, admin, "profile_restrict" if p.admin_hidden else "profile_unrestrict",
           "pf_profile", p.id, p.hidden_reason)
    db.commit()
    return {"ok": True, "admin_hidden": p.admin_hidden}


@router.get("/reports")
def reports(status: str = "open", db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    q = db.query(PfReport)
    if status in ("open", "resolved", "dismissed"):
        q = q.filter(PfReport.status == status)
    rows = q.order_by(PfReport.id.desc()).limit(200).all()
    return [{"id": r.id, "target_type": r.target_type, "target_id": r.target_id,
             "owner_id": r.owner_id, "reason": r.reason, "detail": r.detail, "status": r.status,
             "handled_note": r.handled_note, "created_at": r.created_at,
             "handled_at": r.handled_at} for r in rows]


@router.post("/reports/{report_id}")
def handle_report(report_id: int, request: Request, payload: dict = Body(...),
                  db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    r = db.get(PfReport, report_id)
    if not r:
        raise HTTPException(status_code=404, detail="신고를 찾을 수 없습니다.")
    if payload.get("status") not in ("resolved", "dismissed", "open"):
        raise HTTPException(status_code=400, detail="처리 상태가 올바르지 않습니다.")
    r.status = payload["status"]
    r.handled_note = str(payload.get("note") or "")[:300]
    r.handled_by = admin.id
    r.handled_at = datetime.utcnow()
    _audit(db, request, admin, "report_" + r.status, "pf_report", r.id, r.handled_note)
    db.commit()
    return {"ok": True}


@router.get("/settings")
def get_settings(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    return {"settings": S.all_settings(db), "categories": S.categories(db)}


@router.put("/settings")
def put_settings(request: Request, payload: dict = Body(...), db: Session = Depends(get_db),
                 admin: User = Depends(require_admin)):
    bounds = {"pf.image_max_mb": (1, 50), "pf.file_max_mb": (1, 100),
              "pf.max_media_per_activity": (1, 100), "pf.user_quota_mb": (10, 10000),
              "pf.ai_daily_limit": (0, 1000), "pf.ai_photo_daily_limit": (0, 500),
              "pf.pdf_daily_limit": (1, 500), "pf.uploads_enabled": (0, 1)}
    changed = []
    for key, value in (payload.get("settings") or {}).items():
        if key not in bounds:
            raise HTTPException(status_code=400, detail=f"알 수 없는 설정입니다: {key}")
        try:
            v = int(value)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail=f"{key} 는 숫자여야 합니다.")
        lo, hi = bounds[key]
        if not lo <= v <= hi:
            raise HTTPException(status_code=400, detail=f"{key} 는 {lo}~{hi} 사이여야 합니다.")
        S.set_setting(db, key, v)
        changed.append(f"{key}={v}")
    if "categories" in payload:
        valid = {k for k, _ in S.SERVICE["categories"]}
        clean = {}
        for c in payload["categories"] or []:
            if isinstance(c, dict) and c.get("key") in valid:
                clean[c["key"]] = {"label": str(c.get("label") or "")[:20],
                                   "enabled": bool(c.get("enabled", True))}
        row = db.get(Setting, "pf.categories")
        if row is None:
            db.add(Setting(key="pf.categories", value=S.jdump(clean)))
        else:
            row.value = S.jdump(clean)
        changed.append("categories")
    _audit(db, request, admin, "settings", "settings", "pf", ", ".join(changed))
    db.commit()
    return {"settings": S.all_settings(db), "categories": S.categories(db)}


@router.get("/logs")
def logs(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    rows = (db.query(AuditLog).filter(AuditLog.action.like("pf.admin.%"))
            .order_by(AuditLog.id.desc()).limit(200).all())
    return [{"id": r.id, "actor": r.actor_email, "action": r.action, "target_type": r.target_type,
             "target_id": r.target_id, "detail": r.detail, "created_at": r.created_at} for r in rows]
