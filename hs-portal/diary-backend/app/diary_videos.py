"""기록해 영상(2026-10-31) — 무료 영상은 누구나, 유료 영상은 기록해 이용권 구매자만.

**누가 유료 영상을 보나**(video_access)
  · 학생: 학교가 산 이용권 좌석을 받은 학생(자기소개서·연구 어느 쪽이든), 또는 예전에 개인 이용권을 사서 기간이 남은 학생.
    첫 달 무료 체험만 쓰는 학생은 '구매자'가 아니라 빠진다(INCLUDE_TRIAL 로 바꿀 수 있다).
  · 선생님·학교 계정: 그 학교에 기간이 남은 이용권이 있으면 본다(산 쪽이 학교라서).
  · 관리자: 늘 본다.
구매자가 아니면 유료 영상은 **목록에도 나오지 않는다** — 개수만 알려 "이용권이 있으면 N개를 더 볼 수 있어요"라고 안내한다.

**파일을 지키는 방법**(UDJ 합격생 영상과 같은 방식)
  · 올린 파일은 MEDIA_ROOT/videos/ 에 두고(배포 zip 이 덮어쓰지 않는 곳) 정적 폴더로 내보내지 않는다.
  · 유료 영상은 상세를 열 때 받은 시청 티켓(3시간, 그 학생·그 영상 전용)으로만 재생된다. 재생 요청마다 이용권을 다시 확인한다.
  · 화면에 보는 사람 이름을 겹쳐 띄운다(녹화는 웹에서 못 막으므로 유출 출처를 드러내는 쪽).
  · 무료 영상은 티켓 없이 재생되고, 유튜브 링크로도 걸 수 있다. 유료는 유튜브를 허용하지 않는다(링크가 새면 막을 수 없다).

**큰 파일 올리기** — 기록해 nginx 는 요청 하나를 12MB 로 막는다. 그래서 화면이 8MB 조각으로 나눠 차례로 올리고,
서버가 이어 붙인다(nginx 설정을 바꾸지 않아도 된다). 중간에 끊기면 받은 조각부터 이어 올린다.
"""
from __future__ import annotations

import os
import re
import secrets
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from jose import JWTError, jwt
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .auth import ALGORITHM, SECRET_KEY, get_current_user_optional, require_admin
from .database import get_db
from .models import DiaryVideo, Role, Subscription, User

router = APIRouter(prefix="/api", tags=["diary-videos"])

MEDIA_ROOT = Path(os.getenv("MEDIA_ROOT", str(Path(__file__).resolve().parent.parent / "media")))
CHUNK_MAX = 8 * 1024 * 1024
VIDEO_MAX = int(os.getenv("DIARY_VIDEO_MAX_MB", "2048")) * 1024 * 1024
TICKET_MINUTES = 180
INCLUDE_TRIAL = False
MIME = {".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime", ".m4v": "video/mp4"}
_YT = re.compile(r"(?:youtu\.be/|youtube\.com/(?:watch\?(?:.*&)?v=|embed/|shorts/|live/))([A-Za-z0-9_-]{11})")


def _dir() -> Path:
    d = MEDIA_ROOT / "videos"
    d.mkdir(parents=True, exist_ok=True)
    return d


def youtube_id(url: str) -> str:
    url = (url or "").strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", url):
        return url
    m = _YT.search(url)
    return m.group(1) if m else ""


def video_access(db: Session, user: Optional[User]) -> bool:
    """기록해 이용권 구매자인가(유료 영상)."""
    from .main import school_seat, subscription_active
    if user is None:
        return False
    if user.role == Role.admin:
        return True
    now = datetime.utcnow()
    if user.role in (Role.teacher, Role.school):
        return any((s := school_seat(db, user.school_id, p)) is not None and s.expires_at > now
                   for p in ("essay", "research"))
    if user.role != Role.student:
        return False
    if subscription_active(db, user, "research"):
        return True
    if not subscription_active(db, user, "essay"):
        return False
    if INCLUDE_TRIAL:
        return True
    # 'essay' 가 열린 까닭이 무료 체험뿐이면 구매자가 아니다.
    old = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    if old and old.expires_at > now:
        return True
    seat = school_seat(db, user.school_id, "essay")
    if seat and seat.expires_at > now:
        from .models import SeatHolder
        if db.query(SeatHolder).filter(SeatHolder.school_id == user.school_id, SeatHolder.user_id == user.id,
                                       SeatHolder.product == "essay").first():
            return True
    return False      # 남은 까닭은 첫 달 무료 체험뿐이다


def _ticket(user_id: int, video_id: int) -> str:
    return jwt.encode({"sub": str(user_id), "vid": video_id, "p": "diary_video",
                       "exp": int(time.time()) + TICKET_MINUTES * 60}, SECRET_KEY, algorithm=ALGORITHM)


def _read_ticket(token: str, video_id: int) -> Optional[int]:
    try:
        d = jwt.decode(token or "", SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        return None
    if d.get("p") != "diary_video" or d.get("vid") != video_id:
        return None
    try:
        return int(d.get("sub"))
    except (TypeError, ValueError):
        return None


def _watermark(user: User) -> str:
    email = (user.email or "").split("@")[0]
    return f"{user.name or ''} · {email[:2]}***"


def _ready(v: DiaryVideo) -> bool:
    return v.source == "youtube" and bool(v.youtube_id) or v.source == "upload" and v.upload_done and bool(v.file_name)


def _card(v: DiaryVideo) -> dict:
    return {"id": v.id, "title": v.title, "description": v.description or "", "tier": v.tier, "source": v.source,
            "thumbnail": f"https://i.ytimg.com/vi/{v.youtube_id}/hqdefault.jpg" if v.source == "youtube" else "",
            "view_count": v.view_count or 0}


# ── 보는 쪽 ────────────────────────────────────────────────────
@router.get("/videos")
def list_videos(db: Session = Depends(get_db), user: Optional[User] = Depends(get_current_user_optional)):
    """공개된 영상. 무료는 누구나, 유료는 구매자에게만 목록에 나온다(아니면 개수만)."""
    rows = [v for v in db.query(DiaryVideo).filter(DiaryVideo.is_published.is_(True))
            .order_by(DiaryVideo.sort_order, DiaryVideo.id.desc()).all() if _ready(v)]
    access = video_access(db, user)
    return {"access": access, "logged_in": user is not None,
            "items": [_card(v) for v in rows if v.tier == "free" or access],
            "locked_count": 0 if access else sum(1 for v in rows if v.tier == "paid")}


@router.get("/videos/{video_id}")
def get_video(video_id: int, db: Session = Depends(get_db), user: Optional[User] = Depends(get_current_user_optional)):
    v = db.get(DiaryVideo, video_id)
    if not v or not v.is_published or not _ready(v):
        raise HTTPException(status_code=404, detail="영상을 찾을 수 없어요.")
    if v.tier == "paid" and not video_access(db, user):
        # 유료 영상이 있다는 사실과 제목도 구매자가 아니면 내주지 않는다.
        raise HTTPException(status_code=404 if user is None else 402,
                            detail="기록해 이용권이 있어야 볼 수 있는 영상이에요." if user else "영상을 찾을 수 없어요.")
    v.view_count = (v.view_count or 0) + 1
    db.commit()
    out = _card(v)
    if v.source == "youtube":
        out["youtube_id"] = v.youtube_id
    else:
        out["src"] = f"/api/videos/{v.id}/stream" + (f"?t={_ticket(user.id, v.id)}" if v.tier == "paid" else "")
        out["mime"] = v.mime or "video/mp4"
    out["watermark"] = _watermark(user) if v.tier == "paid" and user else ""
    return out


@router.get("/videos/{video_id}/stream")
def stream_video(video_id: int, t: str = Query(""), db: Session = Depends(get_db)):
    """파일을 흘려보낸다(Range 요청 지원 — 넘겨 보기). 유료는 티켓·이용권을 다시 확인한다."""
    v = db.get(DiaryVideo, video_id)
    if not v or not v.is_published or v.source != "upload" or not v.upload_done or not v.file_name:
        raise HTTPException(status_code=404, detail="영상을 찾을 수 없어요.")
    if v.tier == "paid":
        uid = _read_ticket(t, v.id)
        user = db.get(User, uid) if uid else None
        if not user or not user.is_active or not video_access(db, user):
            raise HTTPException(status_code=403, detail="시청 권한이 없거나 시간이 지났어요. 화면을 새로고침해 주세요.")
    path = _dir() / v.file_name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="영상 파일이 없어요.")
    return FileResponse(path, media_type=v.mime or "video/mp4",
                        headers={"Cache-Control": "private, no-store" if v.tier == "paid" else "public, max-age=3600",
                                 "Content-Disposition": "inline"})


# ── 관리자 ─────────────────────────────────────────────────────
class VideoIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=3000)
    tier: str = Field(pattern="^(free|paid)$")
    source: str = Field(pattern="^(upload|youtube)$")
    youtube_url: str = Field(default="", max_length=300)
    is_published: bool = False
    sort_order: int = Field(default=0, ge=-1000, le=1000)


def _admin_out(v: DiaryVideo) -> dict:
    return {**_card(v), "youtube_id": v.youtube_id or "", "is_published": bool(v.is_published),
            "sort_order": v.sort_order, "upload_done": bool(v.upload_done), "upload_parts": v.upload_parts or 0,
            "size_bytes": v.size_bytes, "ready": _ready(v), "updated_at": v.updated_at}


def _apply(v: DiaryVideo, p: VideoIn) -> None:
    if p.source == "youtube":
        if p.tier == "paid":
            raise HTTPException(status_code=422, detail="유료 영상은 파일로 올려 주세요. 유튜브 링크는 새면 막을 수 없어요.")
        yid = youtube_id(p.youtube_url)
        if not yid:
            raise HTTPException(status_code=422, detail="유튜브 주소를 확인해 주세요(예: https://youtu.be/xxxxxxxxxxx).")
        v.youtube_id = yid
    if p.is_published and not (p.source == "youtube" or v.upload_done):
        raise HTTPException(status_code=422, detail="영상 파일을 다 올린 뒤에 공개할 수 있어요.")
    v.title, v.description, v.tier, v.source = p.title.strip(), p.description.strip(), p.tier, p.source
    v.is_published, v.sort_order = p.is_published, p.sort_order


@router.get("/admin/videos")
def admin_videos(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    rows = db.query(DiaryVideo).order_by(DiaryVideo.sort_order, DiaryVideo.id.desc()).all()
    return {"items": [_admin_out(v) for v in rows], "chunk_max": CHUNK_MAX, "video_max": VIDEO_MAX}


@router.post("/admin/videos")
def admin_create(payload: VideoIn, request: Request, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    from .main import write_audit
    v = DiaryVideo()
    _apply(v, payload)
    db.add(v)
    db.commit()
    write_audit(db, request, user, action="video.create", target_type="diary_video", target_id=v.id, detail=v.title[:100])
    return _admin_out(v)


@router.put("/admin/videos/{video_id}")
def admin_update(video_id: int, payload: VideoIn, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(require_admin)):
    from .main import write_audit
    v = db.get(DiaryVideo, video_id)
    if not v:
        raise HTTPException(status_code=404, detail="영상을 찾을 수 없어요.")
    _apply(v, payload)
    db.commit()
    write_audit(db, request, user, action="video.update", target_type="diary_video", target_id=v.id,
                detail=f"{v.tier} {'공개' if v.is_published else '비공개'} {v.title[:80]}")
    return _admin_out(v)


@router.delete("/admin/videos/{video_id}")
def admin_delete(video_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    from .main import write_audit
    v = db.get(DiaryVideo, video_id)
    if not v:
        raise HTTPException(status_code=404, detail="영상을 찾을 수 없어요.")
    for name in (v.file_name, f"{v.file_name}.part" if v.file_name else ""):
        if name and (_dir() / name).is_file():
            (_dir() / name).unlink()
    title = v.title
    db.delete(v)
    db.commit()
    write_audit(db, request, user, action="video.delete", target_type="diary_video", target_id=video_id, detail=title[:100])
    return {"ok": True}


@router.post("/admin/videos/{video_id}/chunk")
def admin_upload_chunk(video_id: int, index: int = Form(...), total: int = Form(...), filename: str = Form(""),
                       file: UploadFile = File(...), db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """8MB 조각을 차례로 받아 이어 붙인다. index 는 0부터, 이미 받은 조각 수와 같아야 한다(이어 올리기)."""
    v = db.get(DiaryVideo, video_id)
    if not v:
        raise HTTPException(status_code=404, detail="영상을 찾을 수 없어요.")
    if v.source != "upload":
        raise HTTPException(status_code=400, detail="유튜브 영상에는 파일을 올리지 않아요.")
    if not (1 <= total <= VIDEO_MAX // CHUNK_MAX + 1) or not (0 <= index < total):
        raise HTTPException(status_code=400, detail="조각 번호가 올바르지 않아요.")
    if index == 0:
        ext = Path(filename or file.filename or "").suffix.lower()
        if ext not in MIME:
            raise HTTPException(status_code=400, detail="mp4·webm·mov 파일만 올릴 수 있어요(mp4 권장).")
        old = v.file_name
        v.file_name = f"v{v.id}_{secrets.token_hex(8)}{ext}"
        v.mime, v.upload_parts, v.upload_done, v.size_bytes = MIME[ext], 0, False, 0
        for name in (old, f"{old}.part" if old else ""):
            if name and (_dir() / name).is_file():
                (_dir() / name).unlink()
    elif index != (v.upload_parts or 0) or not v.file_name:
        raise HTTPException(status_code=409, detail=f"{v.upload_parts or 0}번째 조각부터 이어 올려 주세요.")
    data = file.file.read(CHUNK_MAX + 1)
    if len(data) > CHUNK_MAX:
        raise HTTPException(status_code=413, detail="조각 하나는 8MB 를 넘을 수 없어요.")
    part = _dir() / f"{v.file_name}.part"
    if (part.stat().st_size if part.exists() else 0) + len(data) > VIDEO_MAX:
        part.unlink(missing_ok=True)
        v.upload_parts = 0
        db.commit()
        raise HTTPException(status_code=413, detail=f"영상은 {VIDEO_MAX // (1024 * 1024)}MB 까지 올릴 수 있어요.")
    with open(part, "ab" if index else "wb") as f:
        f.write(data)
    v.upload_parts = index + 1
    if index == total - 1:
        final = _dir() / v.file_name
        os.replace(part, final)
        v.size_bytes, v.upload_done = final.stat().st_size, True
    db.commit()
    return _admin_out(v)
