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


# ── 모두 한꺼번에(졸업 때) ─────────────────────────────────────
# 업무처리 확인 11/11 '졸업 때 일지를 한꺼번에 내려받는 기능' — 2026-11-27 사용자: 학교가 아니라 학생이 받는다.
# 위의 받기는 일지 한 파일·자소서 한 편씩이라, 졸업할 때 버튼을 여러 번 눌러야 했다. 여기서 zip 하나로 묶는다.

ALL_GUIDE = """기록해 내 기록 전체 — {name}

받은 때: {when}
담긴 것
{lines}

· 일지는 종류마다 파일 하나(한 편마다 새 쪽, 선생님 한마디 포함)입니다.
· 자기소개서·면접 질문은 한 편마다 파일 하나입니다.
· 기록해에서 탈퇴하면 기록이 모두 지워집니다. 이 파일을 잘 보관해 두세요.
"""


@router.get("/all")
def download_all(fmt: str = Query("both", pattern="^(pdf|docx|both)$"),
                 db: Session = Depends(get_db), user: User = Depends(require_student)):
    """내 기록 전부를 zip 하나로. 이용권과 상관없다(본인 것만)."""
    import io
    import zipfile

    from . import ai_service, interview_export, journal_export, resume_export
    from .main import interview_set_out, write_audit
    from .resume_export import safe_filename

    fmts = ("pdf", "docx") if fmt == "both" else (fmt,)
    pdf_error = ""
    lines = []
    count = 0

    def put(z, path, make):
        """make(f) 로 파일을 만들어 담는다. PDF 를 못 만들면(서버 글꼴) Word 만 남기고 안내문에 적는다."""
        nonlocal pdf_error, count
        for f in fmts:
            if f == "pdf" and pdf_error:
                continue
            try:
                z.writestr(f"{path}.{f}", make(f))
                count += 1
            except RuntimeError as exc:
                if f == "pdf":
                    pdf_error = str(exc)
                else:
                    raise

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        # 1. 일지 — 종류마다 한 파일, 하루 일기도 한 파일
        groups = [(ai.KIND_LABEL.get(k, k), _journal_entries(db, user, (k,))) for k in ai.KIND_ORDER]
        groups.append(("하루 일기", _daily_entries(db, user)))
        for label, entries in groups:
            if not entries:
                continue
            name = safe_filename(label.replace("/", "·"))
            put(z, f"1_일지/{name}",
                lambda f, e=entries, t=f"기록해 {label}": (journal_export.build_pdf_many if f == "pdf"
                                                          else journal_export.build_docx_many)(t, e, author=user.name or ""))
            lines.append(f"  · 일지: {label} {len(entries)}편")

        # 2. 자기소개서 — 한 편마다
        letters = (db.query(CoverLetter).filter(CoverLetter.user_id == user.id)
                   .order_by(CoverLetter.updated_at).all())
        used = set()
        n_letters = 0
        for r in letters:
            try:
                content = json.loads(r.content or "{}") or {}
            except (ValueError, TypeError):
                content = {}
            items = [(label, content[key]) for key, label in ai.ALL_TEMPLATES.items()
                     if isinstance(content.get(key), str) and content[key].strip()]
            title = (r.title or "").strip() or "자기소개서"
            if not items:
                continue
            stem, k = safe_filename(title), 2
            while stem in used:
                stem, k = f"{safe_filename(title)}({k})", k + 1
            used.add(stem)
            put(z, f"2_자기소개서/{stem}",
                lambda f, t=title, it=items: resume_export.FORMATS[f][2](user.name or "", t, it))
            n_letters += 1
        if n_letters:
            lines.append(f"  · 자기소개서 {n_letters}편")

        # 3. 면접 질문 — 만든 묶음마다
        sets = (db.query(InterviewQuestionSet).filter(InterviewQuestionSet.user_id == user.id)
                .order_by(InterviewQuestionSet.created_at).all())
        cats = {k: v[0] for k, v in ai_service.INTERVIEW_CATEGORIES.items()}
        n_sets = 0
        for s in sets:
            out = interview_set_out(s)
            if not out.get("questions"):
                continue
            day = (s.created_at + timedelta(hours=9)).strftime("%Y%m%d") if s.created_at else ""
            stem = safe_filename(f"면접질문_{out['letter_title']}_{day}")
            k = 2
            while stem in used:
                stem, k = safe_filename(f"면접질문_{out['letter_title']}_{day}({k})"), k + 1
            used.add(stem)
            put(z, f"3_면접 질문/{stem}",
                lambda f, o=out, c=s.created_at: interview_export.BUILDERS[f](
                    user.name or "", o["letter_title"], c, o["questions"], cats))
            n_sets += 1
        if n_sets:
            lines.append(f"  · 면접 질문 {n_sets}묶음")

        if not lines:
            raise HTTPException(status_code=400, detail="아직 내려받을 기록이 없습니다.")
        now = datetime.utcnow() + timedelta(hours=9)
        guide = ALL_GUIDE.format(name=user.name or "", when=now.strftime("%Y-%m-%d %H:%M"), lines="\n".join(lines))
        if pdf_error:
            guide += "\n※ PDF 는 만들지 못해 Word 파일만 담았습니다: " + pdf_error + "\n"
        z.writestr("꼭 읽어 주세요.txt", guide)

    if count == 0:      # PDF 만 골랐는데 글꼴이 없어 하나도 못 만든 경우
        raise HTTPException(status_code=503, detail="PDF 를 만들지 못했습니다. Word 로 받아 주세요.")
    write_audit(db, request=None, actor=user, action="my_records.download_all",
                target_type="user", target_id=user.id, detail=f"{fmt}/{count}")
    stem = safe_filename(f"기록해 내 기록 전체_{user.name}_{now.strftime('%Y%m%d')}" if user.name
                         else f"기록해 내 기록 전체_{now.strftime('%Y%m%d')}")
    return Response(content=buf.getvalue(), media_type="application/zip", headers={
        "Content-Disposition": f"attachment; filename=\"records.zip\"; filename*=UTF-8''{quote(stem)}.zip"})
