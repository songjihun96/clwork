"""영상·AI 작업 처리기(작업 큐에서 돈다)."""

import shutil
import tempfile
from pathlib import Path

from sqlalchemy import select

from ..core.db import SessionLocal, TenantScope, utcnow
from ..models import (AISummary, Chapter, Course, Lesson, StoredFile, Subtitle,
                      Tenant, Video)
from . import ai, media, search
from .jobs import JobError, enqueue, handler, set_progress
from .storage import storage, tenant_key


def _session(tenant_id):
    db = SessionLocal()
    db.info["tenant_scope"] = TenantScope(tenant_id)
    return db


def rebuild_for_video(db, video_id: int) -> None:
    course_ids = set(db.scalars(select(Lesson.course_id).where(Lesson.video_id == video_id)))
    for cid in course_ids:
        c = db.get(Course, cid)
        if c:
            search.rebuild_course(db, c)


@handler("video.process")
def process_video(job_id, tenant_id, video_id: int, **_):
    with _session(tenant_id) as db:
        v = db.get(Video, video_id)
        if v is None:
            raise JobError("영상이 없습니다.")
        if not media.available():
            v.status, v.error = "failed", "서버에 FFmpeg 가 설치되어 있지 않습니다."
            db.commit()
            raise JobError(v.error)
        st = storage()
        src = st.local_path(v.original_key)
        try:
            info = media.probe(src)
        except ValueError as exc:
            v.status, v.error = "failed", str(exc)
            db.commit()
            raise JobError(str(exc))
        v.status, v.duration, v.width, v.height = "processing", info["duration"], info["width"], info["height"]
        v.meta = {**(v.meta or {}), "probe": info}
        db.commit()
        set_progress(job_id, 0.05)
        work = Path(tempfile.mkdtemp(prefix="hls_"))
        try:
            thumb = work / "thumb.jpg"
            media.thumbnail(src, thumb, min(info["duration"] * 0.1, 10))
            tkey = tenant_key(tenant_id, "videos", str(v.id), "thumb.jpg")
            size_total = st.put_file(tkey, thumb)
            v.thumbnail_key = tkey
            renditions = media.transcode_hls(src, work / "hls", info, lambda f: set_progress(job_id, 0.1 + 0.85 * f))
            prefix = tenant_key(tenant_id, "videos", str(v.id), "hls")
            st.delete_prefix(prefix)
            for f in sorted((work / "hls").rglob("*")):
                if f.is_file():
                    size_total += st.put_file(f"{prefix}/{f.relative_to(work / 'hls').as_posix()}", f)
            v.hls_prefix, v.renditions, v.processed_size = prefix, renditions, size_total
            v.status, v.error = "ready", None
            sf = db.scalar(select(StoredFile).where(StoredFile.key == prefix))
            if sf is None:
                db.add(StoredFile(key=prefix, kind="video_hls", size=size_total, owner_type="video", owner_id=v.id))
            else:
                sf.size = size_total
            db.commit()
        except Exception as exc:
            v = db.get(Video, video_id)
            v.status, v.error = "failed", str(exc)[:500]
            db.commit()
            raise
        finally:
            shutil.rmtree(work, ignore_errors=True)
        tenant = db.get(Tenant, tenant_id)
        if ((tenant.settings or {}).get("ai") or {}).get("auto_stt"):
            enqueue(db, "ai.stt", {"video_id": v.id, "lang": "ko"}, tenant_id=tenant_id, dedupe_key=f"stt:{v.id}")
            db.commit()
    return {"renditions": [r["height"] for r in renditions], "duration": info["duration"]}


@handler("ai.stt")
def stt(job_id, tenant_id, video_id: int, lang: str = "ko", **_):
    """긴 영상도 시간 제한에 걸리지 않게 10분 단위로 잘라 인식하고, 조각마다 다시 시도한다."""
    with _session(tenant_id) as db:
        v = db.get(Video, video_id)
        tenant = db.get(Tenant, tenant_id)
        if v is None or not v.original_key:
            raise JobError("영상이 없습니다.")
        sub = db.scalar(select(Subtitle).where(Subtitle.video_id == video_id, Subtitle.lang == lang))
        if sub is None:
            sub = Subtitle(video_id=video_id, lang=lang, label="한국어(자동)" if lang == "ko" else f"{lang}(자동)",
                           source="ai_stt", status="processing", cues=[])
            db.add(sub)
        else:
            sub.status = "processing"
        db.commit()
        if not media.available():
            sub.status = "failed"
            db.commit()
            raise JobError("FFmpeg 가 없어 음성을 추출할 수 없습니다.")
        tmp, parts = media.extract_audio_chunks(storage().local_path(v.original_key))
        cues = []
        try:
            for i, (offset, path) in enumerate(parts):
                res = None
                for _attempt in range(3):
                    res = ai.transcribe(db, tenant, path, lang)
                    if res.ok:
                        break
                if not res.ok:
                    sub.status = "failed"
                    db.commit()
                    if "OPENAI_API_KEY" in (res.error or "") or "한도" in (res.error or "") or "설정" in (res.error or ""):
                        raise JobError(res.error)
                    raise RuntimeError(res.error)
                cues += [{"start": round(c["start"] + offset, 2), "end": round(c["end"] + offset, 2), "text": c["text"]}
                         for c in res.data]
                set_progress(job_id, (i + 1) / max(1, len(parts)))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        sub.cues, sub.status, sub.source = cues, "draft", "ai_stt"  # 관리자가 검토 후 ready 로 바꾼다
        db.commit()
    return {"cues": len(cues)}


@handler("ai.translate")
def translate(job_id, tenant_id, subtitle_id: int, target: str, label: str = None, **_):
    with _session(tenant_id) as db:
        src = db.get(Subtitle, subtitle_id)
        tenant = db.get(Tenant, tenant_id)
        if src is None:
            raise JobError("자막이 없습니다.")
        out = []
        batch = 60
        cues = src.cues or []
        for i in range(0, len(cues), batch):
            part = cues[i:i + batch]
            res = ai.translate_lines(db, tenant, None, [c["text"] for c in part], target)
            if not res.ok:
                raise (JobError if "설정" in (res.error or "") or "한도" in (res.error or "") else RuntimeError)(res.error)
            lines = res.data.get("lines", [])
            if len(lines) != len(part):
                raise RuntimeError("번역 줄 수가 맞지 않습니다.")
            out += [{**c, "text": t} for c, t in zip(part, lines)]
            set_progress(job_id, (i + batch) / max(1, len(cues)))
        sub = db.scalar(select(Subtitle).where(Subtitle.video_id == src.video_id, Subtitle.lang == target))
        if sub is None:
            sub = Subtitle(video_id=src.video_id, lang=target, label=label or f"{target}(번역)")
            db.add(sub)
        sub.cues, sub.source, sub.status = out, "ai_translate", "draft"
        db.commit()
    return {"cues": len(out)}


@handler("ai.summary")
def summarize(job_id, tenant_id, video_id: int, user_id: int = None, **_):
    with _session(tenant_id) as db:
        v = db.get(Video, video_id)
        tenant = db.get(Tenant, tenant_id)
        subs = db.scalars(select(Subtitle).where(Subtitle.video_id == video_id)).all()
        sub = next((s for s in subs if s.lang.startswith("ko") and s.cues), next((s for s in subs if s.cues), None))
        if v is None or sub is None:
            raise JobError("요약할 자막이 없습니다. 먼저 자막을 올리거나 자동 생성하세요.")
        res = ai.summarize_transcript(db, tenant, user_id, v.title, sub.cues)
        if not res.ok:
            raise (JobError if "설정" in (res.error or "") or "한도" in (res.error or "") or "연결" in (res.error or "")
                   else RuntimeError)(res.error)
        d = res.data
        s = db.scalar(select(AISummary).where(AISummary.video_id == video_id))
        if s is None:
            s = AISummary(video_id=video_id, summary="")
            db.add(s)
        s.summary, s.key_points, s.terms = d["summary"], d["key_points"], d["terms"]
        s.timeline, s.difficulty, s.status, s.model = d["timeline"], {**d["difficulty"], "review_notes": d.get("review_notes", [])}, "draft", res.model
        db.commit()
    return {"ok": True}


def import_chapters(db, summary: AISummary, video: Video) -> int:
    """AI 요약의 시간대별 목차를 영상 챕터로 옮긴다(기존 AI 챕터는 바꾼다, 직접 만든 챕터는 둔다)."""
    for ch in db.scalars(select(Chapter).where(Chapter.video_id == video.id, Chapter.source == "ai")):
        db.delete(ch)
    items = sorted(summary.timeline or [], key=lambda x: x["start"])
    for i, t in enumerate(items):
        end = items[i + 1]["start"] if i + 1 < len(items) else video.duration
        db.add(Chapter(video_id=video.id, start=float(t["start"]), end=float(end) if end else None, title=t["title"][:200],
                       summary=t.get("summary"), source="ai"))
    return len(items)
