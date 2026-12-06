"""이력관리(2026-12-06): 학생 이력서·이직용 자기소개서(13문항)·AI 초안·일지 불러오기, 담당 선생님 열람·코멘트.

경로 모양은 출근해 웹(frontend-chulgeun src/pages/Resume.jsx·Teacher.jsx, s3)이 부르는 그대로다.
  학생   /api/s/resume, /api/s/resume/meta, /api/s/resume/share, /api/s/resume/ai-consent,
         /api/s/resume/sources/{chulgeun|diary}, /api/s/resume/cover-letters[/{id}[/ai-draft]]
  선생님 /api/t/resumes, /api/t/resumes/{학생 id}, /api/t/resumes/{학생 id}/comments[/{cid}]

지키는 것(대표 결정 2026-12-06):
  · 자유 문항·사진 칸·내려받기 없음. 문항은 resume_questions.py 13개만.
  · AI 초안은 llm.py 로만, 지금 서버 AI 설정 그대로, 학생당 하루(한국 시간) 10번, 이력관리 전용 동의(resume_ai_consents).
    AI·기록해가 실패해도 이력서·자소서 저장은 늘 된다. 로그에 글 내용을 남기지 않는다(이 파일은 print 하지 않는다).
  · 선생님은 학생이 '선생님께 보이기'를 켠 것(shared_at)만, 같은 학교 담당 선생님이 읽기 전용으로 본다.
    상담 강사(토큰 typ=c)는 require_teacher 에서, 다른 학교 선생님은 404 로 막힌다.
  · 코멘트는 선생님 1명당 이력서 전체 1개·자소서 전체 1개·자소서 문항마다 1개. 알림(문자·메일)을 보내지 않는다.
    코멘트가 있어도 학생은 글을 고칠 수 있다.
  · 기록해 일지는 저장하지 않고 부를 때마다 diary_link 로 읽는다.
"""

import json
import re
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import crypto, diary_link, llm, privacy, ratelimit, resume_categories, resume_questions
from .auth import log_access, require_student, require_teacher
from .board import _school_names
from .common import (all_company_names, ensure_school_open, fmt_phone, iso_kst, need_text, norm_phone, now_kst,
                     phone_of, to_kst)
from .content import KIND_FIELDS, KIND_LABEL
from .database import get_db
from .models import ResumeCoverLetter, Member, RateEvent, Record, Resume, ResumeAiConsent, ResumeComment, School

student_router = APIRouter(prefix="/api/s", tags=["resume"])
teacher_router = APIRouter(prefix="/api/t", tags=["resume"])

# ── 한도 ──────────────────────────────────────────────────
AI_PER_DAY = 10                 # 대표 확인 2026-12-06 "학생당 하루 10번"
AI_BUCKET = "resume_ai"
COVER_LETTERS_MAX = 20
COMMENT_MAX = 1000
PICK_MAX = 5                    # 출근해·기록해 각각
MEMO_MAX = 500
TITLE_MAX = 60
SOURCE_LIMIT_MAX = 100
DRAFT_MAX_TOKENS = 1500

# 이력서 항목. 목록 칸: (키, 이름, 최대 줄, [(칸, 이름, 종류, 최대 글자)]) — 종류 t 글, ym 연월, ym_end 끝 연월(빈 값=지금까지),
# s 고르기. 화면(Resume.jsx RESUME_LISTS)과 같은 키.
EDU_STATUS = ("재학", "졸업예정", "졸업")
LISTS = [
    ("educations", "학력", 10, [("school", "학교", "t", 60), ("major", "학과", "t", 60), ("start", "입학", "ym", 0),
                               ("end", "졸업", "ym_end", 0), ("status", "상태", "s", 0)]),
    ("careers", "경력", 20, [("company", "회사", "t", 60), ("role", "맡은 일·직무", "t", 60), ("start", "시작", "ym", 0),
                            ("end", "끝", "ym_end", 0), ("duties", "한 일", "t", 1000)]),
    ("certificates", "자격증", 30, [("name", "자격증 이름", "t", 60), ("issuer", "발급 기관", "t", 60),
                                  ("acquired", "딴 달", "ym", 0)]),
    ("activities", "수상·활동", 20, [("title", "수상·활동 이름", "t", 60), ("org", "주관·기관", "t", 60),
                                   ("start", "시작", "ym", 0), ("end", "끝", "ym_end", 0), ("detail", "내용", "t", 1000)]),
]
# 한 줄 글 칸: (키, 이름, 최대 글자)
SINGLES = [("name", "이름", 60), ("email", "이메일", 120), ("headline", "한 줄 소개", 100), ("intro", "간단한 자기소개", 1000)]
SKILLS_MAX, SKILL_LEN = 30, 40
_YM = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

DIARY_NO_ID = "우동직 계정 번호가 없어 기록해 일지를 불러올 수 없어요."


def _bad(msg: str):
    raise HTTPException(status_code=400, detail=msg)


def _coded(status: int, detail: str, code: str, headers: Optional[dict] = None, **extra) -> JSONResponse:
    """오류 본문은 {detail} 이 기본이고, 회의 결정대로 code·ai_quota 같은 칸을 맨 위에 더한다.
    자기소개서 메뉴(cover_letters.py)와 같이 X-Error-Code 머리글에도 같은 code 를 싣는다."""
    h = {"X-Error-Code": code, **(headers or {})}
    return JSONResponse(status_code=status, content={"detail": detail, "code": code, **extra}, headers=h)


class CodedError(Exception):
    """함수 안쪽에서 던지는 코드 붙은 오류. main.py 가 coded_error_handler 로 {detail, code, ...} 를 돌려준다.
    code: ai_consent_required(403) ai_limit(429) ai_unavailable(503) diary_unavailable(503) not_shared(403)
          comment_exists(409) stale(409)"""

    def __init__(self, status: int, detail: str, code: str, **extra):
        super().__init__(code)
        self.status, self.detail, self.code, self.extra = status, detail, code, extra


async def coded_error_handler(_request, exc: CodedError) -> JSONResponse:
    return _coded(exc.status, exc.detail, exc.code, **exc.extra)


def _ver(dt: Optional[datetime]) -> Optional[str]:
    """덮어쓰기 막기용 updated_at(한국 시간, 마이크로초까지). 저장 요청은 이 값을 그대로 돌려보낸다."""
    k = to_kst(dt)
    return k.isoformat(timespec="microseconds") if k else None


def _check_stale(body: dict, current: Optional[datetime]) -> None:
    """요청에 updated_at 이 있으면 서버 값과 같아야 한다(처음 저장이면 null/빈 값). 다르면 409 stale.
    updated_at 칸을 아예 안 보내면 검사하지 않는다(예전 화면 호환)."""
    if "updated_at" not in body:
        return
    sent = body.get("updated_at") or None
    if sent != _ver(current):
        raise CodedError(409, "다른 곳에서 먼저 저장했어요. 새로고침해서 최신 내용을 확인한 뒤 다시 저장해 주세요.",
                         "stale", updated_at=_ver(current))


def _enc_json(v) -> str:
    return crypto.encrypt(json.dumps(v, ensure_ascii=False))


def _dec_json(raw: str) -> dict:
    if not raw:
        return {}
    try:
        v = json.loads(crypto.decrypt(raw) or "{}")
    except ValueError:
        return {}
    return v if isinstance(v, dict) else {}


def _student(m: Member = Depends(require_student), db: Session = Depends(get_db)) -> Member:
    ensure_school_open(db, m)
    return m


def _teacher(m: Member = Depends(require_teacher), db: Session = Depends(get_db)) -> Member:
    ensure_school_open(db, m)
    return m


# ── 이력서 본문 ────────────────────────────────────────────
def _ym(v, label: str, end: bool = False) -> Optional[str]:
    if v is None or (isinstance(v, str) and not v.strip()):
        return None if end else ""
    if not isinstance(v, str) or not _YM.match(v.strip()):
        _bad(f"{label}은(는) 2026-03 처럼 연도-월로 적어 주세요.")
    return v.strip()


def clean_resume(body: dict, old: dict) -> dict:
    """PUT /s/resume 값 검사. 보낸 칸만 바꾸고 안 보낸 칸(예: 화면에 없는 이름·연락처)은 그대로 둔다."""
    out = dict(old)
    for key, label, limit in SINGLES:
        if key in body:
            out[key] = need_text(body.get(key), label, limit, required=False)
    if out.get("email") and "email" in body and not _EMAIL.match(out["email"]):
        _bad("이메일을 다시 확인해 주세요.")
    if "phone" in body:
        out["phone"] = norm_phone(body.get("phone") if isinstance(body.get("phone"), str) else "")
    if "skills" in body:
        raw = body.get("skills")
        if not isinstance(raw, list):
            _bad("보유 기술을 다시 확인해 주세요.")
        skills = []
        for s in raw:
            s = need_text(s, "보유 기술", SKILL_LEN, required=False)
            if s and s not in skills:
                skills.append(s)
        if len(skills) > SKILLS_MAX:
            _bad(f"보유 기술은 {SKILLS_MAX}개까지 넣을 수 있어요.")
        out["skills"] = skills
    for key, title, max_rows, fields in LISTS:
        if key not in body:
            continue
        rows = body.get(key)
        if not isinstance(rows, list):
            _bad(f"{title}을(를) 다시 확인해 주세요.")
        if len(rows) > max_rows:
            _bad(f"{title}은(는) {max_rows}줄까지 넣을 수 있어요.")
        clean_rows = []
        for i, row in enumerate(rows, 1):
            row = row if isinstance(row, dict) else {}
            x = {}
            for f, label, kind, limit in fields:
                full = f"{title} {i}번째 줄 '{label}'"
                if kind == "t":
                    x[f] = need_text(row.get(f), full, limit, required=False)
                elif kind == "s":
                    v = row.get(f) or EDU_STATUS[0]
                    if v not in EDU_STATUS:
                        _bad(f"{full}을(를) 다시 골라 주세요.")
                    x[f] = v
                else:
                    x[f] = _ym(row.get(f), full, end=(kind == "ym_end"))
            if x.get("start") and x.get("end") and x["end"] < x["start"]:
                _bad(f"{title} {i}번째 줄의 끝이 시작보다 앞서요.")
            # 글 칸이 모두 비면 빈 줄로 보고 버린다
            if any(x[f] for f, _, kind, _ in fields if kind in ("t", "ym", "ym_end")):
                clean_rows.append(x)
        out[key] = clean_rows
    return out


def _blank_resume(m: Member) -> dict:
    """처음 열 때 이름·연락처·이메일은 계정 값으로 미리 채운다(학생이 고칠 수 있다)."""
    phone = phone_of(m)
    return {"name": m.name or "", "phone": phone, "email": m.email or "", "headline": "", "intro": "", "skills": [],
            **{k: [] for k, *_ in LISTS}}


def resume_data(m: Member, r: Optional[Resume]) -> dict:
    base = _blank_resume(m)
    if r is not None and r.content_enc:
        base.update({k: v for k, v in _dec_json(r.content_enc).items() if k in base})
    out = dict(base)
    out["phone"] = fmt_phone(out.get("phone") or "")
    out["updated_at"] = _ver(r.updated_at) if r is not None and r.content_enc else None
    return out


def _my_resume(db: Session, m: Member) -> Optional[Resume]:
    return db.query(Resume).filter(Resume.member_id == m.id).first()


def _resume_row(db: Session, m: Member) -> Resume:
    """없으면 만든다. 첫 저장이 동시에 와서 uq_resumes_member 에 걸리면 되돌린 뒤 다시 읽는다."""
    r = _my_resume(db, m)
    if r is not None:
        return r
    r = Resume(member_id=m.id, content_enc="")
    db.add(r)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        r = _my_resume(db, m)
    return r


# ── 코멘트 ────────────────────────────────────────────────
def _comment_out(c: ResumeComment, t: Optional[Member], viewer_id: Optional[int] = None) -> dict:
    return {"id": c.id, "target": c.target_type, "target_id": c.target_id if c.target_type == "cover_letter" else None,
            "question_key": c.section or None, "body": crypto.decrypt(c.body),
            "teacher_name": ((t.name if t else "") or "담당") + " 선생님",
            "author": {"name": (t.name if t else "") or "", "role": (t.role if t else "") or "teacher"},
            "created_at": iso_kst(c.created_at), "updated_at": iso_kst(c.updated_at),
            **({"mine": c.member_id == viewer_id} if viewer_id is not None else {})}


def _comments(db: Session, student_id: int, target_type: Optional[str] = None, target_id: Optional[int] = None,
              viewer_id: Optional[int] = None, allowed: Optional[set] = None) -> List[dict]:
    """지운 코멘트는 뺀다. allowed={(종류, id)} 를 주면 그 자리 것만(선생님 화면: 보이기를 켠 것만)."""
    q = (db.query(ResumeComment, Member).outerjoin(Member, Member.id == ResumeComment.member_id)
         .filter(ResumeComment.student_member_id == student_id, ResumeComment.deleted_at.is_(None)))
    if target_type:
        q = q.filter(ResumeComment.target_type == target_type)
    if target_id is not None:
        q = q.filter(ResumeComment.target_id == target_id)
    out = []
    for c, t in q.order_by(ResumeComment.id).all():
        if allowed is not None and (c.target_type, c.target_id) not in allowed:
            continue
        out.append(_comment_out(c, t, viewer_id))
    return out


def _comment_count(db: Session, target_type: str, target_id: int) -> int:
    return (db.query(ResumeComment).filter(ResumeComment.target_type == target_type, ResumeComment.target_id == target_id,
                                           ResumeComment.deleted_at.is_(None)).count())


# ── 자기소개서 ─────────────────────────────────────────────
def letter_content(L: ResumeCoverLetter) -> dict:
    d = _dec_json(L.content_enc)
    ans = d.get("answers") if isinstance(d.get("answers"), dict) else {}
    return {"target_company": d.get("target_company") if isinstance(d.get("target_company"), str) else "",
            "answers": {k: ans[k] for k in resume_questions.KEYS if isinstance(ans.get(k), str) and ans[k]}}


def letter_title(L: ResumeCoverLetter) -> str:
    return crypto.decrypt(L.title_enc) if L.title_enc else ""


def letter_summary(db: Session, L: ResumeCoverLetter) -> dict:
    c = letter_content(L)
    return {"id": L.id, "title": letter_title(L), "target_company": c["target_company"], "filled": len(c["answers"]),
            "shared": L.shared_at is not None, "updated_at": _ver(L.updated_at),
            "comment_count": _comment_count(db, "cover_letter", L.id)}


def letter_detail(db: Session, L: ResumeCoverLetter, viewer_id: Optional[int] = None, with_comments: bool = True) -> dict:
    c = letter_content(L)
    out = {"id": L.id, "title": letter_title(L), "target_company": c["target_company"], "answers": c["answers"],
           "question_set": resume_questions.QUESTION_SET, "shared": L.shared_at is not None,
           "created_at": iso_kst(L.created_at), "updated_at": _ver(L.updated_at),
           "ai_drafted_at": iso_kst(L.ai_drafted_at)}
    if with_comments:
        out["comments"] = _comments(db, L.member_id, "cover_letter", L.id, viewer_id)
    return out


def _my_letter(db: Session, m: Member, lid: int) -> ResumeCoverLetter:
    L = db.get(ResumeCoverLetter, lid)
    if not L or L.member_id != m.id:
        raise HTTPException(status_code=404, detail="자기소개서를 찾지 못했어요.")
    return L


# ── AI 횟수·동의 ───────────────────────────────────────────
def _day_start_utc() -> datetime:
    """오늘(한국 시간) 0시를 UTC 로."""
    k = now_kst()
    return datetime(k.year, k.month, k.day) - timedelta(hours=9)


def ai_used_today(db: Session, m: Member) -> int:
    return (db.query(RateEvent).filter(RateEvent.bucket == AI_BUCKET, RateEvent.key_hash == ratelimit._key(str(m.id)),
                                       RateEvent.created_at >= _day_start_utc()).count())


def _quota(used: int) -> dict:
    resets = _day_start_utc() + timedelta(days=1)
    return {"used": used, "limit": AI_PER_DAY, "remaining": max(0, AI_PER_DAY - used), "resets_at": iso_kst(resets)}


def _retry_after() -> str:
    """다음 한국 시간 0시까지 남은 초(Retry-After 머리글)."""
    left = (_day_start_utc() + timedelta(days=1)) - datetime.utcnow()
    return str(max(1, int(left.total_seconds())))


def _consent(db: Session, m: Member) -> Optional[ResumeAiConsent]:
    return db.query(ResumeAiConsent).filter(ResumeAiConsent.member_id == m.id).first()


# ── 일지(재료) ─────────────────────────────────────────────
def _record_item(r: Record) -> dict:
    try:
        content = json.loads(r.content or "{}")
    except ValueError:
        content = {}
    content = content if isinstance(content, dict) else {}
    fields = KIND_FIELDS.get(r.kind, [])
    labels = {k: lb for k, lb, *_ in fields}
    content = {k: content[k] for k, *_ in fields if isinstance(content.get(k), str) and content[k].strip()}
    first = next(iter(content.values()), "")
    return {"id": r.id, "src": "chulgeun", "kind": r.kind, "kind_label": KIND_LABEL.get(r.kind, r.kind),
            "entry_date": r.entry_date.isoformat() if r.entry_date else "", "title": first.split("\n")[0][:40],
            "content": content, "content_labels": {k: labels.get(k, k) for k in content},
            "resume_categories": resume_categories.load(r.resume_categories) if r.kind in resume_categories.KINDS else []}


def chulgeun_sources(db: Session, m: Member, category: str = "", limit: int = 30,
                     ids: Optional[List[int]] = None) -> List[dict]:
    """본인 출근해 기록만. category(자소서 항목 키)를 주면 그 항목으로 고른 업무일지·자기개발일지만."""
    q = db.query(Record).filter(Record.member_id == m.id)
    if ids is not None:
        q = q.filter(Record.id.in_(ids or [-1]))
    if category:
        if category not in resume_categories.KEYS:
            return []          # 지원동기·입사 후 목표는 고른 기록이 없다
        q = q.filter(Record.kind.in_(resume_categories.KINDS))
    out = []
    for r in q.order_by(Record.entry_date.desc(), Record.id.desc()).all():
        item = _record_item(r)
        if category and category not in item["resume_categories"]:
            continue
        out.append(item)
        if len(out) >= limit:
            break
    return out


def _source_query(category: str, limit) -> tuple:
    category = (category or "").strip()
    if category and category not in resume_questions.KEYS:
        _bad("자기소개서 문항을 다시 골라 주세요.")
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        _bad(f"limit 은 1~{SOURCE_LIMIT_MAX} 사이여야 해요.")
    if not 1 <= limit <= SOURCE_LIMIT_MAX:
        _bad(f"limit 은 1~{SOURCE_LIMIT_MAX} 사이여야 해요.")
    return category, limit


# ════════════════════════════════════════════════════════
# 학생
# ════════════════════════════════════════════════════════
@student_router.get("/resume/meta")
def meta(db: Session = Depends(get_db), m: Member = Depends(_student)):
    cs = _consent(db, m)
    used = ai_used_today(db, m)
    return {"questions": resume_questions.meta(), "ai_quota": _quota(used),
            "limits": {"ai_drafts_per_day": AI_PER_DAY, "ai_drafts_today": used,
                       "cover_letters_max": COVER_LETTERS_MAX, "answer_max": resume_questions.MAX_CHARS,
                       "picked_max": PICK_MAX, "comment_max": COMMENT_MAX},
            "ai": {"available": llm.available(), "consented": bool(cs and cs.agreed_at),
                   "consented_at": iso_kst(cs.agreed_at) if cs else None},
            "diary_link": {"available": diary_link.available()}}


def _resume_payload(db: Session, m: Member) -> dict:
    from .routes_auth import companies_out
    r = _my_resume(db, m)
    data = resume_data(m, r)
    comp = [{"name": c["name"], "start_ym": c["start_ym"], "end_ym": c["end_ym"], "current": c["current"]}
            for c in companies_out(db, m)]
    return {"resume": data, "shared": bool(r and r.shared_at), "updated_at": data["updated_at"],
            "comments": _comments(db, m.id, "resume"), "company_history": comp}


@student_router.get("/resume")
def resume_get(db: Session = Depends(get_db), m: Member = Depends(_student)):
    return _resume_payload(db, m)


@student_router.put("/resume")
def resume_put(body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(_student)):
    r = _my_resume(db, m)
    _check_stale(body, r.updated_at if r is not None and r.content_enc else None)
    old = _blank_resume(m)
    if r is not None and r.content_enc:
        old.update({k: v for k, v in _dec_json(r.content_enc).items() if k in old})
    data = clean_resume(body, old)
    r = _resume_row(db, m)
    r.content_enc = _enc_json(data)
    r.updated_at = datetime.utcnow()
    db.commit()
    return _resume_payload(db, m)


@student_router.delete("/resume")
def resume_delete(db: Session = Depends(get_db), m: Member = Depends(_student)):
    """이력서 내용만 지운다(거기 달린 코멘트도 함께). AI 동의·자기소개서는 그대로."""
    r = _my_resume(db, m)
    if r is not None:
        db.query(ResumeComment).filter(ResumeComment.target_type == "resume",
                                       ResumeComment.target_id == r.id).delete(synchronize_session=False)
        db.delete(r)
        db.commit()
    return {"ok": True}


def _bool(body: dict, *keys) -> bool:
    for k in keys:
        if k in body:
            v = body.get(k)
            if not isinstance(v, bool):
                _bad("켜기·끄기 값을 다시 확인해 주세요.")
            return v
    _bad("켜기·끄기 값을 다시 확인해 주세요.")


@student_router.put("/resume/share")
def resume_share(body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(_student)):
    on = _bool(body, "shared")
    r = _resume_row(db, m)
    r.shared_at = (r.shared_at or datetime.utcnow()) if on else None
    db.commit()
    return {"shared": r.shared_at is not None}


def _consent_apply(cs: ResumeAiConsent, ok: bool) -> None:
    """켜면 agreed_at·방침 날짜를 남기고 revoked_at 을 비운다. 끄면 agreed_at 을 비우고 revoked_at 을 남긴다."""
    from .routes_auth import PRIVACY_DATE
    now = datetime.utcnow()
    if ok:
        if cs.agreed_at is None:
            cs.agreed_at, cs.policy_date = now, PRIVACY_DATE
        cs.revoked_at = None
    else:
        if cs.agreed_at is not None:
            cs.revoked_at = now
        cs.agreed_at = None
    cs.updated_at = now


def _consent_set(body: dict, db: Session, m: Member) -> dict:
    ok = _bool(body, "ai_ok", "agree")
    cs = _consent(db, m)
    if cs is None:
        cs = ResumeAiConsent(member_id=m.id)
        db.add(cs)
    _consent_apply(cs, ok)
    try:
        db.commit()
    except IntegrityError:        # 동시에 두 번 눌렀다
        db.rollback()
        cs = _consent(db, m)
        _consent_apply(cs, ok)
        db.commit()
    return {"consented": cs.agreed_at is not None, "consented_at": iso_kst(cs.agreed_at), "at": iso_kst(cs.agreed_at)}


@student_router.put("/resume/ai-consent")
def ai_consent_put(body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(_student)):
    return _consent_set(body, db, m)


@student_router.post("/resume/ai-consent")
def ai_consent_post(body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(_student)):
    return _consent_set(body, db, m)


@student_router.get("/resume/sources/chulgeun")
def sources_chulgeun(category: str = "", limit: int = 30, db: Session = Depends(get_db), m: Member = Depends(_student)):
    category, limit = _source_query(category, limit)
    return {"items": chulgeun_sources(db, m, category, limit), "linked": True}


@student_router.get("/resume/sources/diary")
def sources_diary(category: str = "", kind: str = "", limit: int = 30, m: Member = Depends(_student)):
    """기록해 본인 일지(3종). 연결 설정이 없거나 실패하면 503 + 안내 문장(다른 기능은 그대로)."""
    category, limit = _source_query(category, limit)
    if kind and kind not in diary_link.KINDS:
        _bad("일지 종류를 다시 골라 주세요.")
    if not m.udj_user_id:
        return {"linked": False, "items": []}          # 기록해와 이어질 우동직 계정이 없다
    try:
        got = diary_link.fetch(m.udj_user_id, category=category, kind=kind, limit=limit)
    except diary_link.DiaryUnavailable:
        raise CodedError(503, diary_link.UNAVAILABLE, "diary_unavailable")
    for it in got["items"]:
        it["src"] = "diary"
    return got


# ── 자기소개서 ─────────────────────────────────────────────
@student_router.get("/resume/cover-letters")
def letters(db: Session = Depends(get_db), m: Member = Depends(_student)):
    rows = (db.query(ResumeCoverLetter).filter(ResumeCoverLetter.member_id == m.id)
            .order_by(ResumeCoverLetter.updated_at.desc(), ResumeCoverLetter.id.desc()).all())
    return {"items": [letter_summary(db, L) for L in rows], "max": COVER_LETTERS_MAX}


@student_router.post("/resume/cover-letters")
def letter_create(body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(_student)):
    title = need_text(body.get("title"), "제목", TITLE_MAX)
    company = need_text(body.get("target_company"), "지원할 회사", TITLE_MAX, required=False)
    if db.query(ResumeCoverLetter).filter(ResumeCoverLetter.member_id == m.id).count() >= COVER_LETTERS_MAX:
        _bad(f"자기소개서는 {COVER_LETTERS_MAX}편까지 만들 수 있어요. 안 쓰는 것을 지워 주세요.")
    L = ResumeCoverLetter(member_id=m.id, title_enc=crypto.encrypt(title),
                    content_enc=_enc_json({"target_company": company, "answers": {}}))
    db.add(L)
    db.commit()
    db.refresh(L)
    return letter_detail(db, L)


@student_router.get("/resume/cover-letters/{lid}")
def letter_get(lid: int, db: Session = Depends(get_db), m: Member = Depends(_student)):
    return letter_detail(db, _my_letter(db, m, lid))


def clean_answers(raw) -> Dict[str, str]:
    if not isinstance(raw, dict):
        _bad("자기소개서 답을 다시 확인해 주세요.")
    out = {}
    for k, v in raw.items():
        if k not in resume_questions.LABEL:
            _bad("정해진 문항에만 답을 쓸 수 있어요.")      # 자유 문항 없음
        if v is not None and not isinstance(v, str):
            _bad("자기소개서 답을 다시 확인해 주세요.")
        v = (v or "").strip()
        if len(v) > resume_questions.MAX_CHARS:
            n = resume_questions.KEYS.index(k) + 1
            _bad(f"{n}번 문항 답은 {resume_questions.MAX_CHARS}자까지 쓸 수 있어요.")
        if v:
            out[k] = v
    return out


@student_router.put("/resume/cover-letters/{lid}")
def letter_put(lid: int, body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(_student)):
    """보낸 칸만 바꾼다. answers 는 통째로 바꾼다(빈 글은 그 문항 비움). shared 로 '선생님께 보이기'."""
    L = _my_letter(db, m, lid)
    if any(k in body for k in ("title", "target_company", "answers")):
        _check_stale(body, L.updated_at)
    c = letter_content(L)
    changed = False
    if "title" in body:
        L.title_enc = crypto.encrypt(need_text(body.get("title"), "제목", TITLE_MAX))
        changed = True
    if "target_company" in body:
        c["target_company"] = need_text(body.get("target_company"), "지원할 회사", TITLE_MAX, required=False)
        changed = True
    if "answers" in body:
        c["answers"] = clean_answers(body.get("answers"))
        changed = True
    if "shared" in body:
        on = _bool(body, "shared")
        L.shared_at = (L.shared_at or datetime.utcnow()) if on else None
    if changed:
        L.content_enc = _enc_json(c)
        L.updated_at = datetime.utcnow()
    db.commit()
    return letter_detail(db, L)


@student_router.delete("/resume/cover-letters/{lid}")
def letter_delete(lid: int, db: Session = Depends(get_db), m: Member = Depends(_student)):
    L = _my_letter(db, m, lid)
    db.query(ResumeComment).filter(ResumeComment.target_type == "cover_letter",
                                   ResumeComment.target_id == L.id).delete(synchronize_session=False)
    db.delete(L)
    db.commit()
    return {"ok": True}


# ── AI 초안 ───────────────────────────────────────────────
AI_SYSTEM = (
    "너는 '출근해'의 자기소개서 도우미다. 직업계고를 졸업했거나 졸업을 앞두고 회사에서 일하고 있는 사람이 "
    "이직(다른 회사 지원)을 위해 자기소개서 문항 하나에 답을 쓰려고 한다.\n"
    "- 주어진 '내 기록'과 '메모'에 있는 사실만 쓴다. 없는 경험·숫자·회사·자격증을 지어내지 마라.\n"
    "- 합쇼체(~습니다)로, 첫 문장은 결론(무엇을 했고 무엇을 배웠는지)으로 시작한다.\n"
    "- 상황 → 내가 한 행동 → 결과 → 배운 점 순서로, 문항이 묻는 것에 맞춰 쓴다.\n"
    "- 회사 기밀(도면·고객사·단가)이나 다른 사람을 깎아내리는 말은 넣지 마라.\n"
    "- [[NAME_1]], [[PLACE_1]] 같은 자리표는 그대로 두어라.\n"
    "- 제목·머리말·따옴표 없이 답 본문만 출력한다."
)


def _int_ids(raw, label: str) -> List[int]:
    if raw is None:
        return []
    if not isinstance(raw, list) or not all(isinstance(x, int) and not isinstance(x, bool) and x > 0 for x in raw):
        _bad(f"{label}을(를) 다시 골라 주세요.")
    ids = list(dict.fromkeys(raw))
    if len(ids) > PICK_MAX:
        _bad(f"{label}은(는) {PICK_MAX}개까지 고를 수 있어요.")
    return ids


def _source_text(item: dict) -> str:
    labels = item.get("content_labels") or {}
    parts = [f"- {labels.get(k, k)}: {v.strip()}" for k, v in (item.get("content") or {}).items() if v and v.strip()]
    head = f"[{item.get('kind_label', '')} · {item.get('entry_date', '')}]"
    return head + ("\n" + "\n".join(parts) if parts else "")


@student_router.post("/resume/cover-letters/{lid}/ai-draft")
def ai_draft(lid: int, body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(_student)):
    """고른 기록(서버가 id 로 본인 것인지 다시 읽음)·메모로 한 문항 초안을 만든다. 초안은 저장하지 않는다."""
    L = _my_letter(db, m, lid)
    qk = body.get("question_key")
    if qk not in resume_questions.LABEL:
        raise HTTPException(status_code=404, detail="자기소개서 문항을 찾지 못했어요.")
    c_ids = _int_ids(body.get("chulgeun_record_ids"), "출근해 기록")
    d_ids = _int_ids(body.get("diary_journal_ids"), "기록해 일지")
    memo = need_text(body.get("memo"), "메모", MEMO_MAX, required=False)
    if not c_ids and not d_ids and not memo:
        _bad("기록을 고르거나 메모를 적어 주세요.")

    cs = _consent(db, m)
    if not (cs and cs.agreed_at):
        return _coded(403, "AI 초안을 쓰려면 먼저 이력관리 AI 이용에 동의해 주세요.", "ai_consent_required")
    used = ai_used_today(db, m)
    if used >= AI_PER_DAY:
        q = _quota(used)
        return _coded(429, f"오늘 AI 초안은 {AI_PER_DAY}번까지 쓸 수 있어요. 내일 다시 써 주세요.", "ai_limit",
                      headers={"Retry-After": _retry_after()}, ai_quota=q,
                      limit=q["limit"], used=q["used"], reset_at=q["resets_at"])
    if not llm.available():
        return _coded(503, "지금은 AI 초안을 쓸 수 없어요. 기록을 보며 직접 써 주세요.", "ai_unavailable",
                      ai_quota=_quota(used))

    # 재료: 출근해는 member_id 로, 기록해는 udj_user_id 로 본인 것만 다시 읽는다.
    items = chulgeun_sources(db, m, ids=c_ids, limit=PICK_MAX) if c_ids else []
    if len(items) != len(c_ids):
        raise HTTPException(status_code=404, detail="고른 출근해 기록을 찾지 못했어요. 화면을 새로고침해 주세요.")
    if d_ids:
        if not m.udj_user_id:
            raise HTTPException(status_code=404, detail=DIARY_NO_ID)
        try:
            got = diary_link.fetch(m.udj_user_id, ids=d_ids, limit=PICK_MAX)
        except diary_link.DiaryUnavailable:
            raise CodedError(503, diary_link.UNAVAILABLE, "diary_unavailable")
        found = {it["id"]: it for it in got["items"]}
        if not got["linked"] or any(i not in found for i in d_ids):
            raise HTTPException(status_code=404, detail="고른 기록해 일지를 찾지 못했어요. 화면을 새로고침해 주세요.")
        items += [found[i] for i in d_ids]

    # 전화·이메일 같은 연락처가 있으면 AI 에 보내지 않고 어느 칸인지 알려 준다(약속: 400, detail 에 '메모에'·'고른 기록에').
    where = []
    if privacy.find_leaks(memo):
        where.append("메모에")
    if any(privacy.find_leaks(_source_text(it)) for it in items):
        where.append("고른 기록에")
    if where:
        _bad(f"{'·'.join(where)} 전화번호·이메일 같은 연락처가 있어 AI 에 보낼 수 없어요. "
             "메모를 고치거나 다른 기록을 골라 주세요.")

    lc = letter_content(L)
    school = db.get(School, m.school_id) if m.school_id else None
    mask = privacy.build(m, extra=[])
    for n in (_school_names(school.name) if school else []):
        mask.learn("SCHOOL", n)
    mask.learn_many("PLACE", all_company_names(m) + ([lc["target_company"]] if lc["target_company"] else []))
    length = body.get("length") if body.get("length") in (500, 800, 1000) else 800
    prompt = mask.mask(
        f"자기소개서 문항: {resume_questions.LABEL[qk]}\n"
        f"분량: 공백 포함 {length}자 안팎(최대 {resume_questions.MAX_CHARS}자)\n\n"
        "내 기록:\n" + ("\n\n".join(_source_text(it) for it in items) or "(고른 기록 없음)") +
        f"\n\n메모: {memo or '(없음)'}")
    if privacy.find_leaks(prompt):       # 가린 뒤에도 남은 것(희망 회사 이름 등)
        _bad("지원할 회사 칸이나 고른 기록·메모에 연락처 같은 개인정보가 있어 AI 에 보낼 수 없어요. 고친 뒤 다시 시도해 주세요.")

    # 횟수는 부르기 전에 센다(연타 방지). AI 가 실패하면 그 한 번은 되돌린다.
    ev = RateEvent(bucket=AI_BUCKET, key_hash=ratelimit._key(str(m.id)))
    db.add(ev)
    db.commit()
    res = llm.generate(prompt, temperature=0.5, max_tokens=DRAFT_MAX_TOKENS, op="cg_resume_draft", system=AI_SYSTEM)
    text = mask.unmask((res.text or "").strip()) if res.ok else ""
    if not text:
        db.delete(ev)
        db.commit()
        return _coded(503, res.error or "AI 초안을 만들지 못했어요. 잠시 뒤 다시 시도해 주세요.", "ai_unavailable",
                      ai_quota=_quota(ai_used_today(db, m)))
    L.ai_drafted_at = datetime.utcnow()
    db.commit()
    used = ai_used_today(db, m)
    return {"draft": text[:resume_questions.MAX_CHARS], "question_key": qk,
            "used": {"chulgeun": c_ids, "diary": d_ids}, "ai_drafts_today": used,      # 약속: int[]
            "ai_drafts_per_day": AI_PER_DAY, "left_today": max(0, AI_PER_DAY - used), "ai_quota": _quota(used)}


# ════════════════════════════════════════════════════════
# 담당 선생님(읽기 전용 + 코멘트)
# ════════════════════════════════════════════════════════
def _school_student(db: Session, t: Member, sid: int) -> Member:
    s = db.get(Member, sid)
    if not s or s.role != "student" or s.school_id != t.school_id:
        raise HTTPException(status_code=404, detail="학생을 찾지 못했어요.")
    return s


def _shared(db: Session, s: Member) -> tuple:
    r = db.query(Resume).filter(Resume.member_id == s.id, Resume.shared_at.isnot(None)).first()
    letters_ = (db.query(ResumeCoverLetter).filter(ResumeCoverLetter.member_id == s.id, ResumeCoverLetter.shared_at.isnot(None))
                .order_by(ResumeCoverLetter.updated_at.desc(), ResumeCoverLetter.id.desc()).all())
    return r, letters_


def shared_resume_times(db: Session, member_ids: List[int]) -> Dict[int, Optional[str]]:
    """학생 현황 목록용: 보이기를 켠 이력서의 마지막 저장 시각(끈 학생은 넣지 않는다)."""
    rows = (db.query(Resume.member_id, Resume.updated_at)
            .filter(Resume.member_id.in_(member_ids or [-1]), Resume.shared_at.isnot(None), Resume.content_enc != "")
            .all())
    return {mid: iso_kst(u) for mid, u in rows}


def _teacher_detail(db: Session, t: Member, s: Member, request: Optional[Request] = None, log: bool = False) -> dict:
    r, letters_ = _shared(db, s)
    if r is None and not letters_:
        raise CodedError(403, "학생이 이력서·자기소개서를 선생님께 보이기로 켜지 않았어요.", "not_shared")
    if log:
        if r is not None:
            log_access(db, t, "resume_view", f"resume:{r.id}", request)
        for L in letters_:
            log_access(db, t, "cover_view", f"cover_letter:{L.id}", request)
    allowed = ({("resume", r.id)} if r is not None else set()) | {("cover_letter", L.id) for L in letters_}
    resume = None
    if r is not None:
        resume = resume_data(s, r)
    return {"student": {"id": s.id, "member_id": s.id, "name": s.name or "", "class_name": s.class_name or "",
                        "department": s.department or ""},
            "questions": resume_questions.teacher_meta(), "resume": resume,
            "cover_letters": [letter_detail(db, L, with_comments=False) for L in letters_],
            "comments": _comments(db, s.id, viewer_id=t.id, allowed=allowed)}


@teacher_router.get("/resumes")
def t_resumes(request: Request, db: Session = Depends(get_db), t: Member = Depends(_teacher)):
    studs = (db.query(Member).filter(Member.school_id == t.school_id, Member.role == "student")
             .order_by(Member.class_name, Member.name).all())
    ids = [s.id for s in studs]
    res = {r.member_id: r for r in db.query(Resume).filter(Resume.member_id.in_(ids or [-1]),
                                                          Resume.shared_at.isnot(None)).all()}
    lets: Dict[int, List[int]] = {}
    for L in db.query(ResumeCoverLetter).filter(ResumeCoverLetter.member_id.in_(ids or [-1]), ResumeCoverLetter.shared_at.isnot(None)).all():
        lets.setdefault(L.member_id, []).append(L.id)
    allowed = {("resume", r.id) for r in res.values()} | {("cover_letter", i) for v in lets.values() for i in v}
    cnt: Dict[int, int] = {}
    for c in (db.query(ResumeComment).filter(ResumeComment.student_member_id.in_(ids or [-1]),
                                             ResumeComment.deleted_at.is_(None)).all()):
        if (c.target_type, c.target_id) in allowed:
            cnt[c.student_member_id] = cnt.get(c.student_member_id, 0) + 1
    log_access(db, t, "resume_list", "", request)
    items = []
    for s in studs:
        r = res.get(s.id)
        if r is None and not lets.get(s.id):
            continue                 # 약속: 이력서나 자소서를 하나라도 보이기로 켠 학생만
        items.append({"member_id": s.id, "name": s.name or "", "class_name": s.class_name or "",
                      "department": s.department or "", "resume_shared": r is not None,
                      "shared_cover_letters": len(lets.get(s.id, [])), "comment_count": cnt.get(s.id, 0),
                      "resume_updated_at": iso_kst(r.updated_at) if r is not None and r.content_enc else None})
    return {"items": items}


@teacher_router.get("/resumes/{sid}")
def t_resume(sid: int, request: Request, db: Session = Depends(get_db), t: Member = Depends(_teacher)):
    return _teacher_detail(db, t, _school_student(db, t, sid), request, log=True)


def _target(db: Session, s: Member, target: str, target_id) -> tuple:
    """코멘트 달 자리: 학생이 보이기를 켠 이력서·자기소개서만. 꺼져 있으면 403."""
    if target == "resume":
        r = db.query(Resume).filter(Resume.member_id == s.id).first()
        if r is None or r.shared_at is None:
            raise CodedError(403, "학생이 이력서를 선생님께 보이기로 켜지 않았어요.", "not_shared")
        return "resume", r.id
    if target == "cover_letter":
        L = db.get(ResumeCoverLetter, target_id) if isinstance(target_id, int) and not isinstance(target_id, bool) else None
        if L is None or L.member_id != s.id:
            raise HTTPException(status_code=404, detail="자기소개서를 찾지 못했어요.")
        if L.shared_at is None:
            raise CodedError(403, "학생이 이 자기소개서를 선생님께 보이기로 켜지 않았어요.", "not_shared")
        return "cover_letter", L.id
    _bad("코멘트를 달 곳을 다시 골라 주세요.")


def _still_shared(db: Session, c: ResumeComment) -> bool:
    model = Resume if c.target_type == "resume" else ResumeCoverLetter
    row = db.get(model, c.target_id)
    return bool(row and row.member_id == c.student_member_id and row.shared_at is not None)


@teacher_router.post("/resumes/{sid}/comments")
def t_comment_add(sid: int, request: Request, body: dict = Body(...), db: Session = Depends(get_db),
                  t: Member = Depends(_teacher)):
    s = _school_student(db, t, sid)
    ttype, tid = _target(db, s, body.get("target"), body.get("target_id"))
    qk = body.get("question_key") or ""
    if ttype == "resume" and qk:
        _bad("이력서 코멘트는 이력서 전체에 하나만 달 수 있어요.")
    if qk and qk not in resume_questions.LABEL:
        _bad("자기소개서 문항을 다시 골라 주세요.")
    text = need_text(body.get("body"), "코멘트", COMMENT_MAX)
    dup = (db.query(ResumeComment).filter(ResumeComment.target_type == ttype, ResumeComment.target_id == tid,
                                          ResumeComment.section == qk, ResumeComment.member_id == t.id,
                                          ResumeComment.deleted_at.is_(None)).first())
    if dup:
        raise CodedError(409, "이 자리에는 이미 코멘트를 남겼어요. 남긴 코멘트를 고쳐 주세요.", "comment_exists")
    now = datetime.utcnow()
    db.add(ResumeComment(target_type=ttype, target_id=tid, student_member_id=s.id, member_id=t.id, section=qk,
                         body=crypto.encrypt(text), created_at=now, updated_at=now))
    db.commit()
    # 알림(문자·메일)은 보내지 않는다 — notify 를 부르지 않는다.
    return _teacher_detail(db, t, s)


def _my_comment(db: Session, t: Member, s: Member, cid: int) -> ResumeComment:
    c = db.get(ResumeComment, cid)
    if not c or c.member_id != t.id or c.student_member_id != s.id or c.deleted_at is not None:
        raise HTTPException(status_code=404, detail="코멘트를 찾지 못했어요.")
    if not _still_shared(db, c):
        raise CodedError(403, "학생이 선생님께 보이기를 꺼서 지금은 고칠 수 없어요.", "not_shared")
    return c


@teacher_router.put("/resumes/{sid}/comments/{cid}")
def t_comment_edit(sid: int, cid: int, body: dict = Body(...), db: Session = Depends(get_db),
                   t: Member = Depends(_teacher)):
    s = _school_student(db, t, sid)
    c = _my_comment(db, t, s, cid)
    c.body = crypto.encrypt(need_text(body.get("body"), "코멘트", COMMENT_MAX))
    c.updated_at = datetime.utcnow()
    db.commit()
    return _teacher_detail(db, t, s)


@teacher_router.delete("/resumes/{sid}/comments/{cid}")
def t_comment_delete(sid: int, cid: int, db: Session = Depends(get_db), t: Member = Depends(_teacher)):
    s = _school_student(db, t, sid)
    c = _my_comment(db, t, s, cid)
    c.deleted_at = datetime.utcnow()
    db.commit()
    return _teacher_detail(db, t, s)
