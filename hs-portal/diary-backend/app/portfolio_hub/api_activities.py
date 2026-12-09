"""모듈 1·3·7 — 포트폴리오 활동 CRUD, 검색·필터·정렬·페이지, 임시·자동저장,
수정 이력·복원, 타임라인, 기존 일지 참조 연동.

모든 경로는 학생 본인만 쓴다(require_student). 다른 학생의 id 를 넣으면 404 다.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..auth import require_student
from ..database import get_db
from ..models import JournalEntry, User
from . import service as S
from . import storage
from .models import (PfActivity, PfDraft, PfHistory, PfMedia, PfReference, PfShareLink,
                     PfTag)

router = APIRouter(prefix="/api/pf", tags=["portfolio-hub"])


@router.get("/meta")
def meta(db: Session = Depends(get_db), user: User = Depends(require_student)):
    st = S.all_settings(db)
    return {
        "service": S.SERVICE["key"], "service_name": S.SERVICE["name"],
        "categories": S.categories(db), "visibilities": list(S.VISIBILITIES),
        "period_mode": S.SERVICE["period_mode"],
        "grades": [1, 2, 3], "semesters": [1, 2],
        "current_school_year": S.school_year_of(date.today()), "my_grade": user.grade,
        "limits": {
            "image_max_mb": st["pf.image_max_mb"], "file_max_mb": st["pf.file_max_mb"],
            "max_media_per_activity": st["pf.max_media_per_activity"],
            "quota_mb": st["pf.user_quota_mb"],
            "used_mb": round(S.used_bytes(db, user.id) / 1024 / 1024, 2),
            "uploads_enabled": bool(st["pf.uploads_enabled"]),
            "image_types": ["jpg", "jpeg", "png", "webp"],
            "file_types": [e.lstrip(".") for e in S.ALLOWED_FILE_EXTS],
        },
    }


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db), user: User = Depends(require_student)):
    rows = db.query(PfActivity).filter(PfActivity.owner_id == user.id).all()
    by_cat, by_vis = {}, {"private": 0, "link": 0, "public": 0}
    for a in rows:
        by_cat[a.category] = by_cat.get(a.category, 0) + 1
        by_vis[a.visibility] = by_vis.get(a.visibility, 0) + 1
    recent = sorted(rows, key=lambda a: a.updated_at or datetime.min, reverse=True)[:6]
    ids = [a.id for a in recent]
    tags, media = S.tags_of(db, ids), S.media_of(db, ids)
    image_count = db.query(PfMedia).filter(PfMedia.owner_id == user.id,
                                           PfMedia.kind == "image").count()
    draft = db.query(PfDraft).filter(PfDraft.owner_id == user.id,
                                     PfDraft.activity_key == "new").first()
    prof = S.get_or_create_profile(db, user)
    return {
        "total": len(rows), "published": sum(1 for a in rows if a.status == "published"),
        "drafts": sum(1 for a in rows if a.status == "draft"),
        "image_count": image_count, "by_category": by_cat, "by_visibility": by_vis,
        "has_new_draft": bool(draft),
        "profile": {"public_id": prof.public_id, "page_visibility": prof.page_visibility},
        "recent": [S.activity_out(db, a, tags.get(a.id), media.get(a.id)) for a in recent],
    }


@router.get("/activities")
def list_activities(
    q: str = Query("", max_length=100), category: str = "", visibility: str = "",
    status: str = "", tag: str = "", year: Optional[int] = None, grade: Optional[int] = None,
    sort: str = Query("start", pattern="^(start|end|created|updated|title)$"),
    order: str = Query("desc", pattern="^(asc|desc)$"),
    page: int = Query(1, ge=1), size: int = Query(12, ge=1, le=50),
    db: Session = Depends(get_db), user: User = Depends(require_student),
):
    qry = db.query(PfActivity).filter(PfActivity.owner_id == user.id)
    if q.strip():
        like = f"%{q.strip()}%"
        tag_ids = db.query(PfTag.activity_id).filter(PfTag.owner_id == user.id,
                                                     PfTag.tag.ilike(like))
        qry = qry.filter(or_(PfActivity.title.ilike(like), PfActivity.summary.ilike(like),
                             PfActivity.description.ilike(like), PfActivity.role.ilike(like),
                             PfActivity.id.in_(tag_ids)))
    if category:
        qry = qry.filter(PfActivity.category == category)
    if visibility in S.VISIBILITIES:
        qry = qry.filter(PfActivity.visibility == visibility)
    if status in S.STATUSES:
        qry = qry.filter(PfActivity.status == status)
    if tag:
        qry = qry.filter(PfActivity.id.in_(db.query(PfTag.activity_id).filter(
            PfTag.owner_id == user.id, PfTag.tag == tag)))
    if year:
        qry = qry.filter(PfActivity.school_year == year)
    if grade:
        qry = qry.filter(PfActivity.grade == grade)
    total = qry.count()
    col = S.SORTS[sort]
    # 날짜가 비어 있는 활동은 어느 방향이든 뒤로 보낸다.
    ordering = [col.is_(None), col.asc() if order == "asc" else col.desc(), PfActivity.id.desc()]
    rows = qry.order_by(*ordering).offset((page - 1) * size).limit(size).all()
    ids = [a.id for a in rows]
    tags, media = S.tags_of(db, ids), S.media_of(db, ids)   # 한 번씩만 조회(N+1 방지)
    return {"items": [S.activity_out(db, a, tags.get(a.id), media.get(a.id)) for a in rows],
            "total": total, "page": page, "size": size,
            "pages": max(1, (total + size - 1) // size)}


@router.post("/activities")
def create_activity(payload: dict = Body(...), db: Session = Depends(get_db),
                    user: User = Depends(require_student)):
    a = PfActivity(owner_id=user.id, title="", category="etc")
    data = dict(payload)
    data.setdefault("title", "")
    S.apply_fields(db, user, a, data)
    db.add(a)
    db.flush()
    S.set_tags(db, a, payload.get("tags") or [])
    # 새 글 자동저장 초안은 실제로 만들었으니 지운다.
    db.query(PfDraft).filter(PfDraft.owner_id == user.id,
                             PfDraft.activity_key == "new").delete(synchronize_session=False)
    db.commit()
    db.refresh(a)
    return detail_out(db, user, a)


def detail_out(db: Session, user: User, a: PfActivity) -> dict:
    out = S.activity_out(db, a, S.tags_of(db, [a.id]).get(a.id), S.media_of(db, [a.id]).get(a.id),
                         full=True)
    refs = db.query(PfReference).filter(PfReference.activity_id == a.id).all()
    jids = [r.ref_id for r in refs if r.ref_type == "journal"]
    journals = {j.id: j for j in db.query(JournalEntry).filter(
        JournalEntry.id.in_(jids or [0]), JournalEntry.user_id == user.id).all()}
    out["references"] = []
    for r in refs:
        j = journals.get(r.ref_id)
        # 원본이 지워졌으면 "원본 없음"으로만 보인다. 연결 자체는 남겨 둔다.
        out["references"].append({
            "id": r.id, "ref_type": r.ref_type, "ref_id": r.ref_id, "exists": bool(j),
            "title": (j.title or "") if j else "", "kind": j.kind if j else "",
            "entry_date": j.entry_date if j else None,
            "excerpt": journal_text(j)[:160] if j else "",
        })
    out["share_links"] = [{"id": l.id, "hint": l.token_hint, "expires_at": l.expires_at,
                           "revoked": bool(l.revoked_at)}
                          for l in db.query(PfShareLink).filter(PfShareLink.activity_id == a.id).all()]
    return out


@router.get("/activities/{activity_id}")
def get_activity(activity_id: int, db: Session = Depends(get_db),
                 user: User = Depends(require_student)):
    return detail_out(db, user, S.own_activity(db, user, activity_id))


@router.put("/activities/{activity_id}")
def update_activity(activity_id: int, payload: dict = Body(...), db: Session = Depends(get_db),
                    user: User = Depends(require_student)):
    a = S.own_activity(db, user, activity_id)
    S.save_history(db, a, "update")
    S.apply_fields(db, user, a, payload)
    if "tags" in payload:
        S.set_tags(db, a, payload["tags"])
    a.updated_at = datetime.utcnow()
    db.query(PfDraft).filter(PfDraft.owner_id == user.id,
                             PfDraft.activity_key == str(a.id)).delete(synchronize_session=False)
    db.commit()
    return detail_out(db, user, a)


@router.delete("/activities/{activity_id}")
def delete_activity(activity_id: int, db: Session = Depends(get_db),
                    user: User = Depends(require_student)):
    a = S.own_activity(db, user, activity_id)
    S.delete_activity_rows(db, a, storage)
    db.commit()
    return {"ok": True}


@router.post("/activities/{activity_id}/duplicate")
def duplicate_activity(activity_id: int, db: Session = Depends(get_db),
                       user: User = Depends(require_student)):
    src = S.own_activity(db, user, activity_id)
    copy = PfActivity(owner_id=user.id)
    for col in ("summary", "description", "category", "start_date", "end_date", "process",
                "role", "skills_json", "outcome", "achievements", "links_json", "school_year",
                "semester", "grade"):
        setattr(copy, col, getattr(src, col))
    copy.title = f"{src.title} (사본)"[:150]
    copy.visibility, copy.status = "private", "draft"   # 사본은 항상 비공개 초안
    db.add(copy)
    db.flush()
    S.set_tags(db, copy, S.tags_of(db, [src.id]).get(src.id, []))
    for m in db.query(PfMedia).filter(PfMedia.activity_id == src.id).all():
        k1, k2, k3 = storage.copy_files(user.id, m.storage_key, m.web_key, m.thumb_key)
        if not k1:
            continue
        nm = PfMedia(owner_id=user.id, activity_id=copy.id, kind=m.kind,
                     original_name=m.original_name, mime=m.mime, ext=m.ext,
                     size_bytes=m.size_bytes, storage_key=k1, web_key=k2, thumb_key=k3,
                     width=m.width, height=m.height, caption=m.caption, alt_text=m.alt_text,
                     sort_order=m.sort_order, is_public=m.is_public, checksum=m.checksum)
        db.add(nm)
        db.flush()
        if src.cover_media_id == m.id:
            copy.cover_media_id = nm.id
    for r in db.query(PfReference).filter(PfReference.activity_id == src.id).all():
        db.add(PfReference(activity_id=copy.id, owner_id=user.id, ref_type=r.ref_type,
                           ref_id=r.ref_id))
    db.commit()
    return detail_out(db, user, copy)


# ── 이력 ────────────────────────────────────────────────────

@router.get("/activities/{activity_id}/history")
def history(activity_id: int, db: Session = Depends(get_db), user: User = Depends(require_student)):
    S.own_activity(db, user, activity_id)
    rows = (db.query(PfHistory).filter(PfHistory.activity_id == activity_id,
                                       PfHistory.owner_id == user.id)
            .order_by(PfHistory.id.desc()).limit(50).all())
    return [{"id": h.id, "reason": h.reason, "created_at": h.created_at,
             "snapshot": S.jload(h.snapshot_json, {})} for h in rows]


@router.post("/activities/{activity_id}/history/{history_id}/restore")
def restore(activity_id: int, history_id: int, db: Session = Depends(get_db),
            user: User = Depends(require_student)):
    a = S.own_activity(db, user, activity_id)
    h = db.get(PfHistory, history_id)
    if not h or h.activity_id != a.id or h.owner_id != user.id:
        raise HTTPException(status_code=404, detail="이력을 찾을 수 없습니다.")
    snap = S.jload(h.snapshot_json, {})
    S.save_history(db, a, "restore")
    S.apply_fields(db, user, a, {k: v for k, v in snap.items() if k in S.EDITABLE_FIELDS})
    S.set_tags(db, a, snap.get("tags") or [])
    db.commit()
    return detail_out(db, user, a)


# ── 임시·자동저장 ───────────────────────────────────────────

def _draft_key(activity_id: Optional[int]) -> str:
    return str(int(activity_id)) if activity_id else "new"


@router.get("/drafts")
def get_draft(activity_id: Optional[int] = None, db: Session = Depends(get_db),
              user: User = Depends(require_student)):
    if activity_id:
        S.own_activity(db, user, activity_id)
    d = db.query(PfDraft).filter(PfDraft.owner_id == user.id,
                                 PfDraft.activity_key == _draft_key(activity_id)).first()
    if not d:
        return {"draft": None}
    return {"draft": S.jload(d.data_json, {}), "updated_at": d.updated_at}


@router.put("/drafts")
def save_draft(payload: dict = Body(...), activity_id: Optional[int] = None,
               db: Session = Depends(get_db), user: User = Depends(require_student)):
    if activity_id:
        S.own_activity(db, user, activity_id)
    raw = json.dumps(payload, ensure_ascii=False)
    if len(raw) > 200_000:
        raise HTTPException(status_code=400, detail="임시저장할 내용이 너무 깁니다.")
    key = _draft_key(activity_id)
    d = db.query(PfDraft).filter(PfDraft.owner_id == user.id, PfDraft.activity_key == key).first()
    if not d:
        d = PfDraft(owner_id=user.id, activity_key=key, activity_id=activity_id)
        db.add(d)
    d.data_json = raw
    d.updated_at = datetime.utcnow()
    db.commit()
    return {"ok": True, "updated_at": d.updated_at}


@router.delete("/drafts")
def delete_draft(activity_id: Optional[int] = None, db: Session = Depends(get_db),
                 user: User = Depends(require_student)):
    db.query(PfDraft).filter(PfDraft.owner_id == user.id,
                             PfDraft.activity_key == _draft_key(activity_id)).delete(
        synchronize_session=False)
    db.commit()
    return {"ok": True}


# ── 태그 ────────────────────────────────────────────────────

@router.get("/tags")
def my_tags(db: Session = Depends(get_db), user: User = Depends(require_student)):
    from sqlalchemy import func
    rows = (db.query(PfTag.tag, func.count(PfTag.id)).filter(PfTag.owner_id == user.id)
            .group_by(PfTag.tag).order_by(func.count(PfTag.id).desc()).limit(100).all())
    return [{"tag": t, "count": c} for t, c in rows]


# ── 타임라인 ────────────────────────────────────────────────

@router.get("/timeline")
def timeline(group: str = Query("year", pattern="^(year|month|school_year|semester|grade)$"),
             sort: str = Query("start", pattern="^(start|end|created)$"),
             order: str = Query("desc", pattern="^(asc|desc)$"),
             category: str = "", db: Session = Depends(get_db),
             user: User = Depends(require_student)):
    qry = db.query(PfActivity).filter(PfActivity.owner_id == user.id)
    if category:
        qry = qry.filter(PfActivity.category == category)
    rows = qry.all()
    ids = [a.id for a in rows]
    tags, media = S.tags_of(db, ids), S.media_of(db, ids)
    return build_timeline(db, rows, tags, media, group, sort, order)


def _sort_date(a: PfActivity, sort: str):
    if sort == "end":
        return a.end_date or a.start_date or (a.created_at.date() if a.created_at else date.min)
    if sort == "created":
        return a.created_at.date() if a.created_at else date.min
    return a.start_date or (a.created_at.date() if a.created_at else date.min)


def build_timeline(db, rows, tags, media, group, sort, order, token: str = "",
                   owner_view: bool = True) -> dict:
    """활동을 묶음(연도·월·학년도·학기·학년)으로 나눈다.

    기간이 겹쳐도 각 활동은 기준 날짜(시작일/종료일/작성일) 하나로 한 묶음에만
    들어간다 — 같은 활동이 두 번 보이지 않는다. 겹치는 활동은 `overlaps` 로 알려준다.
    """
    rev = order == "desc"
    rows = sorted(rows, key=lambda a: (_sort_date(a, sort), a.id), reverse=rev)
    groups, index = [], {}
    for a in rows:
        d = _sort_date(a, sort)
        if group == "month":
            key, label = f"{d.year}-{d.month:02d}", f"{d.year}년 {d.month}월"
        elif group == "school_year":
            sy = a.school_year or S.school_year_of(d)
            key, label = str(sy), f"{sy}학년도"
        elif group == "semester":
            sy = a.school_year or S.school_year_of(d)
            sm = a.semester or S.semester_of(d)
            key, label = f"{sy}-{sm}", f"{sy}학년도 {sm}학기"
        elif group == "grade":
            key = str(a.grade or 0)
            label = f"{a.grade}학년" if a.grade else "학년 미정"
        else:
            key, label = str(d.year), f"{d.year}년"
        if key not in index:
            index[key] = {"key": key, "label": label, "items": []}
            groups.append(index[key])
        index[key]["items"].append(S.activity_out(db, a, tags.get(a.id), media.get(a.id),
                                                  token=token, owner_view=owner_view))
    # 겹치는 기간 표시
    spans = [(a.id, a.start_date, a.end_date or date.today()) for a in rows if a.start_date]
    overlaps = {}
    for i, (ia, sa, ea) in enumerate(spans):
        for ib, sb, eb in spans[i + 1:]:
            if sa <= eb and sb <= ea:
                overlaps.setdefault(ia, []).append(ib)
                overlaps.setdefault(ib, []).append(ia)
    for g in groups:
        for it in g["items"]:
            it["overlaps"] = overlaps.get(it["id"], [])
    return {"group": group, "sort": sort, "order": order, "groups": groups, "total": len(rows)}


# ── 기존 기록(일지) 연동 ─────────────────────────────────────

def journal_text(j: JournalEntry) -> str:
    try:
        content = json.loads(j.content or "{}")
    except (TypeError, ValueError):
        content = {}
    if isinstance(content, dict):
        return "\n".join(str(v) for v in content.values() if v).strip()
    return str(content)


@router.get("/journals")
def linkable_journals(q: str = "", kind: str = "", limit: int = Query(50, ge=1, le=200),
                      db: Session = Depends(get_db), user: User = Depends(require_student)):
    """연결할 수 있는 내 일지(학교생활 일지·수업 일지). 본인 것만."""
    qry = db.query(JournalEntry).filter(JournalEntry.user_id == user.id)
    if kind in ("diary", "lesson"):
        qry = qry.filter(JournalEntry.kind == kind)
    if q.strip():
        like = f"%{q.strip()}%"
        qry = qry.filter(or_(JournalEntry.title.ilike(like), JournalEntry.content.ilike(like),
                             JournalEntry.subject.ilike(like)))
    rows = qry.order_by(JournalEntry.entry_date.desc()).limit(limit).all()
    return [{"id": j.id, "kind": j.kind,
             "kind_label": "수업 일지" if j.kind == "lesson" else "학교생활 일지",
             "title": j.title or "", "subject": j.subject or "", "entry_date": j.entry_date,
             "excerpt": journal_text(j)[:120]} for j in rows]


def _own_journal(db: Session, user: User, jid: int) -> JournalEntry:
    j = db.get(JournalEntry, jid)
    # 원본 기록 권한을 따로 확인한다: 내 일지만 연결할 수 있다.
    if not j or j.user_id != user.id:
        raise HTTPException(status_code=404, detail="기록을 찾을 수 없습니다.")
    return j


@router.post("/activities/{activity_id}/references")
def add_reference(activity_id: int, payload: dict = Body(...), db: Session = Depends(get_db),
                  user: User = Depends(require_student)):
    a = S.own_activity(db, user, activity_id)
    ids = payload.get("journal_ids") or ([payload["journal_id"]] if payload.get("journal_id") else [])
    added = 0
    for jid in ids[:50]:
        j = _own_journal(db, user, int(jid))
        exists = db.query(PfReference).filter(PfReference.activity_id == a.id,
                                              PfReference.ref_type == "journal",
                                              PfReference.ref_id == j.id).first()
        if not exists:
            db.add(PfReference(activity_id=a.id, owner_id=user.id, ref_type="journal", ref_id=j.id))
            added += 1
    db.commit()
    return {"ok": True, "added": added, "activity": detail_out(db, user, a)}


@router.delete("/references/{ref_id}")
def remove_reference(ref_id: int, db: Session = Depends(get_db),
                     user: User = Depends(require_student)):
    r = db.get(PfReference, ref_id)
    if not r or r.owner_id != user.id:
        raise HTTPException(status_code=404, detail="연결을 찾을 수 없습니다.")
    db.delete(r)
    db.commit()
    return {"ok": True}


@router.post("/activities/from-journal")
def from_journal(payload: dict = Body(...), db: Session = Depends(get_db),
                 user: User = Depends(require_student)):
    """일지 한 편으로 새 활동을 만든다. 일지 원문은 복사만 하고 원본은 그대로 둔다."""
    j = _own_journal(db, user, int(payload.get("journal_id") or 0))
    category = payload.get("category") or ("class" if j.kind == "lesson" else "school_life")
    a = PfActivity(owner_id=user.id)
    S.apply_fields(db, user, a, {
        "title": (j.title or (f"{j.subject} 수업" if j.subject else "") or
                  f"{j.entry_date:%Y.%m.%d} 기록"),
        "description": journal_text(j), "category": category,
        "start_date": j.entry_date, "end_date": j.entry_date,
    })
    db.add(a)
    db.flush()
    db.add(PfReference(activity_id=a.id, owner_id=user.id, ref_type="journal", ref_id=j.id))
    db.commit()
    return detail_out(db, user, a)
