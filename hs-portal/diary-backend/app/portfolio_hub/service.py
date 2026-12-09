"""포트폴리오 허브 공용 로직 — 상수, 운영 설정, 권한 조회, 직렬화, 타임라인.

서비스마다 달라지는 것(카테고리, 기간 구분 방식)은 `SERVICE` 한 곳에 모은다.
다른 서비스(예: 출근해)로 옮길 때는 이 사전만 바꾸면 나머지 코드는 그대로 쓴다.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import date, datetime
from typing import Dict, Iterable, List, Optional

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import Setting, User
from .models import (PfActivity, PfAiHistory, PfDraft, PfHistory, PfMedia, PfProfile, PfReference,
                     PfShareLink, PfTag)

# ── 서비스별 규칙(기록해) ─────────────────────────────────────
SERVICE = {
    "key": "diary",
    "name": "기록해",
    "categories": [
        ("school_life", "학교생활"),
        ("class", "수업 활동"),
        ("project", "프로젝트"),
        ("inquiry", "탐구 활동"),
        ("research", "연구 활동"),
        ("club", "동아리 활동"),
        ("career", "진로 활동"),
        ("award", "자격증 및 수상"),
        ("etc", "기타 활동"),
    ],
    # 기록해는 학년도(3월 시작)·학기·학년으로 나눈다.
    "period_mode": "school",
}

VISIBILITIES = ("private", "link", "public")
STATUSES = ("draft", "published")
SORTS = {"start": PfActivity.start_date, "end": PfActivity.end_date,
         "created": PfActivity.created_at, "updated": PfActivity.updated_at,
         "title": PfActivity.title}

# 운영 설정 기본값. 관리자 화면에서 settings 표(pf.*)에 저장하면 그 값이 우선이다.
DEFAULT_SETTINGS = {
    "pf.image_max_mb": 15,
    "pf.file_max_mb": 20,
    "pf.max_media_per_activity": 30,
    "pf.user_quota_mb": 500,
    "pf.ai_daily_limit": 30,
    "pf.ai_photo_daily_limit": 10,
    "pf.pdf_daily_limit": 30,
    "pf.uploads_enabled": 1,
}

ALLOWED_FILE_EXTS = (".pdf", ".pptx", ".docx", ".xlsx", ".zip")


def get_setting(db: Session, key: str):
    default = DEFAULT_SETTINGS.get(key)
    row = db.get(Setting, key)
    if row is None or row.value in (None, ""):
        return default
    try:
        return int(row.value)
    except (TypeError, ValueError):
        return default


def set_setting(db: Session, key: str, value) -> None:
    if key not in DEFAULT_SETTINGS:
        raise HTTPException(status_code=400, detail="알 수 없는 설정입니다.")
    row = db.get(Setting, key)
    if row is None:
        row = Setting(key=key, value=str(value))
        db.add(row)
    else:
        row.value = str(value)


def all_settings(db: Session) -> dict:
    return {k: get_setting(db, k) for k in DEFAULT_SETTINGS}


def categories(db: Session) -> List[dict]:
    """카테고리 목록. 관리자가 표시 이름을 바꾸거나 끌 수 있다(pf.categories)."""
    override = {}
    row = db.get(Setting, "pf.categories")
    if row and row.value:
        try:
            override = json.loads(row.value) or {}
        except ValueError:
            override = {}
    out = []
    for key, label in SERVICE["categories"]:
        o = override.get(key) or {}
        out.append({"key": key, "label": (o.get("label") or label)[:20],
                    "enabled": bool(o.get("enabled", True))})
    return out


def category_label(db: Session, key: str) -> str:
    for c in categories(db):
        if c["key"] == key:
            return c["label"]
    return key


def valid_category(key: str) -> bool:
    return key in {k for k, _ in SERVICE["categories"]}


# ── 학년도·학기·학년 ─────────────────────────────────────────

def school_year_of(d: date) -> int:
    return d.year if d.month >= 3 else d.year - 1


def semester_of(d: date) -> int:
    return 1 if 3 <= d.month <= 8 else 2


def grade_at(user: User, d: date) -> Optional[int]:
    if not getattr(user, "grade", None) or not d:
        return None
    g = user.grade - (school_year_of(date.today()) - school_year_of(d))
    return g if 1 <= g <= 6 else None


def fill_period(user: User, a: PfActivity, explicit: dict) -> None:
    """시작일로 학년도·학기·학년을 채운다. 학생이 직접 넣은 값은 덮지 않는다."""
    if not a.start_date:
        return
    if "school_year" not in explicit or explicit.get("school_year") is None:
        a.school_year = school_year_of(a.start_date)
    if "semester" not in explicit or explicit.get("semester") is None:
        a.semester = semester_of(a.start_date)
    if "grade" not in explicit or explicit.get("grade") is None:
        a.grade = grade_at(user, a.start_date)


# ── JSON 칸 ─────────────────────────────────────────────────

def jload(raw, default):
    try:
        v = json.loads(raw or "")
        return v if isinstance(v, type(default)) else default
    except (TypeError, ValueError):
        return default


def jdump(v) -> str:
    return json.dumps(v, ensure_ascii=False)


def clean_list(values, max_items: int = 30, max_len: int = 40) -> List[str]:
    out, seen = [], set()
    for v in values or []:
        s = str(v or "").strip()[:max_len]
        if s and s.lower() not in seen:
            seen.add(s.lower())
            out.append(s)
        if len(out) >= max_items:
            break
    return out


def clean_links(values, max_items: int = 10) -> List[dict]:
    """외부 링크. http/https 만 허용한다(javascript: 같은 XSS 경로 차단)."""
    out = []
    for v in values or []:
        if not isinstance(v, dict):
            continue
        url = str(v.get("url") or "").strip()[:500]
        if not (url.startswith("https://") or url.startswith("http://")):
            continue
        out.append({"label": str(v.get("label") or "").strip()[:40] or url[:40], "url": url})
        if len(out) >= max_items:
            break
    return out


# ── 소유 확인(IDOR 방지) ──────────────────────────────────────

def own_activity(db: Session, user: User, activity_id: int) -> PfActivity:
    a = db.get(PfActivity, activity_id)
    if not a or a.owner_id != user.id:
        raise HTTPException(status_code=404, detail="포트폴리오를 찾을 수 없습니다.")
    return a


def own_media(db: Session, user: User, media_id: int) -> PfMedia:
    m = db.get(PfMedia, media_id)
    if not m or m.owner_id != user.id:
        raise HTTPException(status_code=404, detail="파일을 찾을 수 없습니다.")
    return m


# ── 직렬화 ──────────────────────────────────────────────────

def media_url(m: PfMedia, variant: str = "web", token: str = "") -> str:
    q = f"?variant={variant}"
    if token:
        q += f"&t={token}"
    return f"/api/pf/media/{m.id}{q}"


def media_out(m: PfMedia, token: str = "", owner_view: bool = True) -> dict:
    out = {
        "id": m.id, "activity_id": m.activity_id, "kind": m.kind,
        "name": m.original_name, "mime": m.mime, "ext": m.ext, "size": m.size_bytes,
        "width": m.width, "height": m.height, "caption": m.caption, "alt_text": m.alt_text,
        "sort_order": m.sort_order, "is_public": bool(m.is_public),
        "url": media_url(m, "web" if m.kind == "image" else "file", token),
        "thumbnail_url": media_url(m, "thumbnail", token) if m.kind == "image" else "",
    }
    if owner_view:
        out["original_url"] = media_url(m, "original") if m.kind == "image" else out["url"]
        out["admin_hidden"] = bool(m.admin_hidden)
        out["created_at"] = m.created_at
    return out


def tags_of(db: Session, ids: List[int]) -> Dict[int, List[str]]:
    out: Dict[int, List[str]] = {}
    if not ids:
        return out
    for t in db.query(PfTag).filter(PfTag.activity_id.in_(ids)).order_by(PfTag.id).all():
        out.setdefault(t.activity_id, []).append(t.tag)
    return out


def media_of(db: Session, ids: List[int], public_only: bool = False) -> Dict[int, List[PfMedia]]:
    out: Dict[int, List[PfMedia]] = {}
    if not ids:
        return out
    q = db.query(PfMedia).filter(PfMedia.activity_id.in_(ids))
    if public_only:
        q = q.filter(PfMedia.admin_hidden.is_(False))
    for m in q.order_by(PfMedia.sort_order, PfMedia.id).all():
        out.setdefault(m.activity_id, []).append(m)
    return out


def activity_out(db: Session, a: PfActivity, tags: List[str] = None,
                 media: List[PfMedia] = None, full: bool = False, token: str = "",
                 owner_view: bool = True) -> dict:
    media = media or []
    images = [m for m in media if m.kind == "image"]
    cover = next((m for m in images if m.id == a.cover_media_id), images[0] if images else None)
    out = {
        "id": a.id, "title": a.title, "summary": a.summary,
        "category": a.category, "category_label": category_label(db, a.category),
        "start_date": a.start_date, "end_date": a.end_date,
        "ongoing": bool(a.start_date and not a.end_date),
        "school_year": a.school_year, "semester": a.semester, "grade": a.grade,
        "visibility": a.visibility, "status": a.status, "is_featured": bool(a.is_featured),
        "tags": tags or [],
        "cover": media_out(cover, token, owner_view) if cover else None,
        "image_count": len(images), "file_count": len(media) - len(images),
        "created_at": a.created_at, "updated_at": a.updated_at,
    }
    if owner_view:
        out["admin_hidden"] = bool(a.admin_hidden)
        out["hidden_reason"] = a.hidden_reason or ""
        out["ai_used"] = bool(a.ai_used)
        out["cover_media_id"] = a.cover_media_id
    if full:
        out.update({
            "description": a.description, "process": a.process, "role": a.role,
            "skills": jload(a.skills_json, []), "outcome": a.outcome,
            "achievements": a.achievements, "links": jload(a.links_json, []),
            "images": [media_out(m, token, owner_view) for m in images],
            "files": [media_out(m, token, owner_view) for m in media
                      if m.kind == "file" and (owner_view or m.is_public)],
        })
    return out


EDITABLE_FIELDS = ("title", "summary", "description", "category", "start_date", "end_date",
                   "process", "role", "skills", "outcome", "achievements", "links",
                   "visibility", "status", "school_year", "semester", "grade", "is_featured")
TEXT_FIELDS = ("title", "summary", "description", "process", "role", "outcome", "achievements")


def snapshot(db: Session, a: PfActivity) -> dict:
    tags = tags_of(db, [a.id]).get(a.id, [])
    return {
        "title": a.title, "summary": a.summary, "description": a.description,
        "category": a.category,
        "start_date": a.start_date.isoformat() if a.start_date else None,
        "end_date": a.end_date.isoformat() if a.end_date else None,
        "process": a.process, "role": a.role, "skills": jload(a.skills_json, []),
        "outcome": a.outcome, "achievements": a.achievements,
        "links": jload(a.links_json, []), "visibility": a.visibility, "status": a.status,
        "school_year": a.school_year, "semester": a.semester, "grade": a.grade,
        "is_featured": bool(a.is_featured), "tags": tags,
    }


def save_history(db: Session, a: PfActivity, reason: str) -> None:
    db.add(PfHistory(activity_id=a.id, owner_id=a.owner_id, reason=reason,
                     snapshot_json=jdump(snapshot(db, a))))
    # 이력은 활동당 최근 50개만 남긴다(저장 공간 관리).
    ids = [r[0] for r in db.query(PfHistory.id).filter(PfHistory.activity_id == a.id)
           .order_by(PfHistory.id.desc()).offset(49).all()]
    if ids:
        db.query(PfHistory).filter(PfHistory.id.in_(ids)).delete(synchronize_session=False)


def set_tags(db: Session, a: PfActivity, tags: Iterable[str]) -> List[str]:
    clean = clean_list([str(t).lstrip("#") for t in (tags or [])], max_items=20, max_len=30)
    db.query(PfTag).filter(PfTag.activity_id == a.id).delete(synchronize_session=False)
    for t in clean:
        db.add(PfTag(activity_id=a.id, owner_id=a.owner_id, tag=t))
    return clean


def parse_date(v) -> Optional[date]:
    if v in (None, ""):
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        raise HTTPException(status_code=400, detail="날짜 형식이 올바르지 않습니다(YYYY-MM-DD).")


def apply_fields(db: Session, user: User, a: PfActivity, data: dict) -> None:
    """검증 후 칸을 채운다. 들어온 칸만 바꾼다."""
    if "title" in data:
        title = str(data["title"] or "").strip()
        if not title:
            raise HTTPException(status_code=400, detail="제목을 입력해주세요.")
        a.title = title[:150]
    for key, limit in (("summary", 500), ("role", 300)):
        if key in data:
            setattr(a, key, str(data[key] or "")[:limit])
    for key in ("description", "process", "outcome", "achievements"):
        if key in data:
            setattr(a, key, str(data[key] or "")[:20000])
    if "category" in data:
        if not valid_category(str(data["category"] or "")):
            raise HTTPException(status_code=400, detail="올바르지 않은 카테고리입니다.")
        a.category = data["category"]
    if "start_date" in data:
        a.start_date = parse_date(data["start_date"])
    if "end_date" in data:
        a.end_date = parse_date(data["end_date"])
    if a.start_date and a.end_date and a.end_date < a.start_date:
        raise HTTPException(status_code=400, detail="종료일이 시작일보다 빠릅니다.")
    if "skills" in data:
        a.skills_json = jdump(clean_list(data["skills"]))
    if "links" in data:
        a.links_json = jdump(clean_links(data["links"]))
    if "visibility" in data:
        if data["visibility"] not in VISIBILITIES:
            raise HTTPException(status_code=400, detail="올바르지 않은 공개 범위입니다.")
        a.visibility = data["visibility"]
    if "status" in data:
        if data["status"] not in STATUSES:
            raise HTTPException(status_code=400, detail="올바르지 않은 상태입니다.")
        a.status = data["status"]
    if "is_featured" in data:
        a.is_featured = bool(data["is_featured"])
    for key, lo, hi in (("school_year", 2000, 2100), ("semester", 1, 2), ("grade", 1, 6)):
        if key in data:
            v = data[key]
            if v in (None, ""):
                setattr(a, key, None)
                continue
            try:
                v = int(v)
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail="학년도·학기·학년은 숫자로 넣어주세요.")
            if not lo <= v <= hi:
                raise HTTPException(status_code=400, detail="학년도·학기·학년 값이 범위를 벗어났습니다.")
            setattr(a, key, v)
    fill_period(user, a, data)


# ── 저장 공간 ───────────────────────────────────────────────

def used_bytes(db: Session, owner_id: int) -> int:
    return int(db.query(func.coalesce(func.sum(PfMedia.size_bytes), 0))
               .filter(PfMedia.owner_id == owner_id).scalar() or 0)


# ── 공개 페이지·공유 링크 ─────────────────────────────────────

def hash_token(token: str) -> str:
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def new_public_id() -> str:
    return secrets.token_urlsafe(9).replace("-", "a").replace("_", "b")


def get_or_create_profile(db: Session, user: User) -> PfProfile:
    p = db.query(PfProfile).filter(PfProfile.owner_id == user.id).first()
    if p:
        return p
    for _ in range(5):
        pid = new_public_id()
        if not db.query(PfProfile).filter(PfProfile.public_id == pid).first():
            break
    p = PfProfile(owner_id=user.id, public_id=pid, display_name=(user.name or "")[:60])
    db.add(p)
    db.commit()
    db.refresh(p)
    return p


def resolve_share(db: Session, token: str) -> Optional[PfShareLink]:
    """토큰으로 살아 있는 공유 링크를 찾는다. 없거나 만료·폐기면 None."""
    if not token or len(token) < 16 or len(token) > 128:
        return None
    link = db.query(PfShareLink).filter(PfShareLink.token_hash == hash_token(token)).first()
    if not link or link.revoked_at is not None:
        return None
    if link.expires_at is not None and link.expires_at <= datetime.utcnow():
        return None
    return link


def activity_visible(a: PfActivity, ctx: str, link: Optional[PfShareLink] = None) -> bool:
    """남이 이 활동을 볼 수 있는가. ctx: public(공개 페이지) / share(공유 링크)."""
    if a is None or a.admin_hidden:
        return False
    if ctx == "public":
        return a.visibility == "public"
    if ctx == "share" and link is not None:
        if link.owner_id != a.owner_id:
            return False
        if link.scope == "activity":
            # 활동 하나만 공유한 링크. 학생이 나중에 '나만 보기'로 바꾸면 링크도 막힌다.
            return link.activity_id == a.id and a.visibility != "private"
        return a.visibility in ("public", "link")
    return False


def delete_activity_rows(db: Session, a: PfActivity, store) -> None:
    """활동과 딸린 것(사진·파일·태그·참조·공유·초안·이력)을 지운다. 원본 일지는 그대로."""
    # 외래키 순서를 지키려고 딸린 행을 먼저 바로 지운다(ORM 단위 작업은 순서를 보장하지 않는다).
    for m in db.query(PfMedia).filter(PfMedia.activity_id == a.id).all():
        store.delete_files(m.storage_key, m.web_key, m.thumb_key)
    db.query(PfMedia).filter(PfMedia.activity_id == a.id).delete(synchronize_session=False)
    # AI 사용 기록은 하루 한도 계산에 쓰이므로 남기고 활동 연결만 끊는다.
    db.query(PfAiHistory).filter(PfAiHistory.activity_id == a.id).update(
        {PfAiHistory.activity_id: None}, synchronize_session=False)
    for model in (PfTag, PfReference, PfHistory):
        db.query(model).filter(model.activity_id == a.id).delete(synchronize_session=False)
    db.query(PfShareLink).filter(PfShareLink.activity_id == a.id).delete(synchronize_session=False)
    db.query(PfDraft).filter(PfDraft.owner_id == a.owner_id,
                             PfDraft.activity_key == str(a.id)).delete(synchronize_session=False)
    prof = db.query(PfProfile).filter(PfProfile.owner_id == a.owner_id).first()
    if prof:
        feat = [i for i in jload(prof.featured_json, []) if i != a.id]
        prof.featured_json = jdump(feat)
    db.delete(a)


def mask_name(name: str) -> str:
    """관리자 화면용 이름 가림. 홍길동 → 홍*동, 김철 → 김*."""
    n = (name or "").strip()
    if len(n) <= 1:
        return n or "-"
    if len(n) == 2:
        return n[0] + "*"
    return n[0] + "*" * (len(n) - 2) + n[-1]
