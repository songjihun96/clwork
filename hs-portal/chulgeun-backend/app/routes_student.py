"""학생 화면: 홈 · 한 주 체크하기 · 기록 3종 · 고민 게시판(1차 범위, 작업지시서 6장)."""

import io
import json
from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from . import alerts, board, gangsa, jobfields, ncs, resume_categories
from .auth import require_student
from .common import (check_window, ensure_school_open, monday, need_text, today_kst)
from .content import (ETC, FIELD_LIMIT, GOODS, HELPS, KIND_FIELDS, KIND_LABEL, RECORD_KINDS, RISKS, auto_quote,
                      quote_of_day)
from .database import get_db
from .models import Answer, Counselor, Member, Post, Reask, Record, WeeklyCheck

router = APIRouter(prefix="/api/s", tags=["student"])


def _student(m: Member = Depends(require_student), db: Session = Depends(get_db)) -> Member:
    ensure_school_open(db, m)
    return m


def quote_for(d: date, offset: int = 0) -> dict:
    """자동 명언({text, source, by:'auto'}). 선생님 한마디까지 보려면 content.quote_of_day."""
    return auto_quote(d, offset)


def _check_out(c: Optional[WeeklyCheck]) -> Optional[dict]:
    if not c:
        return None
    return {"week_start": c.week_start.isoformat(), "weather": c.weather, "score": c.score,
            "items": json.loads(c.items or "[]"), "etc_text": c.etc_text or "", "help": c.help}


# ── 홈 ────────────────────────────────────────────────────
@router.get("/home")
def home(q: int = 0, db: Session = Depends(get_db), m: Member = Depends(_student)):
    t = today_kst()
    w = check_window()
    chk = db.query(WeeklyCheck).filter(WeeklyCheck.member_id == m.id,
                                       WeeklyCheck.week_start == w["week_start"]).first()
    ws = monday(t)
    work_days = {d for (d,) in db.query(Record.entry_date).filter(
        Record.member_id == m.id, Record.kind == "work", Record.entry_date >= ws,
        Record.entry_date <= ws + timedelta(days=4)).all()}
    wrote_today = t in work_days
    # 답변이 달렸는데 아직 채택하지 않은 내 글
    pending = 0
    for p in db.query(Post).filter(Post.member_id == m.id, Post.deleted_at.is_(None),
                                   Post.adopted_answer_id.is_(None), Post.closed_at.is_(None)).all():
        pending += db.query(Answer).filter(Answer.post_id == p.id, board.live_answer()).count()
    return {
        "today": t.isoformat(), "quote": quote_of_day(db, m.school_id, t, max(q, 0)),
        "check": {"open": w["open"], "done": bool(chk), "label": w["label"],
                  "opens_at": w["opens_at"].isoformat()},
        "week_work_days": len(work_days), "wrote_today": wrote_today,
        "pending_answers": pending,
    }


# ── 한 주 체크하기 ─────────────────────────────────────────
@router.get("/check")
def check_get(db: Session = Depends(get_db), m: Member = Depends(_student)):
    w = check_window()
    mine = db.query(WeeklyCheck).filter(WeeklyCheck.member_id == m.id,
                                        WeeklyCheck.week_start == w["week_start"]).first()
    last = (db.query(WeeklyCheck).filter(WeeklyCheck.member_id == m.id)
            .order_by(WeeklyCheck.week_start.desc()).first())
    alerted = bool(mine and alerts.check_reasons(db, mine))
    return {"open": w["open"], "label": w["label"], "opens_at": w["opens_at"].isoformat(),
            "week_start": w["week_start"].isoformat(), "mine": _check_out(mine), "alerted": alerted,
            "last": _check_out(last), "goods": GOODS, "risks": RISKS, "helps": HELPS}


@router.post("/check")
def check_post(body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(_student)):
    w = check_window()
    if not w["open"]:
        raise HTTPException(status_code=400, detail="한 주 체크하기는 금요일에 열려요.")
    wx = body.get("weather")
    if wx not in ("s", "c"):
        raise HTTPException(status_code=400, detail="맑음이나 흐림을 골라 주세요.")
    try:
        score = int(body.get("score"))
    except (TypeError, ValueError):
        score = 0
    if not 1 <= score <= 5:
        raise HTTPException(status_code=400, detail="1번 점수를 골라 주세요.")
    raw = body.get("items") or []
    items = sorted({int(i) for i in raw if isinstance(i, int) and 0 <= i < len(GOODS)}) if isinstance(raw, list) else []
    etc = need_text(body.get("etc_text"), "기타 내용", 500, required=False) if ETC in items else ""
    help_ = None
    if wx == "c":
        try:
            help_ = int(body.get("help"))
        except (TypeError, ValueError):
            help_ = None
        if help_ not in (0, 1, 2):
            raise HTTPException(status_code=400, detail="3번 도움이 필요한지 골라 주세요.")
    c = db.query(WeeklyCheck).filter(WeeklyCheck.member_id == m.id,
                                     WeeklyCheck.week_start == w["week_start"]).first()
    if not c:
        c = WeeklyCheck(member_id=m.id, school_id=m.school_id, week_start=w["week_start"])
        db.add(c)
    c.weather, c.score, c.items, c.etc_text, c.help = wx, score, json.dumps(items), etc, help_
    c.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(c)
    a = alerts.from_check(db, c)
    return {"ok": True, "alerted": bool(a), "mine": _check_out(c)}


# ── 기록 3종 ──────────────────────────────────────────────
def _record_out(r: Record) -> dict:
    content = json.loads(r.content or "{}")
    first = next((content.get(k) for k, *_ in KIND_FIELDS.get(r.kind, []) if content.get(k)), "")
    return {"id": r.id, "kind": r.kind, "kind_label": KIND_LABEL.get(r.kind, r.kind),
            "entry_date": r.entry_date.isoformat(), "content": content,
            "title": (first or "").split("\n")[0][:40], "ncs": json.loads(r.ncs or "[]"),
            "resume_categories": resume_categories.load(r.resume_categories) if r.kind in resume_categories.KINDS else []}


@router.get("/records/meta")
def records_meta():
    return {"kinds": [{"key": k, "label": n, "fields": [{"key": f, "label": lb, "example": ex, "rows": rows}
                                                         for f, lb, ex, rows in fs]} for k, n, fs in RECORD_KINDS],
            "ncs": ncs.competencies(), "resume_categories": resume_categories.meta()}


@router.get("/records")
def records(kind: str = "", limit: int = 30, db: Session = Depends(get_db), m: Member = Depends(_student)):
    q = db.query(Record).filter(Record.member_id == m.id)
    if kind:
        q = q.filter(Record.kind == kind)
    rows = q.order_by(Record.entry_date.desc(), Record.id.desc()).limit(min(max(limit, 1), 200)).all()
    counts = {k: db.query(Record).filter(Record.member_id == m.id, Record.kind == k).count() for k in KIND_LABEL}
    return {"items": [_record_out(r) for r in rows], "counts": counts}


def _clean_content(kind: str, raw) -> dict:
    if kind not in KIND_FIELDS:
        raise HTTPException(status_code=400, detail="기록 종류를 다시 골라 주세요.")
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    for key, label, *_ in KIND_FIELDS[kind]:
        v = raw.get(key)
        if isinstance(v, str) and v.strip():
            if len(v) > FIELD_LIMIT:
                raise HTTPException(status_code=400, detail=f"'{label}'은(는) {FIELD_LIMIT}자까지 쓸 수 있어요.")
            out[key] = v.strip()
    if not out:
        raise HTTPException(status_code=400, detail="한 칸 이상 적어 주세요.")
    return out


def _date(raw) -> date:
    try:
        d = date.fromisoformat(str(raw)) if raw else today_kst()
    except ValueError:
        raise HTTPException(status_code=400, detail="날짜를 다시 확인해 주세요.")
    if d > today_kst():
        raise HTTPException(status_code=400, detail="앞으로 올 날짜의 기록은 쓸 수 없어요.")
    return d


@router.post("/records")
def record_create(body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(_student)):
    kind = body.get("kind")
    content = _clean_content(kind, body.get("content"))
    r = Record(member_id=m.id, kind=kind, entry_date=_date(body.get("entry_date")),
               content=json.dumps(content, ensure_ascii=False), ncs=json.dumps(ncs.clean(body.get("ncs"))),
               resume_categories=resume_categories.dump(kind, body.get("resume_categories")))
    db.add(r)
    db.commit()
    db.refresh(r)
    return _record_out(r)


def _mine(db: Session, m: Member, rid: int) -> Record:
    r = db.get(Record, rid)
    if not r or r.member_id != m.id:
        raise HTTPException(status_code=404, detail="기록을 찾지 못했어요.")
    return r


@router.put("/records/{rid}")
def record_update(rid: int, body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(_student)):
    r = _mine(db, m, rid)
    r.content = json.dumps(_clean_content(r.kind, body.get("content")), ensure_ascii=False)
    if "ncs" in body:
        r.ncs = json.dumps(ncs.clean(body.get("ncs")))
    if "resume_categories" in body:
        r.resume_categories = resume_categories.dump(r.kind, body.get("resume_categories"))
    if body.get("entry_date"):
        r.entry_date = _date(body.get("entry_date"))
    r.updated_at = datetime.utcnow()
    db.commit()
    return _record_out(r)


@router.delete("/records/{rid}")
def record_delete(rid: int, db: Session = Depends(get_db), m: Member = Depends(_student)):
    db.delete(_mine(db, m, rid))
    db.commit()
    return {"ok": True}


@router.post("/records/suggest-ncs")
def suggest_ncs(body: dict = Body(...), m: Member = Depends(_student)):
    """'출근해에게 맡기기': 쓴 내용의 낱말로 맞닿은 능력을 골라 준다(AI 아님, 저장하지 않음)."""
    content = body.get("content") if isinstance(body.get("content"), dict) else {}
    keys = ncs.suggest([v for v in content.values() if isinstance(v, str)])
    return {"keys": keys, "labels": [ncs.LABEL[k] for k in keys]}


@router.get("/records/export")
def records_export(kind: str = "", period: str = "month", start: str = "", end: str = "",
                   db: Session = Depends(get_db), m: Member = Depends(_student)):
    """Word 로 내려받기. 종류·기간(이번 달 / 최근 3개월 / 전체 / 직접 고르기)."""
    from docx import Document
    from docx.shared import Pt

    t = today_kst()
    if period == "month":
        d1, d2 = t.replace(day=1), t
    elif period == "3months":
        d1, d2 = t - timedelta(days=92), t
    elif period == "custom":
        try:
            d1, d2 = date.fromisoformat(start), date.fromisoformat(end)
        except ValueError:
            raise HTTPException(status_code=400, detail="기간을 다시 골라 주세요.")
    else:
        d1, d2 = date(2000, 1, 1), t
    q = db.query(Record).filter(Record.member_id == m.id, Record.entry_date >= d1, Record.entry_date <= d2)
    if kind:
        if kind not in KIND_LABEL:
            raise HTTPException(status_code=400, detail="기록 종류를 다시 골라 주세요.")
        q = q.filter(Record.kind == kind)
    rows = q.order_by(Record.entry_date, Record.id).all()
    if not rows:
        raise HTTPException(status_code=404, detail="고른 기간에 쓴 기록이 없어요.")
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name = "맑은 고딕"
    st.font.size = Pt(10.5)
    doc.add_heading(f"{m.name} 출근해 기록", level=0)
    doc.add_paragraph(f"{d1.isoformat() if period != 'all' else '처음'} ~ {d2.isoformat()} · "
                      f"{KIND_LABEL.get(kind, '전체')} {len(rows)}편")
    for r in rows:
        content = json.loads(r.content or "{}")
        doc.add_heading(f"{r.entry_date.isoformat()} · {KIND_LABEL[r.kind]}", level=2)
        for key, label, *_ in KIND_FIELDS[r.kind]:
            if content.get(key):
                p = doc.add_paragraph()
                p.add_run(label).bold = True
                doc.add_paragraph(content[key])
        tags = [ncs.LABEL[k] for k in json.loads(r.ncs or "[]") if k in ncs.LABEL]
        if tags:
            doc.add_paragraph(" ".join("#" + x for x in tags))
    buf = io.BytesIO()
    doc.save(buf)
    name = f"chulgeunhae-records-{t.isoformat()}.docx"
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ── 고민 게시판 ───────────────────────────────────────────
def _answers(db: Session, p: Post) -> list:
    rows = (db.query(Answer, Counselor).join(Counselor, Counselor.id == Answer.counselor_id)
            .filter(Answer.post_id == p.id, board.live_answer()).order_by(Answer.id).all())
    counts = board.adopt_counts(db, [c.id for _, c in rows])
    return [board.answer_out(a, c, counts, p.adopted_answer_id) for a, c in rows]


def post_out(db: Session, p: Post, full: bool = True) -> dict:
    ans = _answers(db, p) if full else None
    n = len(ans) if ans is not None else db.query(Answer).filter(Answer.post_id == p.id, board.live_answer()).count()
    last_reask = (db.query(Reask).filter(Reask.post_id == p.id).order_by(Reask.id.desc()).first())
    out = {"id": p.id, "title": p.title, "created_at": p.created_at.isoformat(timespec="minutes") + "Z",
           "state": board.state(p, n), "answer_count": n, "days": board.days_since(p.clock_at),
           "adopted_by": p.adopted_by or "", "reasking": bool(last_reask and last_reask.created_at >= p.clock_at
                                                              and not p.adopted_answer_id and not p.closed_at
                                                              and last_reask.created_at > p.created_at),
           "comment_count": board.comment_count(db, p.id)}
    stu = db.get(Member, p.member_id)        # 업종·직무(학생 정보, 2026-12-06)
    jr = (stu.job_role or "") if stu else ""
    out.update({"industry": (stu.industry or "") if stu else "", "job_role": jr, "job": jr})
    if full:
        out.update({"body": p.body, "danger": bool(p.danger), "ai_state": p.ai_state, "ai_answer": p.ai_answer or "",
                    "answers": ans, "comments": board.comments(db, p.id)})
    return out


@router.get("/posts")
def my_posts(db: Session = Depends(get_db), m: Member = Depends(_student)):
    rows = (db.query(Post).filter(Post.member_id == m.id, Post.deleted_at.is_(None))
            .order_by(Post.created_at.desc()).all())
    return {"items": [post_out(db, p, full=False) for p in rows]}


def _my_post(db: Session, m: Member, pid: int) -> Post:
    p = db.get(Post, pid)
    if not p or p.member_id != m.id or p.deleted_at:
        raise HTTPException(status_code=404, detail="글을 찾지 못했어요.")
    return p


@router.get("/posts/{pid}")
def my_post(pid: int, db: Session = Depends(get_db), m: Member = Depends(_student)):
    return post_out(db, _my_post(db, m, pid))


@router.get("/post-options")
def post_options(m: Member = Depends(require_student)):
    """고민 글·내 정보의 업종 목록과 직무 글자 수(2026-12-06)."""
    return jobfields.options()


@router.post("/posts")
def post_create(body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(_student)):
    title = need_text(body.get("title"), "제목", 120)
    text = need_text(body.get("body"), "내용", 3000)
    # 업종·직무(선택): 글마다가 아니라 학생 정보(members)에 저장한다 — 내 정보에서 넣은 값과 같은 칸
    if "industry" in body and jobfields.is_open():          # 방침 시행일(jobfields.opens_on) 전에는 저장하지 않는다
        m.industry = jobfields.clean_industry(body.get("industry"))
    if ("job_role" in body or "job" in body) and jobfields.is_open():
        m.job_role = jobfields.clean_job(body["job_role"] if "job_role" in body else body.get("job"))
    since = datetime.utcnow() - timedelta(hours=24)
    if db.query(Post).filter(Post.member_id == m.id, Post.created_at >= since).count() >= 10:
        raise HTTPException(status_code=429, detail="하루에 고민 글은 10개까지 올릴 수 있어요.")
    words = board.danger_words(title + " " + text)
    p = Post(member_id=m.id, school_id=m.school_id, title=title, body=text, danger=bool(words))
    db.add(p)
    db.commit()
    db.refresh(p)
    if words:
        alerts.from_post(db, m, p.id, words)
    board.start_ai(db, p, m)
    return post_out(db, p)


@router.delete("/posts/{pid}")
def post_delete(pid: int, db: Session = Depends(get_db), m: Member = Depends(_student)):
    p = _my_post(db, m, pid)
    if db.query(Answer).filter(Answer.post_id == p.id).count() or board.comment_count(db, p.id):
        raise HTTPException(status_code=400, detail="답변이나 선생님 코멘트가 달린 글은 지울 수 없어요.")
    p.deleted_at = datetime.utcnow()
    db.commit()
    return {"ok": True}


@router.post("/posts/{pid}/adopt")
def adopt(pid: int, body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(_student)):
    p = _my_post(db, m, pid)
    if p.adopted_answer_id:
        raise HTTPException(status_code=409, detail="이미 채택한 글이에요.")
    if p.closed_at:
        raise HTTPException(status_code=409, detail="14일이 지나 닫힌 글이에요.")
    try:
        aid = int(body.get("answer_id") or 0)
    except (TypeError, ValueError):
        aid = 0
    a = db.get(Answer, aid)
    if not a or a.post_id != p.id or a.hidden:
        raise HTTPException(status_code=404, detail="답변을 찾지 못했어요.")
    a = board.adopt(db, p.id, a.id, "student")      # 조건부 UPDATE(동시에 고치기·지우기와 부딪히면 409·404)
    gangsa.push_adopt_count(db, a.counselor_id)       # 실패해도 채택은 그대로
    return post_out(db, db.get(Post, p.id))


REASK_REASONS = ["내 상황과 달라요", "너무 일반적이에요", "더 구체적인 방법이 필요해요"]


@router.post("/posts/{pid}/reask")
def reask(pid: int, body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(_student)):
    p = _my_post(db, m, pid)
    if p.adopted_answer_id or p.closed_at:
        raise HTTPException(status_code=400, detail="채택했거나 닫힌 글은 다시 받을 수 없어요.")
    reasons = [r for r in (body.get("reasons") or []) if r in REASK_REASONS]
    note = need_text(body.get("note"), "덧붙일 내용", 1000, required=False)
    if not reasons and not note:
        raise HTTPException(status_code=400, detail="무엇이 부족했는지 하나 이상 골라 주세요.")
    db.add(Reask(post_id=p.id, reasons=json.dumps(reasons, ensure_ascii=False), note=note))
    p.clock_at = datetime.utcnow()
    p.remind_at = None
    db.commit()
    return post_out(db, p)
