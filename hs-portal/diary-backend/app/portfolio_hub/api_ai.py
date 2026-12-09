"""모듈 6 — AI 보조 API. 요청 → 큐 → 결과(대기) → 학생 승인 → 반영.

흐름
  1) POST /api/pf/ai/...      : 권한·동의·이용권·일일 한도 확인 후 PfAiHistory(queued) +
                                기존 ai_jobs 큐에 등록. {history_id, job_id} 반환.
  2) 화면은 기존 GET /api/ai/jobs/{job_id} 로 끝났는지 본다.
  3) GET /api/pf/ai/history/{id} : 결과 미리보기(status=pending).
  4) POST .../apply           : 학생이 고른(또는 고쳐 쓴) 값만 반영. 반영 직전 모습을
                                PfHistory 에 남겨 원본을 보존하고, AI 결과와 원문은
                                PfAiHistory 에 그대로 남는다.
AI 는 공개 범위(visibility)를 바꾸지 않는다 — 반영 가능한 칸 목록에 없다.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import ai_jobs
from ..auth import require_student
from ..database import get_db
from ..models import User
from . import ai as pfai
from . import service as S
from . import storage
from .models import PfActivity, PfAiHistory, PfMedia

router = APIRouter(prefix="/api/pf", tags=["portfolio-hub"])

APPLY_TEXT_FIELDS = ("title", "summary", "description", "process", "role", "outcome", "achievements")


def _gate(db: Session, user: User, kind: str) -> None:
    """기존 AI 규칙을 그대로 쓴다: 키·동의(require_ai) + 이용권(subscription_active)."""
    from .. import main as M     # 순환 import 를 피하려고 요청 시점에 부른다
    if not M.subscription_active(db, user):
        raise HTTPException(status_code=402, detail="AI 기능은 이용권이 있어야 이용할 수 있습니다.")
    M.require_ai(db, user)
    since = datetime.utcnow() - timedelta(days=1)
    q = db.query(PfAiHistory).filter(PfAiHistory.owner_id == user.id,
                                     PfAiHistory.created_at >= since)
    if kind == "photo":
        lim = S.get_setting(db, "pf.ai_photo_daily_limit")
        if q.filter(PfAiHistory.kind == "photo").count() >= lim:
            raise HTTPException(status_code=429, detail=f"사진 설명은 하루 {lim}번까지 쓸 수 있습니다.")
    lim = S.get_setting(db, "pf.ai_daily_limit")
    if q.count() >= lim:
        raise HTTPException(status_code=429, detail=f"AI 기능은 하루 {lim}번까지 쓸 수 있습니다.")


def _enqueue(db: Session, user: User, h: PfAiHistory, dedup: str) -> dict:
    db.add(h)
    db.commit()
    db.refresh(h)
    job = ai_jobs.enqueue(db, user.id, "pf_ai", {"history_id": h.id}, dedup_key=dedup)
    if job.id != h.job_id:
        h.job_id = job.id
        # 같은 요청이 이미 돌고 있으면 그 결과를 같이 보게 한다(중복 비용 방지).
        dup = db.query(PfAiHistory).filter(PfAiHistory.job_id == job.id,
                                           PfAiHistory.id != h.id).first()
        if dup:
            db.delete(h)
            db.commit()
            return {"history_id": dup.id, "job_id": job.id}
        db.commit()
    return {"history_id": h.id, "job_id": job.id}


@router.post("/ai/text")
def ai_text(payload: dict = Body(...), db: Session = Depends(get_db),
            user: User = Depends(require_student)):
    action = payload.get("action")
    if action not in pfai.TEXT_ACTIONS:
        raise HTTPException(status_code=400, detail="지원하지 않는 기능입니다.")
    field = payload.get("field") or ""
    activity_id = payload.get("activity_id")
    text = str(payload.get("text") or "")
    if activity_id:
        a = S.own_activity(db, user, int(activity_id))
        if field in APPLY_TEXT_FIELDS and not text:
            text = getattr(a, field) or ""
    if not text.strip():
        raise HTTPException(status_code=400, detail="다듬을 글이 없습니다.")
    if len(text) > 8000:
        raise HTTPException(status_code=400, detail="글이 너무 깁니다. 나눠서 요청해주세요.")
    _gate(db, user, "text")
    h = PfAiHistory(owner_id=user.id, activity_id=activity_id, kind="text", field=field,
                    action=action, original=text, status="queued")
    return _enqueue(db, user, h, f"pftext:{activity_id}:{field}:{action}:{hashlib.sha1(text.encode()).hexdigest()[:16]}")


@router.post("/ai/guide")
def ai_guide(payload: dict = Body(...), db: Session = Depends(get_db),
             user: User = Depends(require_student)):
    a = S.own_activity(db, user, int(payload.get("activity_id") or 0))
    _gate(db, user, "guide")
    h = PfAiHistory(owner_id=user.id, activity_id=a.id, kind="guide", status="queued")
    return _enqueue(db, user, h, f"pfguide:{a.id}")


@router.post("/ai/photo/{media_id}")
def ai_photo(media_id: int, db: Session = Depends(get_db), user: User = Depends(require_student)):
    m = S.own_media(db, user, media_id)
    if m.kind != "image":
        raise HTTPException(status_code=400, detail="사진만 분석할 수 있습니다.")
    _gate(db, user, "photo")
    h = PfAiHistory(owner_id=user.id, activity_id=m.activity_id, media_id=m.id, kind="photo",
                    field="caption", original=m.caption or "", status="queued")
    return _enqueue(db, user, h, f"pfphoto:{m.id}")


@router.post("/ai/organize")
def ai_organize(payload: dict = Body(default={}), db: Session = Depends(get_db),
                user: User = Depends(require_student)):
    ids = [int(i) for i in (payload.get("activity_ids") or [])][:30]
    q = db.query(PfActivity.id).filter(PfActivity.owner_id == user.id)
    if ids:
        q = q.filter(PfActivity.id.in_(ids))
    found = [r[0] for r in q.order_by(PfActivity.start_date.desc()).limit(30).all()]
    if not found:
        raise HTTPException(status_code=400, detail="정리할 포트폴리오가 없습니다.")
    _gate(db, user, "organize")
    h = PfAiHistory(owner_id=user.id, kind="organize", original=S.jdump(found), status="queued")
    return _enqueue(db, user, h, f"pforganize:{','.join(map(str, found))}")


@router.post("/ai/review/{activity_id}")
def ai_review(activity_id: int, db: Session = Depends(get_db), user: User = Depends(require_student)):
    a = S.own_activity(db, user, activity_id)
    _gate(db, user, "review")
    h = PfAiHistory(owner_id=user.id, activity_id=a.id, kind="review", status="queued")
    return _enqueue(db, user, h, f"pfreview:{a.id}:{a.updated_at}")


@router.get("/review/{activity_id}")
def quick_review(activity_id: int, db: Session = Depends(get_db),
                 user: User = Depends(require_student)):
    """AI 없이 즉시 하는 점검(무료). 공개 전 개인정보 위험을 먼저 보여준다."""
    a = S.own_activity(db, user, activity_id)
    media = S.media_of(db, [a.id]).get(a.id, [])
    o = S.activity_out(db, a, full=True, media=media)
    return pfai.local_review(o, o["images"] + o["files"])


def history_out(h: PfAiHistory) -> dict:
    return {"id": h.id, "kind": h.kind, "field": h.field, "action": h.action,
            "activity_id": h.activity_id, "media_id": h.media_id, "status": h.status,
            "original": h.original if h.kind == "text" or h.kind == "photo" else "",
            "output": S.jload(h.output_json, {}), "error": h.error, "job_id": h.job_id,
            "created_at": h.created_at, "applied_at": h.applied_at, "ai_generated": True}


@router.get("/ai/history")
def list_history(activity_id: int = 0, db: Session = Depends(get_db),
                 user: User = Depends(require_student)):
    q = db.query(PfAiHistory).filter(PfAiHistory.owner_id == user.id)
    if activity_id:
        q = q.filter(PfAiHistory.activity_id == activity_id)
    return [history_out(h) for h in q.order_by(PfAiHistory.id.desc()).limit(30).all()]


def _own_history(db: Session, user: User, hid: int) -> PfAiHistory:
    h = db.get(PfAiHistory, hid)
    if not h or h.owner_id != user.id:
        raise HTTPException(status_code=404, detail="AI 결과를 찾을 수 없습니다.")
    return h


@router.get("/ai/history/{history_id}")
def get_history(history_id: int, db: Session = Depends(get_db),
                user: User = Depends(require_student)):
    return history_out(_own_history(db, user, history_id))


@router.post("/ai/history/{history_id}/discard")
def discard(history_id: int, db: Session = Depends(get_db), user: User = Depends(require_student)):
    h = _own_history(db, user, history_id)
    if h.status == "pending":
        h.status = "discarded"
        db.commit()
    return history_out(h)


@router.post("/ai/history/{history_id}/apply")
def apply(history_id: int, payload: dict = Body(default={}), db: Session = Depends(get_db),
          user: User = Depends(require_student)):
    """학생 승인 반영. payload 로 학생이 고쳐 쓴 최종 값을 받을 수 있다.

    text  : {value?}                   → 해당 활동의 field
    photo : {caption?, alt_text?}      → 사진 설명·대체텍스트
    organize: {summaries: [id..], categories: [id..], intro: bool, featured: [id..]}
    """
    h = _own_history(db, user, history_id)
    if h.status != "pending":
        raise HTTPException(status_code=400, detail="이미 처리했거나 아직 준비되지 않은 결과입니다.")
    out = S.jload(h.output_json, {})
    applied = []
    if h.kind == "text":
        if h.field not in APPLY_TEXT_FIELDS or not h.activity_id:
            raise HTTPException(status_code=400, detail="이 결과는 직접 복사해서 쓰세요(반영할 칸이 없습니다).")
        a = S.own_activity(db, user, h.activity_id)
        value = str(payload.get("value") if payload.get("value") is not None else out.get("result") or "")
        S.save_history(db, a, "ai_apply")
        S.apply_fields(db, user, a, {h.field: value})
        a.ai_used = True
        applied.append(h.field)
    elif h.kind == "photo":
        m = S.own_media(db, user, h.media_id)
        m.caption = str(payload.get("caption") if payload.get("caption") is not None
                        else out.get("caption") or "")[:500]
        if payload.get("alt_text") is not None or out.get("alt_text"):
            m.alt_text = str(payload.get("alt_text") if payload.get("alt_text") is not None
                             else out.get("alt_text") or "")[:300]
        applied += ["caption", "alt_text"]
    elif h.kind == "organize":
        sums = {s["id"]: s["summary"] for s in out.get("summaries") or []}
        cats = {s["id"]: s["category"] for s in out.get("category_suggestions") or []}
        for aid in [int(i) for i in payload.get("summaries") or []]:
            if aid in sums:
                a = S.own_activity(db, user, aid)
                S.save_history(db, a, "ai_apply")
                a.summary = sums[aid][:500]
                a.ai_used = True
                applied.append(f"summary:{aid}")
        for aid in [int(i) for i in payload.get("categories") or []]:
            if aid in cats and S.valid_category(cats[aid]):
                a = S.own_activity(db, user, aid)
                S.save_history(db, a, "ai_apply")
                a.category = cats[aid]
                applied.append(f"category:{aid}")
        if payload.get("featured"):
            prof = S.get_or_create_profile(db, user)
            valid = {f["id"] for f in out.get("featured") or []}
            ids = [int(i) for i in payload["featured"] if int(i) in valid]
            mine = {r[0] for r in db.query(PfActivity.id).filter(PfActivity.owner_id == user.id,
                                                                PfActivity.id.in_(ids or [0]))}
            prof.featured_json = S.jdump([i for i in ids if i in mine][:6])
            applied.append("featured")
        if payload.get("intro"):
            prof = S.get_or_create_profile(db, user)
            prof.bio = str(payload.get("intro_value") or out.get("intro_draft") or "")[:5000]
            applied.append("bio")
        if payload.get("skills"):
            prof = S.get_or_create_profile(db, user)
            prof.skills_json = S.jdump(S.clean_list(
                S.jload(prof.skills_json, []) + list(out.get("skills") or []), 20, 30))
            applied.append("skills")
    else:
        raise HTTPException(status_code=400, detail="이 결과는 참고용입니다. 직접 수정해서 반영하세요.")
    h.status = "applied"
    h.applied_at = datetime.utcnow()
    db.commit()
    return {"ok": True, "applied": applied, "history": history_out(h)}


# ── 큐 처리 함수(ai_jobs 가 부른다) ───────────────────────────

def handle_job(db: Session, user_id: int, payload: dict) -> dict:
    h = db.get(PfAiHistory, int(payload.get("history_id") or 0))
    if not h or h.owner_id != user_id:
        return {"ok": False, "error": "요청을 찾을 수 없습니다."}
    user = db.get(User, user_id)
    try:
        if h.kind == "text":
            res = pfai.text_action(h.original, h.action, user)
        elif h.kind in ("guide", "review"):
            a = db.get(PfActivity, h.activity_id)
            if not a or a.owner_id != user_id:
                return _fail(db, h, "포트폴리오를 찾을 수 없습니다.")
            media = S.media_of(db, [a.id]).get(a.id, [])
            o = S.activity_out(db, a, full=True, media=media)
            res = pfai.guide(o, user) if h.kind == "guide" else pfai.review(o, o["images"] + o["files"], user)
        elif h.kind == "photo":
            m = db.get(PfMedia, h.media_id)
            if not m or m.owner_id != user_id:
                return _fail(db, h, "사진을 찾을 수 없습니다.")
            data = storage.read(m.thumb_key or m.web_key)   # 작은 사본만 보낸다(비용 절감)
            if data is None:
                return _fail(db, h, "사진 파일을 읽지 못했습니다.")
            data = _to_jpeg(data)
            a = db.get(PfActivity, m.activity_id) if m.activity_id else None
            res = pfai.photo(data, {"title": a.title if a else "", "summary": a.summary if a else ""}, user)
        elif h.kind == "organize":
            ids = S.jload(h.original, [])
            rows = db.query(PfActivity).filter(PfActivity.owner_id == user_id,
                                               PfActivity.id.in_(ids or [0])).all()
            tags = S.tags_of(db, [a.id for a in rows])
            acts = [S.activity_out(db, a, tags.get(a.id), full=True) for a in rows]
            res = pfai.organize(acts, user, [k for k, _ in S.SERVICE["categories"]])
        else:
            return _fail(db, h, "지원하지 않는 요청입니다.")
    except Exception as exc:
        print(f"[포트폴리오 AI] {h.kind} 실패: {type(exc).__name__}", flush=True)
        return _fail(db, h, "처리 중 문제가 생겼습니다. 다시 시도해주세요.")
    if not res.get("ok"):
        return _fail(db, h, res.get("error") or "처리하지 못했습니다.")
    h.output_json = S.jdump({k: v for k, v in res.items() if k != "ok"})
    h.status = "pending"
    db.commit()
    return {"ok": True, "history_id": h.id}


def _fail(db: Session, h: PfAiHistory, msg: str) -> dict:
    h.status = "failed"
    h.error = msg[:300]
    db.commit()
    return {"ok": False, "error": msg}


def _to_jpeg(data: bytes) -> bytes:
    import io
    from PIL import Image
    im = Image.open(io.BytesIO(data))
    im = im.convert("RGB")
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return buf.getvalue()


ai_jobs.register("pf_ai", handle_job)
