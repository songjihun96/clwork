"""영상: 이어 올리기, 변환 상태, 재생(서명 URL·HLS), 자막·챕터·영상 퀴즈."""

import os
import re
import secrets
from datetime import timedelta
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core import config
from ..core.db import TenantScope, get_db, utcnow
from ..core.deps import Principal, client_ip, principal, require, tenant_db
from ..core.errors import ApiError, bad_request, conflict, forbidden, not_found
from ..core.security import sign_media, verify_media
from ..core.util import apply, audit, paginate, to_dict
from ..models import (AISummary, Chapter, Course, Job, Lesson, StoredFile,
                      Subtitle, UploadSession, User, Video, VideoQuiz)
from ..services import access, jobs, media
from ..services.storage import VIDEO_TYPES, check_upload, ext_of, storage, tenant_key
from ..services.video_jobs import rebuild_for_video

router = APIRouter(prefix="/api", tags=["videos"])

CONTENT_PERMS = ("course.manage", "content.manage")


def _staff(p: Principal):
    if not any(p.can(x) for x in CONTENT_PERMS):
        raise forbidden()


def _video(db: Session, vid: int) -> Video:
    v = db.get(Video, vid)
    if v is None or v.deleted_at:
        raise not_found("영상")
    return v


def _can_edit_video(db: Session, p: Principal, v: Video) -> None:
    if p.can("course.manage") or (p.can("content.manage") and p.scope_of("content.manage") == "tenant"):
        return
    if v.uploaded_by == p.id:
        return
    cids = set(db.scalars(select(Lesson.course_id).where(Lesson.video_id == v.id)))
    if cids and cids <= p.course_ids:
        return
    raise forbidden("이 영상을 관리할 권한이 없습니다.")


def video_out(v: Video) -> dict:
    out = to_dict(v, exclude=("original_key", "hls_prefix", "deleted_at"))
    out["thumbnail_url"] = f"/api/videos/{v.id}/thumbnail" if v.thumbnail_key else None
    return out


# ── 업로드(조각 단위, 이어 올리기) ───────────────────────────
class UploadIn(BaseModel):
    filename: str = Field(min_length=1, max_length=300)
    size: int = Field(gt=0)
    mime: Optional[str] = Field(None, max_length=100)
    title: Optional[str] = Field(None, max_length=200)
    video_id: Optional[int] = None  # 기존 영상 교체


def _upload_dir() -> Path:
    d = config.STORAGE_DIR / "_uploads"
    d.mkdir(parents=True, exist_ok=True)
    return d


@router.post("/admin/uploads")
def create_upload(body: UploadIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    _staff(p)
    if ext_of(body.filename) not in VIDEO_TYPES:
        raise bad_request("영상 파일(mp4, mov, m4v, webm, mkv, avi)만 올릴 수 있습니다.", "bad_file")
    if body.size > config.MAX_VIDEO_MB * 1024 * 1024:
        raise ApiError(413, "too_large", f"영상은 {config.MAX_VIDEO_MB}MB 이하여야 합니다.")
    tenant = db.info["tenant"]
    if tenant.storage_quota_mb:
        used = db.scalar(select(func.coalesce(func.sum(StoredFile.size), 0)).where(StoredFile.deleted_at.is_(None))) or 0
        if used + body.size > tenant.storage_quota_mb * 1024 * 1024:
            raise ApiError(413, "quota_exceeded", "기관 저장 공간 한도를 넘습니다.")
    if body.video_id:
        _can_edit_video(db, p, _video(db, body.video_id))
    uid = secrets.token_hex(16)
    up = UploadSession(uid=uid, user_id=p.id, purpose="video", target_id=body.video_id, filename=body.filename,
                       mime=body.mime, total_size=body.size, temp_path=str(_upload_dir() / f"{uid}.part"),
                       expires_at=utcnow() + timedelta(days=2))
    db.add(up)
    Path(up.temp_path).touch()
    db.commit()
    return {"uid": uid, "chunk_size": config.UPLOAD_CHUNK_MB * 1024 * 1024, "received": 0, "title": body.title}


def _upload(db: Session, p: Principal, uid: str) -> UploadSession:
    up = db.scalar(select(UploadSession).where(UploadSession.uid == uid))
    if up is None or up.user_id != p.id:
        raise not_found("업로드")
    return up


@router.get("/admin/uploads/{uid}")
def upload_status(uid: str, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    up = _upload(db, p, uid)
    # 서버가 실제로 가진 크기를 기준으로 알려 준다(중간에 끊긴 경우 이어 올릴 위치).
    real = os.path.getsize(up.temp_path) if os.path.exists(up.temp_path) else 0
    if real != up.received:
        up.received = real
        db.commit()
    return {"uid": uid, "received": up.received, "total": up.total_size, "status": up.status}


@router.put("/admin/uploads/{uid}")
async def upload_chunk(uid: str, request: Request, offset: int = Query(..., ge=0),
                       p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    """조각을 이어 붙인다. offset 이 서버가 받은 크기와 다르면 409 와 함께 이어 올릴 위치를 알려 준다."""
    up = _upload(db, p, uid)
    if up.status != "open":
        raise conflict("이미 끝났거나 취소된 업로드입니다.")
    if up.expires_at < utcnow():
        raise conflict("업로드 시간이 지났습니다. 다시 시작하세요.", "upload_expired")
    real = os.path.getsize(up.temp_path) if os.path.exists(up.temp_path) else 0
    if offset != real:
        raise ApiError(409, "offset_mismatch", "이어 올릴 위치가 다릅니다.", {"received": real})
    max_chunk = config.UPLOAD_CHUNK_MB * 1024 * 1024 * 2
    written = 0
    with open(up.temp_path, "ab") as f:
        async for part in request.stream():
            written += len(part)
            if written > max_chunk or real + written > up.total_size:
                f.truncate(real)
                raise ApiError(413, "too_large", "조각이 너무 크거나 전체 크기를 넘었습니다.")
            f.write(part)
    up.received = real + written
    db.commit()
    return {"received": up.received, "total": up.total_size}


@router.delete("/admin/uploads/{uid}")
def cancel_upload(uid: str, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    up = _upload(db, p, uid)
    up.status = "canceled"
    if os.path.exists(up.temp_path):
        os.remove(up.temp_path)
    db.commit()
    return {"ok": True}


class CompleteIn(BaseModel):
    title: Optional[str] = Field(None, max_length=200)
    description: Optional[str] = None
    # 올리면서 바로 강의에 넣기(한 번에 끝내기). 둘 다 비우면 영상만 보관.
    course_id: Optional[int] = None                                   # 기존 강의에 차시로 추가
    new_course_title: Optional[str] = Field(None, max_length=200)     # 새 강의를 만들어 첫 차시로
    visibility: str = Field("tenant", pattern="^(tenant|assigned)$")  # 새 강의의 공개 범위
    lesson_title: Optional[str] = Field(None, max_length=200)
    publish: bool = False                                             # 강의를 바로 공개


def _check_placement(db: Session, p: Principal, body: CompleteIn):
    """파일을 옮기기 전에 권한·대상부터 확인한다(중간에 실패해 영상만 덩그러니 남지 않게)."""
    from .courses import _can_edit, _course
    if body.course_id and body.new_course_title:
        raise bad_request("기존 강의와 새 강의 중 하나만 고르세요.")
    if body.new_course_title is not None and not body.new_course_title.strip():
        raise bad_request("새 강의 이름을 넣어 주세요.")
    course = None
    if body.course_id:
        course = _course(db, body.course_id)
        _can_edit(p, course.id)
    elif body.new_course_title and not p.can("course.manage"):
        raise forbidden("강의를 새로 만들 권한이 없습니다.")
    if body.publish and (course or body.new_course_title) and not p.can("course.manage"):
        raise forbidden("강의 공개는 관리자만 할 수 있습니다.")
    return course


def _place_video(db: Session, p: Principal, v: Video, body: CompleteIn, course: Optional[Course]):
    from .courses import _snapshot
    from ..services import search
    if course is None and not body.new_course_title:
        return None, None
    if course is None:
        course = Course(title=body.new_course_title.strip(), visibility=body.visibility, created_by=p.id,
                        completion_rule={"type": "coverage", "threshold": 0.9})
        db.add(course)
        db.flush()
    else:
        _snapshot(db, course, p, f"영상 올려 차시 추가 {v.title}")
    sort = (db.scalar(select(func.max(Lesson.sort)).where(Lesson.course_id == course.id)) or 0) + 1
    lesson = Lesson(course_id=course.id, sort=sort, title=(body.lesson_title or "").strip() or v.title,
                    kind="video", video_id=v.id, required=True)
    db.add(lesson)
    if body.publish and course.status != "published":
        course.status = "published"
    db.flush()
    db.refresh(course)
    search.rebuild_course(db, course)
    return course, lesson


@router.post("/admin/uploads/{uid}/complete")
def complete_upload(uid: str, body: CompleteIn, request: Request, p: Principal = Depends(principal),
                    db: Session = Depends(tenant_db)):
    up = _upload(db, p, uid)
    if up.status != "open":
        raise conflict("이미 끝났거나 취소된 업로드입니다.")
    course = None if up.target_id else _check_placement(db, p, body)
    real = os.path.getsize(up.temp_path)
    if real != up.total_size:
        raise ApiError(409, "incomplete", "아직 다 올라오지 않았습니다.", {"received": real, "total": up.total_size})
    with open(up.temp_path, "rb") as f:
        head = f.read(64)
    why = check_upload(up.filename, head, VIDEO_TYPES)
    if why:
        os.remove(up.temp_path)
        up.status = "canceled"
        db.commit()
        raise bad_request(why, "bad_file")
    tenant_id = db.info["tenant"].id
    if up.target_id:
        v = _video(db, up.target_id)
        old_key = v.original_key
    else:
        v = Video(title=body.title or up.filename.rsplit(".", 1)[0], description=body.description, uploaded_by=p.id)
        db.add(v)
        db.flush()
        old_key = None
    key = tenant_key(tenant_id, "videos", str(v.id), f"original_{secrets.token_hex(4)}.{ext_of(up.filename)}")
    size = storage().put_file(key, Path(up.temp_path))
    if old_key and old_key != key:
        storage().delete(old_key)
        old = db.scalar(select(StoredFile).where(StoredFile.key == old_key))
        if old:
            old.deleted_at = utcnow()
    v.original_key, v.original_name, v.original_size, v.mime = key, up.filename, size, VIDEO_TYPES[ext_of(up.filename)][0]
    v.status, v.error = "processing", None
    db.add(StoredFile(key=key, kind="video_original", size=size, owner_type="video", owner_id=v.id))
    up.status = "complete"
    course, lesson = (None, None) if up.target_id else _place_video(db, p, v, body, course)
    job = jobs.enqueue(db, "video.process", {"video_id": v.id}, tenant_id=tenant_id, dedupe_key=f"video:{v.id}", priority=3)
    note = f"영상 업로드 {up.filename} ({size // (1024 * 1024)}MB)"
    if course:
        note += f" → 강의 {course.title} {lesson.sort}차시" + (" · 공개" if course.status == "published" else "")
    audit(db, p, "video.upload", "video", v.id, note, ip=client_ip(request))
    db.commit()
    return {"video": video_out(v), "job_id": job.id, "course_id": course.id if course else None,
            "lesson_id": lesson.id if lesson else None, "course_status": course.status if course else None}


# ── 영상 관리 ───────────────────────────────────────────────
@router.get("/admin/videos")
def list_videos(q: Optional[str] = None, status: Optional[str] = None, page: int = 1, size: int = 20,
                p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    _staff(p)
    stmt = select(Video).where(Video.deleted_at.is_(None))
    if p.scope_of("content.manage") == "own_courses" and not p.can("course.manage"):
        used = select(Lesson.video_id).where(Lesson.course_id.in_(p.course_ids or {-1}))
        stmt = stmt.where((Video.uploaded_by == p.id) | Video.id.in_(used))
    if q:
        stmt = stmt.where(Video.title.ilike(f"%{q}%"))
    if status:
        stmt = stmt.where(Video.status == status)
    return paginate(db, stmt.order_by(Video.id.desc()), page, size, mapper=video_out)


@router.get("/admin/videos/{vid}")
def get_video(vid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    _staff(p)
    v = _video(db, vid)
    out = video_out(v)
    out["subtitles"] = [subtitle_out(s) for s in db.scalars(select(Subtitle).where(Subtitle.video_id == vid))]
    out["chapters"] = [to_dict(c) for c in db.scalars(select(Chapter).where(Chapter.video_id == vid).order_by(Chapter.start))]
    out["quizzes"] = [to_dict(q) for q in db.scalars(select(VideoQuiz).where(VideoQuiz.video_id == vid).order_by(VideoQuiz.at))]
    out["jobs"] = [{"id": j.id, "kind": j.kind, "status": j.status, "progress": j.progress, "attempts": j.attempts,
                    "error": (j.last_error or "")[:300], "created_at": j.created_at}
                   for j in db.scalars(select(Job).where(Job.payload["video_id"].as_integer() == vid).order_by(Job.id.desc()).limit(20))]
    s = db.scalar(select(AISummary).where(AISummary.video_id == vid))
    out["summary"] = to_dict(s) if s else None
    out["lessons"] = [{"id": l.id, "course_id": l.course_id, "title": l.title}
                      for l in db.scalars(select(Lesson).where(Lesson.video_id == vid))]
    return out


class VideoPatch(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    description: Optional[str] = None


@router.patch("/admin/videos/{vid}")
def update_video(vid: int, body: VideoPatch, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    v = _video(db, vid)
    _can_edit_video(db, p, v)
    data = body.model_dump(exclude_unset=True)
    apply(v, data, data.keys())
    db.commit()
    return video_out(v)


@router.delete("/admin/videos/{vid}")
def delete_video(vid: int, request: Request, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    v = _video(db, vid)
    _can_edit_video(db, p, v)
    if db.scalar(select(Lesson.id).where(Lesson.video_id == vid)):
        raise conflict("차시에 연결된 영상은 지울 수 없습니다. 먼저 차시에서 빼세요.")
    st = storage()
    for key in filter(None, [v.original_key, v.hls_prefix, v.thumbnail_key]):
        st.delete(key)
        sf = db.scalar(select(StoredFile).where(StoredFile.key == key))
        if sf:
            sf.deleted_at = utcnow()
    v.deleted_at = utcnow()
    audit(db, p, "file.delete", "video", vid, f"영상 삭제 {v.title}", ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.post("/admin/videos/{vid}/reprocess")
def reprocess(vid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    v = _video(db, vid)
    _can_edit_video(db, p, v)
    if not v.original_key:
        raise bad_request("원본이 없습니다.")
    v.status = "processing"
    job = jobs.enqueue(db, "video.process", {"video_id": v.id}, tenant_id=v.tenant_id, dedupe_key=f"video:{v.id}")
    db.commit()
    return {"job_id": job.id}


@router.get("/videos/{vid}/thumbnail")
def thumbnail(vid: int, db: Session = Depends(tenant_db)):
    v = db.get(Video, vid)
    if v is None or not v.thumbnail_key:
        raise not_found("썸네일")
    return Response(storage().read_bytes(v.thumbnail_key), media_type="image/jpeg",
                    headers={"Cache-Control": "private, max-age=3600"})


# ── 재생 ────────────────────────────────────────────────────
def playback_info(db: Session, p: Principal, lesson: Lesson) -> dict:
    """플레이어에 줄 주소들. 모두 이 사용자에게만 유효한 서명이 붙고 MEDIA_URL_TTL_SECONDS 뒤 만료된다."""
    if lesson.kind == "external":
        return {"kind": "external", "url": lesson.external_url, "provider": lesson.external_provider}
    v = _video(db, lesson.video_id) if lesson.video_id else None
    if v is None:
        return {"kind": "none"}
    token = sign_media(f"v{v.id}", p.id)
    base = f"/api/media/v/{v.id}"
    out = {"kind": "video", "video_id": v.id, "status": v.status, "duration": v.duration, "token": token,
           "expires_in": config.MEDIA_URL_TTL_SECONDS,
           "poster": f"/api/videos/{v.id}/thumbnail" if v.thumbnail_key else None,
           "renditions": [r["height"] for r in v.renditions or []]}
    if v.status == "ready" and v.hls_prefix:
        out["hls"] = f"{base}/hls/master.m3u8?t={token}"
    elif v.original_key and v.mime in ("video/mp4", "video/webm"):
        # 변환 전이나 FFmpeg 가 없는 서버: 원본을 Range 요청으로 스트리밍(탐색 가능)
        out["mp4"] = f"{base}/original?t={token}"
    out["subtitles"] = [{"lang": s.lang, "label": s.label, "url": f"{base}/subs/{s.lang}.vtt?t={token}"}
                        for s in db.scalars(select(Subtitle).where(Subtitle.video_id == v.id, Subtitle.status == "ready"))]
    return out


def media_db(db: Session = Depends(get_db)) -> Session:
    """영상 조각은 <video>·hls.js 가 직접 받아 가서 기관 헤더를 붙일 수 없다.
    대신 서명 토큰의 사용자와 영상의 기관이 같은지 확인한다."""
    db.info["tenant_scope"] = TenantScope(None, platform=True)
    return db


def _media_auth(db: Session, vid: int, t: str) -> Video:
    uid = verify_media(f"v{vid}", t or "")
    if uid is None:
        raise ApiError(403, "media_token", "재생 주소가 만료되었습니다. 페이지를 새로 고쳐 주세요.")
    u = db.get(User, uid)
    v = db.get(Video, vid)
    if u is None or u.status != "active" or v is None or v.deleted_at:
        raise forbidden()
    if not u.is_platform_admin and u.tenant_id != v.tenant_id:
        raise forbidden()
    db.info["tenant_scope"] = TenantScope(v.tenant_id)
    return v


_SAFE = re.compile(r"^[0-9]{3,4}p/(index\.m3u8|seg_\d{5}\.ts)$|^master\.m3u8$")


@router.get("/media/v/{vid}/hls/{path:path}")
def hls(vid: int, path: str, t: str = "", db: Session = Depends(media_db)):
    v = _media_auth(db, vid, t)
    if not _SAFE.match(path) or not v.hls_prefix:
        raise not_found("파일")
    key = f"{v.hls_prefix}/{path}"
    st = storage()
    if path.endswith(".m3u8"):
        text = st.read_bytes(key).decode("utf-8")
        # 플레이리스트 안의 하위 주소에도 같은 서명을 붙인다
        lines = [(l + f"?t={t}") if l and not l.startswith("#") else l for l in text.splitlines()]
        return PlainTextResponse("\n".join(lines) + "\n", media_type="application/vnd.apple.mpegurl",
                                 headers={"Cache-Control": "private, no-store"})
    url = st.public_url(key)
    if url:
        from fastapi.responses import RedirectResponse
        return RedirectResponse(url, status_code=302)
    return FileResponse(st.local_path(key), media_type="video/mp2t", headers={"Cache-Control": "private, max-age=600"})


def range_response(request: Request, key: str, size: int, mime: str):
    st = storage()
    rng = request.headers.get("range")
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "private, no-store",
               "Content-Disposition": "inline"}
    if rng and rng.startswith("bytes="):
        a, _, b = rng[6:].split(",")[0].partition("-")
        try:
            start = int(a) if a else max(0, size - int(b))
            end = int(b) if (a and b) else size - 1
        except ValueError:
            raise ApiError(416, "bad_range", "잘못된 범위 요청")
        end = min(end, size - 1, start + 8 * 1024 * 1024 - 1)  # 한 번에 8MB 까지
        if start > end:
            return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
        headers.update({"Content-Range": f"bytes {start}-{end}/{size}", "Content-Length": str(end - start + 1)})
        return StreamingResponse(st.iter_range(key, start, end), status_code=206, media_type=mime, headers=headers)
    headers["Content-Length"] = str(size)
    return StreamingResponse(st.iter_range(key, 0, size - 1), media_type=mime, headers=headers)


@router.get("/media/v/{vid}/original")
def original_stream(vid: int, request: Request, t: str = "", db: Session = Depends(media_db)):
    v = _media_auth(db, vid, t)
    if not v.original_key:
        raise not_found("영상")
    return range_response(request, v.original_key, v.original_size or storage().size(v.original_key), v.mime or "video/mp4")


@router.get("/media/v/{vid}/subs/{lang}.vtt")
def subtitle_vtt(vid: int, lang: str, t: str = "", db: Session = Depends(media_db)):
    _media_auth(db, vid, t)
    s = db.scalar(select(Subtitle).where(Subtitle.video_id == vid, Subtitle.lang == lang))
    if s is None:
        raise not_found("자막")
    return PlainTextResponse(media.cues_to_vtt(s.cues or []), media_type="text/vtt; charset=utf-8")


# ── 자막 ────────────────────────────────────────────────────
def subtitle_out(s: Subtitle) -> dict:
    return {"id": s.id, "video_id": s.video_id, "lang": s.lang, "label": s.label, "source": s.source, "status": s.status,
            "cue_count": len(s.cues or []), "updated_at": s.updated_at}


@router.post("/admin/videos/{vid}/subtitles")
def upload_subtitle(vid: int, lang: str = Form(..., max_length=10), label: str = Form(..., max_length=60),
                    file: UploadFile = File(...), p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    v = _video(db, vid)
    _can_edit_video(db, p, v)
    if ext_of(file.filename or "") not in ("srt", "vtt"):
        raise bad_request("SRT 또는 VTT 자막 파일만 올릴 수 있습니다.")
    raw = file.file.read(5 * 1024 * 1024)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp949", errors="replace")
    cues = media.parse_subtitles(text)
    if not cues:
        raise bad_request("자막 내용을 읽지 못했습니다.")
    s = db.scalar(select(Subtitle).where(Subtitle.video_id == vid, Subtitle.lang == lang))
    if s is None:
        s = Subtitle(video_id=vid, lang=lang, label=label)
        db.add(s)
    s.label, s.cues, s.source, s.status = label, cues, "manual", "ready"
    db.flush()
    rebuild_for_video(db, vid)
    db.commit()
    return subtitle_out(s)


@router.get("/admin/subtitles/{sid}")
def get_subtitle(sid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    _staff(p)
    s = db.get(Subtitle, sid)
    if s is None:
        raise not_found("자막")
    return {**subtitle_out(s), "cues": s.cues}


class SubtitlePatch(BaseModel):
    cues: Optional[List[dict]] = None
    status: Optional[str] = Field(None, pattern="^(ready|draft)$")
    label: Optional[str] = Field(None, max_length=60)


@router.patch("/admin/subtitles/{sid}")
def edit_subtitle(sid: int, body: SubtitlePatch, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    """자동 생성 자막을 고치고 '공개(ready)'로 바꾼다."""
    s = db.get(Subtitle, sid)
    if s is None:
        raise not_found("자막")
    _can_edit_video(db, p, _video(db, s.video_id))
    if body.cues is not None:
        clean = []
        for c in body.cues:
            try:
                st_, en = float(c["start"]), float(c["end"])
            except (KeyError, TypeError, ValueError):
                raise bad_request("자막 줄마다 start·end·text 가 필요합니다.")
            if en <= st_ or not str(c.get("text", "")).strip():
                raise bad_request("자막 시간 또는 내용이 잘못되었습니다.")
            clean.append({"start": round(st_, 3), "end": round(en, 3), "text": str(c["text"]).strip()[:1000]})
        s.cues = sorted(clean, key=lambda x: x["start"])
    if body.status:
        s.status = body.status
    if body.label:
        s.label = body.label
    db.flush()
    rebuild_for_video(db, s.video_id)
    db.commit()
    return subtitle_out(s)


@router.delete("/admin/subtitles/{sid}")
def delete_subtitle(sid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    s = db.get(Subtitle, sid)
    if s is None:
        raise not_found("자막")
    _can_edit_video(db, p, _video(db, s.video_id))
    vid = s.video_id
    db.delete(s)
    db.flush()
    rebuild_for_video(db, vid)
    db.commit()
    return {"ok": True}


@router.get("/admin/subtitles/{sid}/download")
def download_subtitle(sid: int, fmt: str = "srt", p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    _staff(p)
    s = db.get(Subtitle, sid)
    if s is None:
        raise not_found("자막")
    body = media.cues_to_srt(s.cues or []) if fmt == "srt" else media.cues_to_vtt(s.cues or [])
    return PlainTextResponse(body, headers={"Content-Disposition": f"attachment; filename=video{s.video_id}_{s.lang}.{fmt}"})


class SttIn(BaseModel):
    lang: str = Field("ko", max_length=10)


@router.post("/admin/videos/{vid}/stt")
def request_stt(vid: int, body: SttIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    v = _video(db, vid)
    _can_edit_video(db, p, v)
    from ..services import ai
    why = ai.check_allowed(db, db.info["tenant"], "stt")
    if why and "제공자" not in why:
        raise forbidden(why)
    from ..core import config as cfg
    if not cfg.OPENAI_API_KEY and not cfg.IS_TEST:
        raise ApiError(503, "not_configured", "음성 인식에는 OPENAI_API_KEY 가 필요합니다(연결 대기).")
    job = jobs.enqueue(db, "ai.stt", {"video_id": vid, "lang": body.lang}, tenant_id=v.tenant_id, dedupe_key=f"stt:{vid}")
    db.commit()
    return {"job_id": job.id}


class TranslateIn(BaseModel):
    target: str = Field(min_length=2, max_length=10)
    label: Optional[str] = Field(None, max_length=60)


@router.post("/admin/subtitles/{sid}/translate")
def request_translate(sid: int, body: TranslateIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    s = db.get(Subtitle, sid)
    if s is None:
        raise not_found("자막")
    _can_edit_video(db, p, _video(db, s.video_id))
    from ..services import ai
    why = ai.check_allowed(db, db.info["tenant"], "translate")
    if why:
        raise ApiError(503 if "제공자" in why else 403, "ai_unavailable", why)
    job = jobs.enqueue(db, "ai.translate", {"subtitle_id": sid, "target": body.target, "label": body.label},
                       tenant_id=s.tenant_id, dedupe_key=f"translate:{sid}:{body.target}")
    db.commit()
    return {"job_id": job.id}


# ── 챕터 ────────────────────────────────────────────────────
class ChapterIn(BaseModel):
    start: float = Field(ge=0)
    end: Optional[float] = Field(None, ge=0)
    title: str = Field(min_length=1, max_length=200)
    summary: Optional[str] = None
    required: bool = False


@router.post("/admin/videos/{vid}/chapters")
def add_chapter(vid: int, body: ChapterIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    v = _video(db, vid)
    _can_edit_video(db, p, v)
    if body.end is not None and body.end <= body.start:
        raise bad_request("끝 시각이 시작보다 뒤여야 합니다.")
    c = Chapter(video_id=vid, **body.model_dump())
    db.add(c)
    db.commit()
    return to_dict(c)


@router.patch("/admin/chapters/{chid}")
def edit_chapter(chid: int, body: ChapterIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    c = db.get(Chapter, chid)
    if c is None:
        raise not_found("챕터")
    _can_edit_video(db, p, _video(db, c.video_id))
    data = body.model_dump()
    data["source"] = "manual"
    apply(c, data, data.keys())
    db.commit()
    return to_dict(c)


@router.delete("/admin/chapters/{chid}")
def delete_chapter(chid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    c = db.get(Chapter, chid)
    if c is None:
        raise not_found("챕터")
    _can_edit_video(db, p, _video(db, c.video_id))
    db.delete(c)
    db.commit()
    return {"ok": True}


# ── 영상 중간 퀴즈 ──────────────────────────────────────────
class VideoQuizIn(BaseModel):
    at: float = Field(ge=0)
    qtype: str = Field("single", pattern="^(single|multi|ox|short)$")
    prompt: str = Field(min_length=1)
    options: List[str] = []
    answer: List[str] = Field(min_length=1)
    explanation: Optional[str] = None
    must_pass: bool = False


@router.post("/admin/videos/{vid}/quizzes")
def add_video_quiz(vid: int, body: VideoQuizIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    v = _video(db, vid)
    _can_edit_video(db, p, v)
    if body.qtype in ("single", "multi") and len(body.options) < 2:
        raise bad_request("보기를 두 개 이상 넣으세요.")
    q = VideoQuiz(video_id=vid, **body.model_dump())
    db.add(q)
    db.commit()
    return to_dict(q)


@router.patch("/admin/video-quizzes/{qid}")
def edit_video_quiz(qid: int, body: VideoQuizIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    q = db.get(VideoQuiz, qid)
    if q is None:
        raise not_found("퀴즈")
    _can_edit_video(db, p, _video(db, q.video_id))
    data = body.model_dump()
    apply(q, data, data.keys())
    db.commit()
    return to_dict(q)


@router.delete("/admin/video-quizzes/{qid}")
def delete_video_quiz(qid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    q = db.get(VideoQuiz, qid)
    if q is None:
        raise not_found("퀴즈")
    _can_edit_video(db, p, _video(db, q.video_id))
    db.delete(q)
    db.commit()
    return {"ok": True}
