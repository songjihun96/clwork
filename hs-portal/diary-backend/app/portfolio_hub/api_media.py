"""모듈 2 — 사진·파일 업로드, 조회(권한 검사 스트리밍), 설명·대체텍스트, 순서, 대표 이미지.

조회 규칙(백엔드가 매 요청 확인한다):
  - 소유자(Bearer 토큰)  : 모든 변형(original/web/thumbnail/file)
  - 공개 페이지(p=public_id): 공개 프로필 + 공개 활동의 사진(web/thumbnail)·공개 허용 파일
  - 공유 링크(t=token)   : 살아 있는 링크 범위 안의 사진·공개 허용 파일
  - 원본(original)은 소유자만. 관리자 숨김 처리된 것은 소유자 외 아무도 못 본다.
"""

from __future__ import annotations

from typing import List, Optional
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..auth import get_current_user_optional, require_student
from ..database import get_db
from ..models import User
from . import service as S
from . import storage
from .models import PfActivity, PfMedia, PfProfile

router = APIRouter(prefix="/api/pf", tags=["portfolio-hub"])

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


@router.post("/media")
async def upload_media(
    file: UploadFile = File(...),
    activity_id: Optional[int] = Form(None),
    purpose: str = Form("activity"),          # activity / avatar
    caption: str = Form(""), alt_text: str = Form(""),
    db: Session = Depends(get_db), user: User = Depends(require_student),
):
    st = S.all_settings(db)
    if not st["pf.uploads_enabled"]:
        raise HTTPException(status_code=503, detail="지금은 업로드가 잠시 중단되었습니다.")
    a = None
    if purpose == "avatar":
        activity_id = None
    else:
        if not activity_id:
            raise HTTPException(status_code=400, detail="어느 포트폴리오에 올릴지 정해주세요.")
        a = S.own_activity(db, user, activity_id)
        count = db.query(PfMedia).filter(PfMedia.activity_id == a.id).count()
        if count >= st["pf.max_media_per_activity"]:
            raise HTTPException(status_code=400,
                                detail=f"한 포트폴리오에는 {st['pf.max_media_per_activity']}개까지 올릴 수 있습니다.")

    # 한도를 넘는 파일은 끝까지 읽지 않는다(메모리 보호).
    limit_img = st["pf.image_max_mb"] * 1024 * 1024
    limit_file = st["pf.file_max_mb"] * 1024 * 1024
    data = await file.read(max(limit_img, limit_file) + 1)
    name = file.filename or ""
    ext = ("." + name.rsplit(".", 1)[-1].lower()) if "." in name else ""
    is_image = ext in IMAGE_EXTS or (not ext and (file.content_type or "").startswith("image/"))
    if purpose == "avatar" and not is_image:
        raise HTTPException(status_code=400, detail="프로필 사진은 JPG·PNG·WEBP 만 가능합니다.")

    quota = st["pf.user_quota_mb"] * 1024 * 1024
    if S.used_bytes(db, user.id) + len(data) > quota:
        raise HTTPException(status_code=400,
                            detail=f"저장 공간({st['pf.user_quota_mb']}MB)이 가득 찼습니다. 쓰지 않는 사진을 지워주세요.")
    try:
        if is_image:
            info = storage.save_image(user.id, data, limit_img)
            info["name"] = name[:150] or "사진"
        else:
            info = storage.save_file(user.id, name, data, limit_file)
    except storage.StoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    last = None
    if a is not None:
        last = db.query(func.max(PfMedia.sort_order)).filter(PfMedia.activity_id == a.id).scalar()
    m = PfMedia(owner_id=user.id, activity_id=activity_id,
                kind="image" if is_image else "file", original_name=info["name"],
                mime=info["mime"], ext=info["ext"], size_bytes=info["size"],
                storage_key=info["storage_key"], web_key=info.get("web_key", ""),
                thumb_key=info.get("thumb_key", ""), width=info.get("width"),
                height=info.get("height"), caption=caption[:500], alt_text=alt_text[:300],
                sort_order=(last + 1) if last is not None else 0, checksum=info["checksum"])
    db.add(m)
    db.flush()
    if a is not None and is_image and not a.cover_media_id:
        a.cover_media_id = m.id          # 첫 사진이 자동으로 대표 이미지
    if purpose == "avatar":
        prof = S.get_or_create_profile(db, user)
        old = db.get(PfMedia, prof.avatar_media_id) if prof.avatar_media_id else None
        prof.avatar_media_id = m.id
        if old and old.owner_id == user.id and old.activity_id is None:
            storage.delete_files(old.storage_key, old.web_key, old.thumb_key)
            db.delete(old)
    db.commit()
    db.refresh(m)
    return S.media_out(m)


def _viewer_can_see(db: Session, m: PfMedia, user: Optional[User], t: str, p: str) -> bool:
    if user is not None and m.owner_id == user.id:
        return True
    if m.admin_hidden:
        return False
    if m.activity_id is None:
        # 프로필 사진: 프로필이 보이는 상황이면 보인다.
        prof = db.query(PfProfile).filter(PfProfile.owner_id == m.owner_id).first()
        if not prof or prof.avatar_media_id != m.id or prof.admin_hidden:
            return False
        if p and prof.public_id == p and prof.page_visibility == "public":
            return True
        link = S.resolve_share(db, t) if t else None
        return bool(link and link.owner_id == m.owner_id and link.scope == "profile"
                    and prof.page_visibility != "private")
    a = db.get(PfActivity, m.activity_id)
    if a is None:
        return False
    if m.kind == "file" and not m.is_public:
        return False
    if p:
        prof = db.query(PfProfile).filter(PfProfile.public_id == p).first()
        if (prof and prof.owner_id == a.owner_id and prof.page_visibility == "public"
                and not prof.admin_hidden and S.activity_visible(a, "public")):
            return True
    if t:
        link = S.resolve_share(db, t)
        if link and S.activity_visible(a, "share", link):
            if link.scope == "profile":
                prof = db.query(PfProfile).filter(PfProfile.owner_id == a.owner_id).first()
                return bool(prof and prof.page_visibility != "private" and not prof.admin_hidden)
            return True
    return False


@router.get("/media/{media_id}")
def get_media(media_id: int,
              variant: str = Query("web", pattern="^(original|web|thumbnail|file)$"),
              t: str = Query("", max_length=128), p: str = Query("", max_length=32),
              download: int = 0,
              user: Optional[User] = Depends(get_current_user_optional),
              db: Session = Depends(get_db)):
    m = db.get(PfMedia, media_id)
    # 없는 것과 볼 수 없는 것을 구분하지 않는다(존재 여부 노출 방지).
    if not m or not _viewer_can_see(db, m, user, t, p):
        raise HTTPException(status_code=404, detail="파일을 찾을 수 없습니다.")
    is_owner = user is not None and m.owner_id == user.id
    if m.kind == "image":
        if variant == "original" and not is_owner:
            raise HTTPException(status_code=404, detail="파일을 찾을 수 없습니다.")
        key = {"original": m.storage_key, "web": m.web_key, "thumbnail": m.thumb_key,
               "file": m.web_key}[variant] or m.storage_key
        media_type = m.mime if variant == "original" else "image/webp"
    else:
        key, media_type = m.storage_key, m.mime
    path = storage.path_of(key)
    if path is None:
        raise HTTPException(status_code=404, detail="파일을 찾을 수 없습니다.")
    headers = {
        # 소유자 화면은 개인 캐시만, 공개 화면은 짧게 공용 캐시.
        "Cache-Control": "private, max-age=300" if is_owner else "public, max-age=300",
        "X-Content-Type-Options": "nosniff",
        "X-Robots-Tag": "noindex" if (t or is_owner) else "all",
    }
    if m.kind == "file" or download:
        fname = m.original_name or f"file{m.ext}"
        headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(fname)}"
    return FileResponse(path, media_type=media_type, headers=headers)


@router.put("/media/{media_id}")
def update_media(media_id: int, payload: dict = Body(...), db: Session = Depends(get_db),
                 user: User = Depends(require_student)):
    m = S.own_media(db, user, media_id)
    if "caption" in payload:
        m.caption = str(payload["caption"] or "")[:500]
    if "alt_text" in payload:
        m.alt_text = str(payload["alt_text"] or "")[:300]
    if "is_public" in payload:
        m.is_public = bool(payload["is_public"])
    db.commit()
    return S.media_out(m)


@router.delete("/media/{media_id}")
def delete_media(media_id: int, db: Session = Depends(get_db),
                 user: User = Depends(require_student)):
    m = S.own_media(db, user, media_id)
    if m.activity_id:
        a = db.get(PfActivity, m.activity_id)
        if a and a.cover_media_id == m.id:
            nxt = (db.query(PfMedia).filter(PfMedia.activity_id == a.id, PfMedia.id != m.id,
                                            PfMedia.kind == "image")
                   .order_by(PfMedia.sort_order).first())
            a.cover_media_id = nxt.id if nxt else None
    prof = db.query(PfProfile).filter(PfProfile.owner_id == user.id).first()
    if prof and prof.avatar_media_id == m.id:
        prof.avatar_media_id = None
    storage.delete_files(m.storage_key, m.web_key, m.thumb_key)
    db.delete(m)
    db.commit()
    return {"ok": True}


@router.post("/activities/{activity_id}/media/order")
def reorder_media(activity_id: int, payload: dict = Body(...), db: Session = Depends(get_db),
                  user: User = Depends(require_student)):
    a = S.own_activity(db, user, activity_id)
    ids: List[int] = [int(i) for i in (payload.get("ids") or [])]
    rows = {m.id: m for m in db.query(PfMedia).filter(PfMedia.activity_id == a.id).all()}
    if set(ids) - set(rows):
        raise HTTPException(status_code=400, detail="이 포트폴리오의 파일이 아닌 것이 섞여 있습니다.")
    order = ids + [i for i in sorted(rows, key=lambda k: rows[k].sort_order) if i not in ids]
    for idx, mid in enumerate(order):
        rows[mid].sort_order = idx
    db.commit()
    return {"ok": True, "ids": order}


@router.post("/activities/{activity_id}/cover")
def set_cover(activity_id: int, payload: dict = Body(...), db: Session = Depends(get_db),
              user: User = Depends(require_student)):
    a = S.own_activity(db, user, activity_id)
    mid = payload.get("media_id")
    if mid is not None:
        m = S.own_media(db, user, int(mid))
        if m.activity_id != a.id or m.kind != "image":
            raise HTTPException(status_code=400, detail="이 포트폴리오의 사진만 대표로 고를 수 있습니다.")
    a.cover_media_id = int(mid) if mid is not None else None
    db.commit()
    return {"ok": True, "cover_media_id": a.cover_media_id}
