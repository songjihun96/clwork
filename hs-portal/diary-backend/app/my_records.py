"""내 기록 내려받기 — 학생 본인이 자기 기록을 파일로 받는다(2026-11-22 대표님 요청).

무료 체험이 끝나고 결제하지 않아도 기록은 지우지 않는다(사용자 결정 2026-11-22):
- 일지(수업·학교생활·외부활동/학습)·하루 일기: 쓰기는 이용권이 있어야 하지만(2026-11-22) 보기와 여기서 한 파일로 받기는 된다.
- 자기소개서·면접 질문: 새로 쓰기·고치기·AI 는 이용권이 있어야 하지만, 이미 쓴 글은
  이 목록에서 보고 PDF·Word 로 받을 수 있다(내려받기 경로는 main.py — 이용권 없이 본인 것만).
탈퇴하면 모두 지워지므로, 탈퇴 전에 받아 두라고 안내한다.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from . import ai
from .auth import require_student
from .database import get_db
from .models import CoverLetter, DailyDiary, InterviewQuestionSet, JournalEntry, User

router = APIRouter(prefix="/api/my-records", tags=["my-records"])

KINDS = {"all": None, "lesson": ("lesson",), "diary": ("diary",), "activity": ("activity",)}
FORMATS = {"pdf": ("application/pdf", "pdf"),
           "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx")}


def _journal_rows(db: Session, user: User, kinds=None):
    q = db.query(JournalEntry).filter(JournalEntry.user_id == user.id)
    if kinds:
        q = q.filter(JournalEntry.kind.in_(kinds))
    return q.order_by(JournalEntry.entry_date, JournalEntry.id).all()


@router.get("")
def summary(db: Session = Depends(get_db), user: User = Depends(require_student)):
    """받을 수 있는 내 기록. 자기소개서는 이용권이 없어도 목록·내려받기가 된다."""
    from .main import subscription_active

    counts = {k: 0 for k in ai.KIND_ORDER}
    for (kind,) in db.query(JournalEntry.kind).filter(JournalEntry.user_id == user.id).all():
        counts[kind] = counts.get(kind, 0) + 1
    letters = (db.query(CoverLetter).filter(CoverLetter.user_id == user.id)
               .order_by(CoverLetter.updated_at.desc()).all())
    sets = (db.query(InterviewQuestionSet).filter(InterviewQuestionSet.user_id == user.id)
            .order_by(InterviewQuestionSet.created_at.desc()).all())
    by_letter: dict = {}
    for s in sets:
        try:
            n = len(json.loads(s.questions_json or "[]") or [])
        except (ValueError, TypeError):
            n = 0
        by_letter.setdefault(s.cover_letter_id, []).append(
            {"id": s.id, "created_at": s.created_at, "count": n})
    return {
        "editable": subscription_active(db, user, "essay"),
        "journals": {"total": sum(counts.values()),
                     "kinds": [{"kind": k, "label": ai.KIND_LABEL.get(k, k), "count": counts.get(k, 0)}
                               for k in ai.KIND_ORDER]},
        "daily_diaries": db.query(DailyDiary.id).filter(DailyDiary.user_id == user.id).count(),
        "cover_letters": [{"id": r.id, "title": r.title or "제목 없음", "updated_at": r.updated_at,
                           "interview_sets": by_letter.get(r.id, [])} for r in letters],
    }


def _journal_entries(db: Session, user: User, kinds):
    out = []
    for j in _journal_rows(db, user, kinds):
        try:
            content = json.loads(j.content or "{}") or {}
        except (ValueError, TypeError):
            content = {}
        kind = ai.KIND_LABEL.get(j.kind, j.kind)
        items = [("제목", j.title)] if (j.title or "").strip() else []
        for key, label in ai.field_labels(j.kind):
            v = content.get(key)
            if isinstance(v, str) and v.strip():
                items.append((label, v))
        if (j.feedback or "").strip():
            who = f"선생님 한마디({j.feedback_by_name})" if j.feedback_by_name else "선생님 한마디"
            items.append((who, j.feedback))
        meta = " · ".join(x for x in (kind, str(j.entry_date),
                                      j.subject if j.kind == "lesson" else "") if x)
        out.append(((j.title or "").strip() or kind, meta, items))
    return out


def _daily_entries(db: Session, user: User):
    rows = (db.query(DailyDiary).filter(DailyDiary.user_id == user.id)
            .order_by(DailyDiary.day, DailyDiary.id).all())
    return [((r.title or "").strip() or "하루 일기", f"하루 일기 · {r.day}", [("일기", r.body or "")])
            for r in rows if (r.body or "").strip()]


@router.get("/journals")
def download_journals(fmt: str = Query("pdf"), kind: str = Query("all"),
                      daily: bool = Query(True, description="하루 일기도 뒤에 붙인다(전체일 때만)"),
                      db: Session = Depends(get_db), user: User = Depends(require_student)):
    """내 일지를 한 파일로. 한 편마다 새 쪽에서 시작한다. 이용권과 상관없다."""
    if fmt not in FORMATS or kind not in KINDS:
        raise HTTPException(status_code=400, detail="지원하지 않는 형식입니다.")
    from . import journal_export
    from .resume_export import safe_filename
    from .main import write_audit

    entries = _journal_entries(db, user, KINDS[kind])
    if kind == "all" and daily:
        entries += _daily_entries(db, user)
    if not entries:
        raise HTTPException(status_code=400, detail="아직 내려받을 기록이 없습니다.")
    label = "내 일지" if kind == "all" else ai.KIND_LABEL.get(kind, "일지")
    title = f"기록해 {label}"
    builder = journal_export.build_pdf_many if fmt == "pdf" else journal_export.build_docx_many
    try:
        data = builder(title, entries, author=user.name or "")
    except RuntimeError as exc:          # 서버에 한글 글꼴이 없을 때 — Word 는 된다
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        print(f"[내 기록 내려받기] {fmt} 실패: {exc!r}", flush=True)
        raise HTTPException(status_code=500, detail="파일을 만들지 못했습니다.")
    media, ext = FORMATS[fmt]
    day = (datetime.utcnow() + timedelta(hours=9)).strftime("%Y%m%d")
    stem = safe_filename(f"{title}_{user.name}_{day}" if user.name else f"{title}_{day}")
    write_audit(db, request=None, actor=user, action="my_records.download",
                target_type="journal", target_id=None, detail=f"{kind}/{fmt}/{len(entries)}")
    return Response(content=data, media_type=media, headers={
        "Content-Disposition": f"attachment; filename=\"records.{ext}\"; filename*=UTF-8''{quote(stem)}.{ext}"})
