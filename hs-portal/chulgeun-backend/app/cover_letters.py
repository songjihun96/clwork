"""학생: 자기소개서 작성(이직용)·예상 면접 질문(2026-12-06, 기록해 자기소개서 화면 재사용).

기록해 hs-portal/diary-backend/app/main.py 의 /api/cover-letters·/api/interview-questions 를 출근해로 옮겼다.
경로는 모두 /api/s 아래(학생 전용)이고, 응답 모양은 기록해 화면이 그대로 쓸 수 있게 같게 두었다.

지키는 것(작업 패킷 T-20261206-c89101-s2 · API 약속)
  · 모든 경로는 본인 member_id 로 거른다. 남의 것·없는 것은 404(있는지도 숨긴다).
  · 학생만. 401·403 에는 X-Error-Code 헤더(auth_expired | not_student | school_required | school_closed |
    ai_consent_required)를 붙인다. 본문은 출근해 방식대로 {"detail": 한국어 문장} 하나.
  · 학교 이용 기간: 쓰기·고치기·재료·점검·AI 는 기간 안에만. meta·목록·한 편 보기·면접 질문 목록·
    내려받기·지우기는 기간이 끝나도 본인 것은 된다.
  · AI: 자기소개서 AI 동의(고민 게시판 ai_ok 와 따로)가 없으면 403, 키가 없으면 503.
    부르다 실패하면 generate·verify·motive-questions·records analyze 는 200 + result.ok=false,
    면접 질문 만들기만 502. 직접 쓰기·저장·내려받기는 AI 와 상관없이 늘 된다.
  · 재료는 본인의 업무일지·자기개발일지만(회의록 제외). 기록해 서버에는 잇지 않는다(3차).
  · 글 내용은 서버 로그에 남기지 않는다.

DB 표(cover_letters · interview_question_sets · 동의)는 s1(data-developer)이 models.py 에 만든다.
models 에 아직 없으면 여기서 같은 이름·같은 칸으로 만들어 쓰고, 있으면 models 것을 쓴다(아래 '표').
"""

import json
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Dict, List, Optional
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import cover_letter_ai as cai
from . import interview_export, llm, models, ratelimit, resume_categories, resume_export
from . import resume_templates as rt
from .auth import bearer, current_member, log_access
from .common import company_of, school_open
from .content import KIND_FIELDS, KIND_LABEL
from .database import Base, get_db
from .models import JobMark, Member, Record, School
from .routes_student import _record_out

router = APIRouter(prefix="/api/s", tags=["cover-letters"])

PICKS_PER_ITEM = 5
ITEM_LIMIT = 5000                 # 자소서 한 항목 최대 글자 수(저장)
AI_LIMIT = (30, 3600)             # 한 학생 AI 요청: 1시간 30번
INTERVIEW_LIMIT = (10, 86400)     # 면접 질문 만들기: 하루 10번
MOTIVE_MAX_RECORDS = 12
MOTIVE_MAX_CHARS = 700
LOCK_STALE_SEC = 150

# ══════════════════════════════════════════════════════════
# 표
# ══════════════════════════════════════════════════════════
CoverLetter = getattr(models, "CoverLetter", None)
if CoverLetter is None:
    class CoverLetter(Base):  # noqa: D101 — s1 의 models.CoverLetter 가 들어오면 그쪽을 쓴다
        __tablename__ = "cover_letters"
        id = Column(Integer, primary_key=True)
        member_id = Column(Integer, ForeignKey("members.id"), nullable=False, index=True)
        title = Column(String(120), default="")
        content = Column(Text, default="{}")
        job_category = Column(String(40), default="")
        question_answers = Column(Text, default="{}")
        picked_records = Column(Text, default="{}")
        created_at = Column(DateTime, default=datetime.utcnow)
        updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

InterviewQuestionSet = getattr(models, "InterviewQuestionSet", None)
if InterviewQuestionSet is None:
    class InterviewQuestionSet(Base):  # noqa: D101
        __tablename__ = "interview_question_sets"
        id = Column(Integer, primary_key=True)
        member_id = Column(Integer, ForeignKey("members.id"), nullable=False, index=True)
        cover_letter_id = Column(Integer, ForeignKey("cover_letters.id"), nullable=False, index=True)
        letter_title = Column(String(120), default="")
        letter_hash = Column(String(64), default="")
        questions_json = Column(Text, default="[]")
        model_name = Column(String(80), default="")
        created_at = Column(DateTime, default=datetime.utcnow, index=True)

# 자기소개서 AI 동의: 동의 표 models.CoverAiConsent(DB 협의)가 있으면 그 표를 직접 읽고 쓴다(policy_date 도 저장).
# 표가 없을 때만 Member 의 실제 DB 칸(cover_ai_ok/resume_ai_ok)을 쓴다. Member 의 같은 이름 속성(property)은
# 칸이 아니므로 건드리지 않는다(cover_ai_ok_at 등은 setter 가 없어 setattr 하면 500 이 났다).
CoverAiConsent = getattr(models, "CoverAiConsent", None)


def _is_column(name: str) -> bool:
    try:
        return name in Member.__table__.columns
    except Exception:  # noqa: BLE001
        return False


_CONSENT_COL = None if CoverAiConsent is not None else next(
    (c for c in ("cover_ai_ok", "resume_ai_ok") if _is_column(c)), None)
if _CONSENT_COL is None and CoverAiConsent is None:
    class CoverAiConsent(Base):  # noqa: D101
        __tablename__ = "cover_ai_consents"
        id = Column(Integer, primary_key=True)
        member_id = Column(Integer, ForeignKey("members.id"), unique=True, nullable=False, index=True)
        agreed = Column(Boolean, default=False)
        policy_date = Column(String(20), default="")
        agreed_at = Column(DateTime, nullable=True)
        revoked_at = Column(DateTime, nullable=True)
        updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


def ai_consented(db: Session, m: Member) -> bool:
    """매 요청 DB 값을 그대로 읽는다(캐시 없음)."""
    if _CONSENT_COL:
        return bool(getattr(m, _CONSENT_COL, False))
    row = db.query(CoverAiConsent).filter(CoverAiConsent.member_id == m.id).first()
    return bool(row and row.agreed)


def set_ai_consent(db: Session, m: Member, on: bool, policy_date: str = "") -> bool:
    """동의를 켜고 끈다. 바뀌었으면 True. commit 은 부르는 쪽이 한다."""
    before = ai_consented(db, m)
    now = datetime.utcnow()
    if _CONSENT_COL:
        setattr(m, _CONSENT_COL, on)
        if on and not before and _is_column(_CONSENT_COL + "_at"):
            setattr(m, _CONSENT_COL + "_at", now)
        return before != on
    row = db.query(CoverAiConsent).filter(CoverAiConsent.member_id == m.id).first()
    if row is None:
        if not on:
            return False
        row = CoverAiConsent(member_id=m.id)
        db.add(row)
    if on and not before:
        row.agreed_at, row.revoked_at, row.policy_date = now, None, policy_date or row.policy_date or ""
    elif not on and before:
        row.revoked_at = now
    row.agreed = on
    row.updated_at = now
    return before != on


# ══════════════════════════════════════════════════════════
# 누가 쓰는가
# ══════════════════════════════════════════════════════════
def _coded(status: int, detail, code: str, headers: Optional[dict] = None) -> HTTPException:
    h = dict(headers or {})
    h["X-Error-Code"] = code
    return HTTPException(status_code=status, detail=detail, headers=h)


def student_any(creds=Depends(bearer), db: Session = Depends(get_db)) -> Member:
    """학생이면 된다(학교 이용 기간은 보지 않음)."""
    try:
        m = current_member(creds, db)
    except HTTPException as e:
        raise _coded(e.status_code, e.detail, "auth_expired" if e.status_code == 401 else "not_student", e.headers)
    if m.role != "student":
        raise _coded(403, "학생만 쓸 수 있는 기능이에요.", "not_student")
    return m


def student_open(m: Member = Depends(student_any), db: Session = Depends(get_db)) -> Member:
    """학생 + 학교 코드를 넣었고 학교 이용 기간 안."""
    s = db.get(School, m.school_id) if m.school_id else None
    if not s:
        raise _coded(403, "학교 코드를 먼저 넣어 주세요.", "school_required")
    if not school_open(s):
        raise _coded(403, "학교 이용 기간이 끝났어요. 담당 선생님께 문의해 주세요.", "school_closed")
    return m


def _need_ai(db: Session, m: Member) -> None:
    if not ai_consented(db, m):
        raise _coded(403, "자기소개서 AI 쓰기에 동의해야 쓸 수 있어요. 내 정보에서 동의를 켜 주세요.",
                     "ai_consent_required")
    if not llm.available():
        raise HTTPException(status_code=503, detail=llm._USER_MESSAGE["no_key"])


def _hit_ai(db: Session, m: Member, bucket: str = "cover_ai", limit=AI_LIMIT) -> None:
    ratelimit.hit(db, bucket, str(m.id), *limit, detail="AI 요청이 너무 많아요. 잠시 뒤에 다시 시도해 주세요.")


def _person(db: Session, m: Member) -> SimpleNamespace:
    """AI 로 보내기 전에 가릴 이름들(이름·이메일·반·학교·회사)."""
    s = db.get(School, m.school_id) if m.school_id else None
    return SimpleNamespace(name=m.name or "", email=m.email or "", class_name=m.class_name or "",
                           school_name=s.name if s else "", department="", company=company_of(m))


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat(timespec="seconds") + "Z" if dt else None


# ══════════════════════════════════════════════════════════
# 기록(재료)
# ══════════════════════════════════════════════════════════
def _load_json(raw, default):
    try:
        v = json.loads(raw) if raw else default
    except (TypeError, ValueError):
        return default
    return v if isinstance(v, type(default)) else default


def _content(r: Record) -> dict:
    return {k: v for k, v in _load_json(r.content, {}).items() if isinstance(v, str)}


def _title(r: Record, content: dict) -> str:
    first = next((content.get(k) for k, *_ in KIND_FIELDS.get(r.kind, []) if content.get(k)), "")
    return (first or "").split("\n")[0][:40]


def _passages(r: Record, content: dict) -> List[dict]:
    return [{"field_key": k, "field_label": lb, "text": content[k].strip()}
            for k, lb, *_ in KIND_FIELDS.get(r.kind, []) if (content.get(k) or "").strip()]


def _my_material_rows(db: Session, m: Member) -> List[Record]:
    return (db.query(Record).filter(Record.member_id == m.id, Record.kind.in_(rt.MATERIAL_KINDS))
            .order_by(Record.entry_date.desc(), Record.id.desc()).all())


def _my_material(db: Session, m: Member, rid) -> Record:
    try:
        rid = int(rid)
    except (TypeError, ValueError):
        raise HTTPException(status_code=404, detail="기록을 찾지 못했어요.")
    r = db.get(Record, rid)
    if not r or r.member_id != m.id or r.kind not in rt.MATERIAL_KINDS:
        raise HTTPException(status_code=404, detail="기록을 찾지 못했어요.")
    return r


def _experiences(db: Session, m: Member, ids: List[int]) -> List[dict]:
    """고른 기록을 AI 에 넘길 경험으로. 남의 것·회의록이 섞이면 404."""
    out = []
    for rid in ids[:PICKS_PER_ITEM]:
        r = _my_material(db, m, rid)
        content = _content(r)
        cats = resume_categories.load(r.resume_categories)
        out.append({"journal_id": r.id, "entry_date": r.entry_date.isoformat(),
                    "kind": KIND_LABEL.get(r.kind, r.kind), "title": _title(r, content),
                    "categories": [rt.RESUME_TEMPLATES[k] for k in cats if k in rt.RESUME_TEMPLATES],
                    "content": cai.record_text(r.kind, content)})
    return out


def _int_list(raw, label: str = "경험") -> List[int]:
    if not isinstance(raw, list):
        raise HTTPException(status_code=400, detail=f"{label} 번호가 올바르지 않아요.")
    try:
        out = []
        for i in raw:
            i = int(i)
            if i not in out:
                out.append(i)
        return out
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail=f"{label} 번호가 올바르지 않아요.")


# ══════════════════════════════════════════════════════════
# 입력 정리
# ══════════════════════════════════════════════════════════
class CoverLetterIn(BaseModel):
    title: str = Field(default="", max_length=120)
    content: dict = Field(default_factory=dict)
    job_category: Optional[str] = Field(default=None, max_length=40)
    question_answers: Optional[dict] = None
    picked_records: Optional[dict] = None


class ReviewIn(BaseModel):
    fields: dict = Field(default_factory=dict)
    limit: int = Field(default=1000, ge=100, le=5000)


def _clean_content(value: dict) -> str:
    out = {}
    for key, label in rt.ALL_TEMPLATES.items():
        v = value.get(key)
        if not isinstance(v, str):
            continue
        if len(v) > ITEM_LIMIT:
            raise HTTPException(status_code=400, detail=f"'{label}' 항목은 {ITEM_LIMIT}자 이하로 써 주세요.")
        out[key] = v
    return json.dumps(out, ensure_ascii=False)


def _clean_job(value) -> Optional[str]:
    """None 이면 바꾸지 않음. 빈 값은 '고르지 않음'. 모르는 값은 거절."""
    if value is None:
        return None
    v = str(value).strip()
    if v and v not in rt.JOB_LABEL:
        raise HTTPException(status_code=400, detail="알 수 없는 직업군이에요.")
    return v


def _clean_question_answers(value) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise HTTPException(status_code=400, detail="질문·답변 형식이 올바르지 않아요.")
    keep = {k: v for k, v in value.items() if k in rt.LOOSE_TOPICS and isinstance(v, dict)}
    raw = json.dumps(keep, ensure_ascii=False)
    if len(raw) > 60000:
        raise HTTPException(status_code=400, detail="답변이 너무 길어요. 60000자 이하로 줄여 주세요.")
    return raw


def _clean_picks(db: Session, m: Member, value) -> Optional[str]:
    """{항목키: [records.id]} — 경험 항목(지원동기·입사 후 목표 제외)만, 본인 업무일지·자기개발일지만, 항목마다 5개까지.
    None 이면 바꾸지 않는다. 남의 기록·회의록이 섞이면 400."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise HTTPException(status_code=400, detail="고른 기록 형식이 올바르지 않아요.")
    mine = {rid for (rid,) in db.query(Record.id).filter(Record.member_id == m.id,
                                                         Record.kind.in_(rt.MATERIAL_KINDS)).all()}
    out = {}
    for key, ids in value.items():
        if key not in rt.ALL_TEMPLATES or key in rt.LOOSE_TOPICS or not isinstance(ids, list):
            continue
        seen = []
        for i in ids:
            try:
                i = int(i)
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail="고른 기록 번호가 올바르지 않아요.")
            if i not in mine:
                raise HTTPException(status_code=400, detail="내 업무일지·자기개발일지만 고를 수 있어요.")
            if i not in seen:
                seen.append(i)
        if len(seen) > PICKS_PER_ITEM:
            raise HTTPException(status_code=400, detail=f"항목마다 기록은 {PICKS_PER_ITEM}개까지 고를 수 있어요.")
        if seen:
            out[key] = seen
    return json.dumps(out)


def _picks_out(db: Session, m: Member, raw) -> Dict[str, List[int]]:
    """지운 기록 번호는 건너뛴다."""
    data = _load_json(raw, {})
    alive = {rid for (rid,) in db.query(Record.id).filter(Record.member_id == m.id).all()}
    out = {}
    for k, ids in data.items():
        if isinstance(ids, list):
            keep = [i for i in ids if isinstance(i, int) and i in alive]
            if keep:
                out[k] = keep
    return out


def cover_letter_out(db: Session, m: Member, r) -> dict:
    return {"id": r.id, "title": r.title or "", "content": _load_json(r.content, {}),
            "job_category": r.job_category or "", "job_label": rt.JOB_LABEL.get(r.job_category or "", ""),
            "question_answers": _load_json(r.question_answers, {}),
            "picked_records": _picks_out(db, m, r.picked_records),
            "created_at": _iso(r.created_at), "updated_at": _iso(r.updated_at)}


def _own_letter(db: Session, m: Member, letter_id: int):
    r = db.get(CoverLetter, letter_id)
    if not r or r.member_id != m.id:
        raise HTTPException(status_code=404, detail="자기소개서를 찾지 못했어요.")
    return r


def _own_set(db: Session, m: Member, set_id: int):
    s = db.get(InterviewQuestionSet, set_id)
    if not s or s.member_id != m.id:
        raise HTTPException(status_code=404, detail="면접 질문을 찾지 못했어요.")
    return s


def _pdf_available() -> bool:
    try:
        import reportlab  # noqa: F401
    except ImportError:
        return False
    return bool(resume_export.find_font())


def _disposition(ascii_name: str, stem: str, ext: str) -> str:
    return f"attachment; filename=\"{ascii_name}.{ext}\"; filename*=UTF-8''{quote(stem)}.{ext}"


# ══════════════════════════════════════════════════════════
# 정보·재료(고정 경로를 {letter_id} 보다 먼저 둔다)
# ══════════════════════════════════════════════════════════
@router.get("/cover-letters/meta")
def meta(db: Session = Depends(get_db), m: Member = Depends(student_any)):
    s = db.get(School, m.school_id) if m.school_id else None
    return {
        "resume_templates": rt.templates_meta(), "legacy_templates": rt.legacy_meta(),
        "job_categories": rt.jobs_meta(), "resume_categories": resume_categories.meta(),
        "kinds": [{"key": k, "label": KIND_LABEL[k]} for k in rt.MATERIAL_KINDS],
        "interview": {"min_chars": cai.INTERVIEW_MIN_CHARS, "total": cai.INTERVIEW_TOTAL,
                      "categories": cai.interview_categories_meta()},
        "pdf_available": _pdf_available(), "school_open": school_open(s),
        "ai": {"available": llm.available(), "consented": ai_consented(db, m)},
    }


@router.get("/cover-letters/materials")
def materials(topic: Optional[str] = Query(None), job: str = Query(""),
              db: Session = Depends(get_db), m: Member = Depends(student_open)):
    """그동안 쓴 업무일지·자기개발일지를 자소서 항목별로 모아 준다(새 문장을 짓지 않는다)."""
    rows = _my_material_rows(db, m)
    if topic:
        journals, passage_count, tagged = [], 0, []
        for r in rows:
            content = _content(r)
            ps = _passages(r, content)
            passage_count += len(ps)
            journals.append({"id": r.id, "kind": r.kind, "title": _title(r, content),
                             "entry_date": r.entry_date.isoformat(), "passages": ps})
            if topic in resume_categories.load(r.resume_categories):
                tagged.append(r.id)
        job_key = job if job in rt.JOB_LABEL else ""
        matches = rt.rank_topic_records(journals, topic, tagged, job_key)
        return {"journal_count": len(rows), "passage_count": passage_count,
                "topics": [{"key": topic, "label": rt.ALL_TEMPLATES.get(topic, topic),
                            "loose": topic in rt.LOOSE_TOPICS, "count": len(matches),
                            "tagged_count": len(tagged), "matches": matches}],
                "job_label": rt.JOB_LABEL.get(job_key, ""), "analyzed_at": _iso(datetime.utcnow())}
    entries = []
    for r in rows:
        for p in _passages(r, _content(r)):
            entries.append({"id": r.id, "kind": r.kind, "entry_date": r.entry_date.isoformat(), **p})
    return {"journal_count": len(rows), "passage_count": len(entries),
            "topics": rt.match_resume_topics(entries), "analyzed_at": _iso(datetime.utcnow())}


@router.get("/cover-letters/records/{record_id}")
def record_one(record_id: int, db: Session = Depends(get_db), m: Member = Depends(student_any)):
    return _record_out(_my_material(db, m, record_id))


@router.post("/cover-letters/records/{record_id}/analyze")
def record_analyze(record_id: int, db: Session = Depends(get_db), m: Member = Depends(student_open)):
    """'AI로 요약하기'. 결과는 저장하지 않는다(cached 는 늘 false)."""
    r = _my_material(db, m, record_id)
    _need_ai(db, m)
    _hit_ai(db, m)
    result = cai.analyze_record(r.kind, _content(r), _person(db, m), cai.Budget())
    return {"status": "done", "cached": False, "result": result}


@router.post("/cover-letters/review")
def review(payload: ReviewIn, m: Member = Depends(student_open)):
    """규칙 기반 점검(AI 아님, 동의 필요 없음)."""
    return {"results": cai.review_many(payload.fields, payload.limit)}


@router.post("/cover-letters/polish")
def polish(payload: dict = Body(...), m: Member = Depends(student_open)):
    """규칙 기반 말투 다듬기(AI 아님)."""
    text = str(payload.get("text") or "")
    if len(text) > 20000:
        raise HTTPException(status_code=400, detail="글이 너무 길어요. 20000자 이하로 줄여 주세요.")
    return cai.polish_resume_text(text)


def _clean_answers(raw) -> List[dict]:
    out = []
    for it in (raw or [])[:8] if isinstance(raw, list) else []:
        if not isinstance(it, dict):
            continue
        q = str(it.get("question") or "").strip()[:300]
        a = str(it.get("answer") or "").strip()[:1500]
        if q and a:
            out.append({"question": q, "answer": a})
    return out


@router.post("/cover-letters/generate")
def generate(payload: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(student_open)):
    """고른 경험(+질문에 답한 말)으로 자소서 초안을 만든다."""
    _need_ai(db, m)
    question = str(payload.get("question") or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="자소서 항목을 골라 주세요.")
    ids = _int_list(payload.get("journal_ids") or [])
    answers = _clean_answers(payload.get("answers"))
    if not ids and not answers:
        raise HTTPException(status_code=400, detail="쓸 경험을 골라 주세요.")
    if len(ids) > PICKS_PER_ITEM:
        raise HTTPException(status_code=400, detail=f"경험은 {PICKS_PER_ITEM}개까지 고를 수 있어요.")
    try:
        limit = int(payload.get("character_limit") or cai.DEFAULT_LIMIT)
    except (TypeError, ValueError):
        limit = cai.DEFAULT_LIMIT
    limit = min(max(limit, 200), 3000)
    job_key = _clean_job(payload.get("job_category")) or ""
    exps = _experiences(db, m, ids)
    for a in answers:
        exps.append({"type": "student_answer", "question": a["question"], "content": a["answer"]})
    _hit_ai(db, m)
    result = cai.generate_essay(question, exps, _person(db, m), cai.Budget(), limit=limit,
                                job=rt.JOB_LABEL.get(job_key, ""))
    if result.get("ok"):
        result["used_records"] = [{"journal_id": x["journal_id"], "entry_date": x.get("entry_date", ""),
                                   "kind": x.get("kind", ""), "title": x.get("title", "")}
                                  for x in exps if x.get("journal_id")]
    return {"status": "done", "result": result}


def _motive_records(db: Session, m: Member, topic: str, job_key: str) -> List[dict]:
    """질문 재료: 본인 기록 가운데 진로·직업군 단서가 많은 것부터 12개, 한 편 700자까지(학년 거르기 없음)."""
    kw = rt.RESUME_KEYWORDS.get("job_motive", []) + rt.RESUME_KEYWORDS.get(topic, []) + rt.JOB_KEYWORDS.get(job_key, [])
    scored = []
    for r in _my_material_rows(db, m):
        content = _content(r)
        text = cai.record_text(r.kind, content)
        if not text.strip():
            continue
        score, _ = rt.score_text(text, kw)
        if "job_motive" in resume_categories.load(r.resume_categories):
            score += 5
        scored.append((score, r.entry_date.isoformat(), r, text, content))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [{"record_id": r.id, "entry_date": d, "kind_label": KIND_LABEL.get(r.kind, r.kind),
             "title": _title(r, content), "content": text[:MOTIVE_MAX_CHARS]}
            for _s, d, r, text, content in scored[:MOTIVE_MAX_RECORDS]]


@router.post("/cover-letters/motive-questions")
def motive_questions(payload: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(student_open)):
    """지원동기·입사 후 목표를 쓰기 전에 답할 질문을 만든다."""
    _need_ai(db, m)
    topic = str(payload.get("topic") or "")
    if topic not in cai.MOTIVE_TOPICS:
        raise HTTPException(status_code=400, detail="지원동기나 입사 후 목표에서만 쓸 수 있어요.")
    job_key = _clean_job(payload.get("job_category")) or ""
    records = _motive_records(db, m, topic, job_key)
    if not records:
        raise HTTPException(status_code=400, detail="아직 쓴 업무일지·자기개발일지가 없어요. 기록을 먼저 남겨 주세요.")
    _hit_ai(db, m)
    result = cai.generate_motive_questions(topic, records, _person(db, m), cai.Budget(),
                                           job=rt.JOB_LABEL.get(job_key, ""))
    return {"status": "done", "record_count": len(records), "result": result}


@router.post("/cover-letters/verify")
def verify(payload: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(student_open)):
    """이미 쓴 글에 기록에 없는 내용이 있는지 확인한다."""
    _need_ai(db, m)
    draft = str(payload.get("draft") or "").strip()
    if not draft:
        raise HTTPException(status_code=400, detail="확인할 글이 없어요.")
    ids = _int_list(payload.get("journal_ids") or [])
    if not ids:
        raise HTTPException(status_code=400, detail="근거가 될 경험을 골라 주세요.")
    if len(ids) > PICKS_PER_ITEM:
        raise HTTPException(status_code=400, detail=f"경험은 {PICKS_PER_ITEM}개까지 고를 수 있어요.")
    exps = _experiences(db, m, ids)
    _hit_ai(db, m)
    return {"status": "done", "result": cai.verify_essay(draft, exps, _person(db, m), cai.Budget())}


# ══════════════════════════════════════════════════════════
# 자기소개서
# ══════════════════════════════════════════════════════════
@router.get("/cover-letters")
def list_letters(db: Session = Depends(get_db), m: Member = Depends(student_any)):
    rows = (db.query(CoverLetter).filter(CoverLetter.member_id == m.id)
            .order_by(CoverLetter.updated_at.desc(), CoverLetter.id.desc()).all())
    return [{"id": r.id, "title": r.title or "", "updated_at": _iso(r.updated_at),
             "job_label": rt.JOB_LABEL.get(r.job_category or "", "")} for r in rows]


@router.post("/cover-letters")
def create_letter(payload: CoverLetterIn, db: Session = Depends(get_db), m: Member = Depends(student_open)):
    r = CoverLetter(member_id=m.id, title=(payload.title.strip() or "제목 없음")[:120],
                    content=_clean_content(payload.content),
                    job_category=_clean_job(payload.job_category) or "",
                    question_answers=_clean_question_answers(payload.question_answers) or "{}",
                    picked_records=_clean_picks(db, m, payload.picked_records) or "{}")
    now = datetime.utcnow()
    r.created_at = r.updated_at = now
    db.add(r)
    db.commit()
    db.refresh(r)
    return {"id": r.id}


@router.get("/cover-letters/{letter_id}")
def get_letter(letter_id: int, db: Session = Depends(get_db), m: Member = Depends(student_any)):
    return cover_letter_out(db, m, _own_letter(db, m, letter_id))


@router.put("/cover-letters/{letter_id}")
def update_letter(letter_id: int, payload: CoverLetterIn, db: Session = Depends(get_db),
                  m: Member = Depends(student_open)):
    r = _own_letter(db, m, letter_id)
    r.title = (payload.title.strip() or "제목 없음")[:120]
    r.content = _clean_content(payload.content)
    job = _clean_job(payload.job_category)
    if job is not None:
        r.job_category = job
    qa = _clean_question_answers(payload.question_answers)
    if qa is not None:
        r.question_answers = qa
    picks = _clean_picks(db, m, payload.picked_records)
    if picks is not None:
        r.picked_records = picks
    r.updated_at = datetime.utcnow()
    db.commit()
    return {"ok": True}


@router.delete("/cover-letters/{letter_id}")
def delete_letter(letter_id: int, db: Session = Depends(get_db), m: Member = Depends(student_any)):
    """이 글로 만든 면접 질문도 함께 지운다(기간이 끝나도 본인 정보는 지울 수 있다)."""
    r = _own_letter(db, m, letter_id)
    db.query(InterviewQuestionSet).filter(InterviewQuestionSet.cover_letter_id == r.id,
                                          InterviewQuestionSet.member_id == m.id).delete(synchronize_session=False)
    db.delete(r)
    db.commit()
    return {"ok": True}


@router.get("/cover-letters/{letter_id}/download")
def download_letter(letter_id: int, request: Request, fmt: str = Query("pdf"),
                    db: Session = Depends(get_db), m: Member = Depends(student_any)):
    """양식이 갖춰진 파일(pdf·hwpx·docx·txt)로 내려준다."""
    if fmt not in resume_export.FORMATS:
        raise HTTPException(status_code=400, detail="지원하지 않는 형식이에요.")
    r = _own_letter(db, m, letter_id)
    content = _load_json(r.content, {})
    items = [(label, content[key]) for key, label in rt.ALL_TEMPLATES.items()
             if isinstance(content.get(key), str) and content[key].strip()]
    if not items:
        raise HTTPException(status_code=400, detail="내용이 있는 항목이 없어요. 먼저 쓰고 저장해 주세요.")
    media, ext, builder = resume_export.FORMATS[fmt]
    title = (r.title or "").strip() or "자기소개서"
    try:
        data = builder(m.name or "", title, items)
    except (RuntimeError, ImportError):
        raise HTTPException(status_code=503, detail="서버에 한글 글꼴이 없어 PDF 를 만들 수 없어요. "
                                                    "한글(HWPX)·워드·텍스트 형식으로 받아 주세요.")
    except Exception as exc:
        print(f"[자소서 내보내기] {fmt} 실패: {type(exc).__name__}", flush=True)
        raise HTTPException(status_code=500, detail="파일을 만들지 못했어요. 잠시 뒤에 다시 시도해 주세요.")
    stem = resume_export.safe_filename(f"{title}_{m.name}" if m.name else title)
    log_access(db, m, "cover_letter.download", f"cover_letter:{r.id}:{fmt}", request)
    return Response(content=data, media_type=media, headers={"Content-Disposition": _disposition("resume", stem, ext)})


# ══════════════════════════════════════════════════════════
# 예상 면접 질문
# ══════════════════════════════════════════════════════════
def interview_set_out(s, current_hash: str = "") -> dict:
    qs = _load_json(s.questions_json, [])
    return {"id": s.id, "cover_letter_id": s.cover_letter_id, "letter_title": s.letter_title or "",
            "created_at": _iso(s.created_at), "count": len(qs), "questions": qs,
            "letter_changed": bool(current_hash) and current_hash != (s.letter_hash or "")}


def _lock(db: Session, letter_id: int) -> str:
    """같은 글로 면접 질문 만들기가 겹치지 않게(서버 워커가 여럿이어도 job_marks 한 줄로 막는다)."""
    key = f"lock:cover_iq:{letter_id}"
    db.query(JobMark).filter(JobMark.key == key,
                             JobMark.created_at < datetime.utcnow() - timedelta(seconds=LOCK_STALE_SEC)
                             ).delete(synchronize_session=False)
    db.add(JobMark(key=key, created_at=datetime.utcnow()))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="이 자기소개서로 면접 질문을 만들고 있어요. 잠시만 기다려 주세요.")
    return key


def _unlock(db: Session, key: str) -> None:
    try:
        db.rollback()
        db.query(JobMark).filter(JobMark.key == key).delete(synchronize_session=False)
        db.commit()
    except Exception:
        db.rollback()


@router.post("/cover-letters/{letter_id}/interview-questions")
def make_interview_questions(letter_id: int, db: Session = Depends(get_db), m: Member = Depends(student_open)):
    """저장된 자소서로 예상 면접 질문 30개를 만든다. 성공했을 때만 한 묶음을 저장한다."""
    r = _own_letter(db, m, letter_id)
    content = _load_json(r.content, {})
    chars = cai.interview_letter_chars(content)
    if chars < cai.INTERVIEW_MIN_CHARS:
        raise HTTPException(status_code=400, detail=(
            f"자기소개서를 조금 더 써 주세요. 항목을 모두 합쳐 {cai.INTERVIEW_MIN_CHARS}자 이상이어야 "
            f"면접 질문을 만들 수 있어요(지금 {chars}자). 쓴 글은 먼저 저장해 주세요."))
    _need_ai(db, m)
    key = _lock(db, r.id)
    try:
        _hit_ai(db, m, "cover_iq", INTERVIEW_LIMIT)
        person = _person(db, m)
        result = cai.generate_interview_questions(cai.interview_letter_items(content), person, cai.Budget(),
                                                  job=rt.JOB_LABEL.get(r.job_category or "", ""))
        if not result.get("ok"):
            if result.get("error_type") == "leak":
                raise HTTPException(status_code=400, detail=result["error"])
            raise HTTPException(status_code=502, detail=llm._USER_MESSAGE.get(result.get("error_type"))
                                or llm._USER_MESSAGE["empty"])
        s = InterviewQuestionSet(member_id=m.id, cover_letter_id=r.id, letter_title=(r.title or "")[:120],
                                 letter_hash=cai.interview_letter_hash(content),
                                 questions_json=json.dumps(result["questions"], ensure_ascii=False),
                                 model_name=str(result.get("model") or "")[:80], created_at=datetime.utcnow())
        db.add(s)
        db.commit()
        db.refresh(s)
        return {"status": "done", "set": interview_set_out(s, cai.interview_letter_hash(content))}
    finally:
        _unlock(db, key)


@router.get("/cover-letters/{letter_id}/interview-questions")
def list_interview_questions(letter_id: int, db: Session = Depends(get_db), m: Member = Depends(student_any)):
    r = _own_letter(db, m, letter_id)
    content = _load_json(r.content, {})
    now_hash = cai.interview_letter_hash(content)
    rows = (db.query(InterviewQuestionSet)
            .filter(InterviewQuestionSet.cover_letter_id == r.id, InterviewQuestionSet.member_id == m.id)
            .order_by(InterviewQuestionSet.created_at.desc(), InterviewQuestionSet.id.desc()).all())
    return {"letter_chars": cai.interview_letter_chars(content), "min_chars": cai.INTERVIEW_MIN_CHARS,
            "total": cai.INTERVIEW_TOTAL, "categories": cai.interview_categories_meta(),
            "sets": [interview_set_out(s, now_hash) for s in rows]}


@router.get("/interview-questions/{set_id}/download")
def download_interview_questions(set_id: int, request: Request, fmt: str = Query("pdf"),
                                 db: Session = Depends(get_db), m: Member = Depends(student_any)):
    if fmt not in interview_export.FORMATS:
        raise HTTPException(status_code=400, detail="지원하지 않는 형식이에요.")
    s = _own_set(db, m, set_id)
    out = interview_set_out(s)
    media, ext = interview_export.FORMATS[fmt]
    cats = {k: v[0] for k, v in cai.INTERVIEW_CATEGORIES.items()}
    try:
        data = interview_export.BUILDERS[fmt](m.name or "", out["letter_title"], s.created_at, out["questions"], cats)
    except (RuntimeError, ImportError):
        raise HTTPException(status_code=503, detail="서버에 한글 글꼴이 없어 PDF 를 만들 수 없어요. 워드 형식으로 받아 주세요.")
    except Exception as exc:
        print(f"[면접 질문 내보내기] {fmt} 실패: {type(exc).__name__}", flush=True)
        raise HTTPException(status_code=500, detail="파일을 만들지 못했어요. 잠시 뒤에 다시 시도해 주세요.")
    stem = resume_export.safe_filename(f"면접질문_{out['letter_title']}_{m.name}" if m.name
                                       else f"면접질문_{out['letter_title']}")
    log_access(db, m, "interview_questions.download", f"interview_question_set:{s.id}:{fmt}", request)
    return Response(content=data, media_type=media,
                    headers={"Content-Disposition": _disposition("interview", stem, ext)})


@router.delete("/interview-questions/{set_id}")
def delete_interview_questions(set_id: int, db: Session = Depends(get_db), m: Member = Depends(student_any)):
    db.delete(_own_set(db, m, set_id))
    db.commit()
    return {"ok": True}
