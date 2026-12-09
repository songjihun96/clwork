"""모듈 5 — PDF 생성·다운로드 API.

PDF 에는 비공개 자료까지 들어갈 수 있으므로 **본인만** 만들 수 있다
(require_student + owner_id 필터). 공유 링크·공개 페이지에서는 만들 수 없다.
inline=1 이면 브라우저 미리보기(인쇄 포함), 아니면 내려받기.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from ..auth import require_student
from ..database import get_db
from ..models import AuditLog, User
from . import pdf as pdfmod
from . import service as S
from .api_public import profile_out
from .models import PfActivity, PfExport, PfMedia

router = APIRouter(prefix="/api/pf", tags=["portfolio-hub"])


@router.post("/export/pdf")
def export_pdf(payload: dict = Body(default={}), db: Session = Depends(get_db),
               user: User = Depends(require_student)):
    since = datetime.utcnow() - timedelta(days=1)
    limit = S.get_setting(db, "pf.pdf_daily_limit")
    if db.query(PfExport).filter(PfExport.owner_id == user.id, PfExport.created_at >= since).count() >= limit:
        raise HTTPException(status_code=429, detail=f"PDF 는 하루 {limit}번까지 만들 수 있습니다.")

    q = db.query(PfActivity).filter(PfActivity.owner_id == user.id)
    ids = [int(i) for i in (payload.get("activity_ids") or [])]
    if ids:
        q = q.filter(PfActivity.id.in_(ids))
    cats = [c for c in (payload.get("categories") or []) if S.valid_category(c)]
    if cats:
        q = q.filter(PfActivity.category.in_(cats))
    d_from = S.parse_date(payload.get("date_from"))
    d_to = S.parse_date(payload.get("date_to"))
    if d_from:
        q = q.filter((PfActivity.end_date.is_(None) & (PfActivity.start_date >= d_from))
                     | (PfActivity.end_date >= d_from))
    if d_to:
        q = q.filter(PfActivity.start_date <= d_to)
    if payload.get("published_only"):
        q = q.filter(PfActivity.status == "published")
    rows = q.all()
    if not rows:
        raise HTTPException(status_code=400, detail="조건에 맞는 포트폴리오가 없습니다.")
    order = payload.get("order") or "start_asc"
    if ids and order == "selected":
        pos = {i: n for n, i in enumerate(ids)}
        rows.sort(key=lambda a: pos.get(a.id, 0))
    else:
        rows.sort(key=lambda a: (a.start_date or a.created_at.date(), a.id),
                  reverse=(order == "start_desc"))

    aids = [a.id for a in rows]
    tags, media = S.tags_of(db, aids), S.media_of(db, aids)
    acts = []
    for a in rows:
        o = S.activity_out(db, a, tags.get(a.id), media.get(a.id), full=True)
        o["_media"] = media.get(a.id, [])
        acts.append(o)

    prof = profile_out(db, S.get_or_create_profile(db, user), user)
    options = {k: payload.get(k) for k in ("title", "closing", "orientation", "include_school",
                                           "include_contact", "photos_per_activity")}
    for k, default in (("include_photos", True), ("include_details", True),
                       ("include_profile", True), ("include_gallery", True),
                       ("page_numbers", True), ("show_date", True)):
        options[k] = bool(payload.get(k, default))
    cover_id = payload.get("cover_media_id")
    if cover_id:
        m = db.get(PfMedia, int(cover_id))
        if not m or m.owner_id != user.id or m.kind != "image":
            raise HTTPException(status_code=400, detail="표지 사진을 찾을 수 없습니다.")
        options["_cover_key"] = m.web_key or m.storage_key
    name = (prof.get("display_name") or user.name or "학생").strip()
    try:
        data, pages = pdfmod.build(name, prof, acts, options)
    except RuntimeError as exc:
        db.add(PfExport(owner_id=user.id, options_json=S.jdump({"error": "font"}), status="failed"))
        db.commit()
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        print(f"[포트폴리오 PDF] 실패: {type(exc).__name__}: {exc}", flush=True)
        db.add(PfExport(owner_id=user.id, status="failed"))
        db.commit()
        raise HTTPException(status_code=500, detail="PDF 를 만들지 못했습니다. 잠시 후 다시 시도해주세요.")

    safe_opts = {k: v for k, v in options.items() if not k.startswith("_")}
    safe_opts.update({"activity_ids": aids, "categories": cats,
                      "date_from": str(d_from or ""), "date_to": str(d_to or "")})
    db.add(PfExport(owner_id=user.id, options_json=S.jdump(safe_opts), activity_count=len(rows),
                    page_count=pages, size_bytes=len(data)))
    db.add(AuditLog(actor_id=user.id, actor_email=(user.email or "")[:120], actor_role="student",
                    action="pf.export_pdf", target_type="pf_export", detail=f"{len(rows)}건 {pages}쪽"))
    db.commit()
    fname = pdfmod.filename(name)
    kind = "inline" if payload.get("inline") else "attachment"
    return Response(content=data, media_type="application/pdf", headers={
        "Content-Disposition": f"{kind}; filename=\"portfolio.pdf\"; filename*=UTF-8''{quote(fname)}",
        "X-Page-Count": str(pages), "Cache-Control": "no-store",
    })


@router.get("/exports")
def export_history(db: Session = Depends(get_db), user: User = Depends(require_student)):
    rows = (db.query(PfExport).filter(PfExport.owner_id == user.id)
            .order_by(PfExport.id.desc()).limit(20).all())
    return [{"id": e.id, "created_at": e.created_at, "activity_count": e.activity_count,
             "page_count": e.page_count, "size": e.size_bytes, "status": e.status}
            for e in rows]
