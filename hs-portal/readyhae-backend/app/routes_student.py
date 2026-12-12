"""학생 화면 API: 홈, 공지사항, 학교게시판, 차시 영상, 학교/학과영상, 입학전 공부하기, 3년 플랜, 질문."""

import json
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from . import push
from .auth import current_member, require_student
from .common import (
    ensure_school_open, files_of, major_out, media_root, need_text, parse_date, post_out, school_majors,
)
from .content import career_of, content_out, math_total
from .database import get_db
from .licensing import member_features, require_feature
from .docs import lessons_docx, docx_response
from .models import (
    ContentSet, Lesson, Major, Member, Plan, PlanEvent, Post, Question, School, SchoolEvent,
    SchoolEventDone, StoredFile, StudyProgress, VideoLink, WatchRecord,
)

router = APIRouter(prefix="/api", tags=["student"])

WATCH_DONE = 90   # 이 비율 이상 보면 '시청 완료'


# ── 차시 ──────────────────────────────────────────────────────

def lesson_out(db: Session, l: Lesson, rec: Optional[WatchRecord]) -> dict:
    video = lesson_video(db, l.n) if (l.source or "youtube") == "file" else None
    return {
        "n": l.n, "title": l.title, "minutes": l.minutes, "url": l.url or "", "description": l.description or "",
        "source": l.source or "youtube",
        "video": {"name": video.name, "size": video.size} if video else None,
        "topics": l.topics or [], "task": l.task or "", "files": files_of(db, "lesson", l.n),
        "rate": rec.rate if rec else 0,
        "summary": rec.summary if rec else "", "reflection": rec.reflection if rec else "",
        "submitted_at": rec.submitted_at.isoformat() if rec and rec.submitted_at else None,
    }


def lesson_video(db: Session, n: int) -> Optional[StoredFile]:
    return (db.query(StoredFile).filter(StoredFile.owner_kind == "lessonvideo", StoredFile.owner_id == n)
            .order_by(StoredFile.id.desc()).first())


@router.get("/lessons/{n}/video")
def lesson_video_stream(n: int, t: str = "", db: Session = Depends(get_db)):
    """올린 차시 영상. <video> 태그는 머리글을 못 붙이므로 토큰을 주소(t)로 받는다.
    FileResponse 가 Range 요청을 받아 주므로 앞뒤로 옮겨 보기도 된다."""
    from jose import JWTError, jwt
    from .auth import ALGORITHM, SECRET_KEY
    try:
        member_id = int(jwt.decode(t, SECRET_KEY, algorithms=[ALGORITHM]).get("sub"))
    except (JWTError, TypeError, ValueError):
        raise HTTPException(status_code=401, detail="로그인이 필요합니다.")
    m = db.get(Member, member_id)
    if not m or not m.is_active or m.dormant_at:
        raise HTTPException(status_code=401, detail="로그인이 필요합니다.")
    if not member_features(db, m).get("lessons_watch", False):
        raise HTTPException(status_code=403, detail="영상 시청은 이용권을 구매한 학교의 학생만 볼 수 있어요.")
    f = lesson_video(db, n)
    if not f or not (media_root() / f.path).exists():
        raise HTTPException(status_code=404, detail="영상이 없습니다.")
    return FileResponse(media_root() / f.path, filename=f.name)


def my_records(db: Session, m: Member) -> dict:
    return {r.lesson_n: r for r in db.query(WatchRecord).filter(WatchRecord.member_id == m.id).all()}


@router.get("/lessons")
def lessons(db: Session = Depends(get_db), m: Member = Depends(current_member)):
    recs = my_records(db, m) if m.role == "student" else {}
    return [lesson_out(db, l, recs.get(l.n)) for l in db.query(Lesson).order_by(Lesson.n).all()]


class ProgressIn(BaseModel):
    duration: float
    segments: List[List[float]]


def merge_segments(segs: List[List[float]], duration: float) -> List[List[float]]:
    clean = []
    for s in segs:
        if not isinstance(s, (list, tuple)) or len(s) != 2:
            continue
        a, b = max(0.0, float(s[0])), min(float(duration), float(s[1]))
        if b > a:
            clean.append([a, b])
    clean.sort()
    out: List[List[float]] = []
    for a, b in clean:
        if out and a <= out[-1][1] + 1:      # 1초 안쪽 틈은 이어 본 것으로
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [[round(a, 1), round(b, 1)] for a, b in out]


@router.post("/lessons/{n}/progress", dependencies=[Depends(require_feature("lessons_watch"))])
def lesson_progress(n: int, p: ProgressIn, db: Session = Depends(get_db), m: Member = Depends(require_student)):
    """실제로 재생한 구간을 합쳐 시청률을 계산한다(건너뛴 구간은 빠진다)."""
    if not db.get(Lesson, n):
        raise HTTPException(status_code=404, detail="차시를 찾을 수 없습니다.")
    if p.duration <= 0 or len(p.segments) > 500:
        raise HTTPException(status_code=400, detail="시청 기록이 올바르지 않습니다.")
    rec = db.query(WatchRecord).filter(WatchRecord.member_id == m.id, WatchRecord.lesson_n == n).first()
    if not rec:
        rec = WatchRecord(member_id=m.id, lesson_n=n, segments=[])
        db.add(rec)
    merged = merge_segments((rec.segments or []) + p.segments, p.duration)
    watched = sum(b - a for a, b in merged)
    rec.duration = int(p.duration)
    rec.segments = merged
    rec.rate = max(rec.rate or 0, min(100, int(round(watched / p.duration * 100))))
    rec.updated_at = datetime.utcnow()
    db.commit()
    return {"rate": rec.rate}


class WorkIn(BaseModel):
    summary: str
    reflection: str


@router.put("/lessons/{n}/work", dependencies=[Depends(require_feature("lessons_write"))])
def lesson_work(n: int, p: WorkIn, db: Session = Depends(get_db), m: Member = Depends(require_student)):
    ensure_school_open(db, m)
    if not db.get(Lesson, n):
        raise HTTPException(status_code=404, detail="차시를 찾을 수 없습니다.")
    summary = need_text(p.summary, "내용 요약", 4000)
    reflection = need_text(p.reflection, "느끼고 깨달은 점 및 실천", 4000)
    rec = db.query(WatchRecord).filter(WatchRecord.member_id == m.id, WatchRecord.lesson_n == n).first()
    if not rec or rec.rate < WATCH_DONE:
        raise HTTPException(status_code=400, detail=f"영상을 {WATCH_DONE}% 이상 본 뒤에 쓸 수 있어요.")
    rec.summary, rec.reflection = summary, reflection
    rec.submitted_at = datetime.utcnow()
    db.commit()
    return {"ok": True, "submitted_at": rec.submitted_at.isoformat()}


@router.get("/lessons/my-docx", dependencies=[Depends(require_feature("docx"))])
def my_docx(db: Session = Depends(get_db), m: Member = Depends(require_student)):
    school = db.get(School, m.school_id) if m.school_id else None
    major = db.get(Major, m.major_id) if m.major_id else None
    doc = lessons_docx(db, [m], school, {major.id: major} if major else {}, with_plan=True)
    return docx_response(doc, f"준비해_{m.name}_기록.docx")


# ── 파일 내려받기 ──────────────────────────────────────────────

@router.get("/files/{file_id}")
def download(file_id: int, db: Session = Depends(get_db), m: Member = Depends(current_member)):
    f = db.get(StoredFile, file_id)
    if not f:
        raise HTTPException(status_code=404, detail="파일을 찾을 수 없습니다.")
    if f.owner_kind == "post":
        post = db.get(Post, f.owner_id)
        if not post or (m.role != "super" and post.school_id != m.school_id):
            raise HTTPException(status_code=403, detail="내려받을 수 없는 파일입니다.")
        # 학과 게시판 글은 같은 학교 학생이면 모두 볼 수 있다(게시판의 학과 선택 탭과 같다).
    path = media_root() / f.path
    if not path.exists():
        raise HTTPException(status_code=404, detail="파일이 서버에 없습니다.")
    return FileResponse(path, filename=f.name)


# ── 홈 ───────────────────────────────────────────────────────

@router.get("/student/home")
def home(db: Session = Depends(get_db), m: Member = Depends(require_student)):
    recs = my_records(db, m)
    total_lessons = db.query(Lesson).count()
    notices = (db.query(Post).filter(Post.school_id == m.school_id, Post.board == "notice")
               .order_by(Post.created_at.desc()).limit(4).all())
    qs = db.query(Question).filter(Question.member_id == m.id).all()
    plan = db.get(Plan, m.id)
    events = db.query(PlanEvent).filter(PlanEvent.member_id == m.id).count()
    major = db.get(Major, m.major_id) if m.major_id else None
    study = None
    if major and major.content_key:
        prog = db.query(StudyProgress).filter(StudyProgress.member_id == m.id,
                                              StudyProgress.content_key == major.content_key).first()
        cs = db.get(ContentSet, major.content_key)
        if cs:
            study = {"name": cs.name, "words": sum(len(x) for x in (cs.words or [])),
                     "terms": sum(len(x) for x in (cs.terms or [])),
                     "certs": sum(len(v) for v in career_of(cs, major)[0].values()),
                     "jobs": len([k for k in career_of(cs, major)[1] if not k.startswith("_")]),
                     "math_set": prog.math_set if prog else 1,
                     "math_solved": len(prog.solved or []) if prog else 0,
                     "math_total": math_total(), "wrong": len(prog.wrong or []) if prog else 0}
    lessons = db.query(Lesson).order_by(Lesson.n).all()
    return {
        "lessons_total": total_lessons,
        "watched": sum(1 for r in recs.values() if r.rate >= WATCH_DONE),
        "written": sum(1 for r in recs.values() if r.submitted_at),
        "lessons": [{"n": l.n, "title": l.title, "rate": recs[l.n].rate if l.n in recs else 0,
                     "submitted": bool(l.n in recs and recs[l.n].submitted_at)} for l in lessons],
        "questions": len(qs), "answered": sum(1 for q in qs if q.answer),
        "plan_goal": plan.goal3 if plan else "", "plan_events": events,
        "notices": [{"id": p.id, "title": p.title, "created_at": p.created_at.isoformat()} for p in notices],
        "study": study,
    }


# ── 공지사항·게시판 ────────────────────────────────────────────

@router.get("/notices", dependencies=[Depends(require_feature("notice"))])
def notices(db: Session = Depends(get_db), m: Member = Depends(current_member)):
    if not m.school_id:
        return []
    rows = (db.query(Post).filter(Post.school_id == m.school_id, Post.board == "notice")
            .order_by(Post.created_at.desc()).all())
    return [post_out(db, p) for p in rows]


@router.get("/board", dependencies=[Depends(require_feature("notice"))])
def board(major_id: Optional[int] = None, db: Session = Depends(get_db), m: Member = Depends(current_member)):
    if not m.school_id:
        return {"info": [], "major": [], "majors": []}
    majors = school_majors(db, m.school_id)
    by_id = {x.id: x for x in majors}
    info = (db.query(Post).filter(Post.school_id == m.school_id, Post.board == "info")
            .order_by(Post.created_at.desc()).all())
    mid = major_id if major_id in by_id else (m.major_id or (majors[0].id if majors else None))
    major_posts = []
    if mid:
        major_posts = (db.query(Post).filter(Post.school_id == m.school_id, Post.board == "major",
                                             Post.major_id == mid).order_by(Post.created_at.desc()).all())
    return {"info": [post_out(db, p, by_id) for p in info], "major": [post_out(db, p, by_id) for p in major_posts],
            "major_id": mid, "majors": [major_out(x) for x in majors]}


# ── 학교/학과영상 ─────────────────────────────────────────────

@router.get("/videos", dependencies=[Depends(require_feature("videos"))])
def videos(major_id: Optional[int] = None, db: Session = Depends(get_db), m: Member = Depends(current_member)):
    if not m.school_id:
        return {"school": [], "major": [], "majors": []}
    majors = school_majors(db, m.school_id)
    ids = {x.id for x in majors}
    mid = major_id if major_id in ids else (m.major_id or (majors[0].id if majors else None))

    def out(rows):
        return [{"id": v.id, "title": v.title, "url": v.url} for v in rows]

    base = db.query(VideoLink).filter(VideoLink.school_id == m.school_id)
    return {
        "school": out(base.filter(VideoLink.major_id.is_(None)).order_by(VideoLink.order).all()),
        "major": out(base.filter(VideoLink.major_id == mid).order_by(VideoLink.order).all()) if mid else [],
        "major_id": mid, "majors": [major_out(x) for x in majors],
    }


# ── 입학전 공부하기 ────────────────────────────────────────────

def progress_of(db: Session, m: Member, key: str) -> StudyProgress:
    p = db.query(StudyProgress).filter(StudyProgress.member_id == m.id, StudyProgress.content_key == key).first()
    if not p:
        p = StudyProgress(member_id=m.id, content_key=key, math_set=1, solved=[], wrong=[])
        db.add(p)
        db.commit()
        db.refresh(p)
    return p


PREP_DIR = Path(__file__).resolve().parent / "data" / "school_prep"
_PREP = {}


def school_prep(db: Session, m: Member):
    """학교가 추천한 입학 전 준비 학습(2026-12-03, 경북공고 '신입생 학교 안내' Ⅲ 준비 학습).
    app/data/school_prep/<UDJ 학교 번호>.json 이 있는 학교 학생에게만 보인다. 다른 학교는 예전 그대로."""
    if not m.school_id:
        return None
    school = db.get(School, m.school_id)
    uid = school.udj_school_id if school else None
    if not uid:
        return None
    if uid not in _PREP:
        f = PREP_DIR / f"{int(uid)}.json"
        _PREP[uid] = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    return _PREP[uid]


def progress_out(p: StudyProgress) -> dict:
    return {"set": p.math_set, "solved": p.solved or [], "wrong": p.wrong or []}


@router.get("/study")
def study(major_id: Optional[int] = None, content_key: Optional[str] = None,
          db: Session = Depends(get_db), m: Member = Depends(require_student)):
    """학교에 연결된 학생은 학교 학과로, 아직 안 된 학생은 계열(기계·전기…)을 골라 공부한다."""
    out = {"majors": [], "major_id": None, "sets": [], "content_key": None, "content": None, "progress": None}
    out["school_prep"] = school_prep(db, m)
    cs = None
    major = None
    if m.school_id:
        majors = school_majors(db, m.school_id)
        by_id = {x.id: x for x in majors}
        mid = major_id if major_id in by_id else m.major_id
        major = by_id.get(mid)
        out.update(majors=[major_out(x) for x in majors], major_id=mid)
        if major and major.content_key:
            cs = db.get(ContentSet, major.content_key)
    else:
        order = ["mech", "elec", "elcn", "sw"]
        sets = sorted(db.query(ContentSet).all(), key=lambda c: (order.index(c.key) if c.key in order else 99, c.key))
        out["sets"] = [{"key": c.key, "name": c.name} for c in sets]
        cs = db.get(ContentSet, content_key) if content_key else (sets[0] if sets else None)
    # 계열을 아직 안 정한 학과라도 학교가 자격증·취업처를 적었으면 그것은 보여 준다(2026-11-22)
    if cs or (major and (major.certs is not None or major.jobs is not None)):
        f = member_features(db, m)
        c = content_out(cs, major)
        if not f["study_words"]:
            c["words"] = [[]]
        if not f["study_terms"]:
            c["terms"] = [[]]
        if not f["study_certs"]:
            c["certs"], c["jobs"], c["job_cats"] = {}, {}, []
        c["locked"] = [k for k in ("study_words", "study_math", "study_terms", "study_certs") if not f[k]]
        out["content_key"] = cs.key if cs else None
        out["content"] = c
        out["progress"] = progress_out(progress_of(db, m, cs.key)) if cs else {"set": 1, "solved": [], "wrong": []}
    return out


class MathIn(BaseModel):
    action: str          # answer | review | next-set
    set: Optional[int] = None
    index: Optional[int] = None
    key: Optional[str] = None
    correct: Optional[bool] = None


@router.post("/study/{content_key}/math", dependencies=[Depends(require_feature("study_math"))])
def math_progress(content_key: str, p: MathIn, db: Session = Depends(get_db), m: Member = Depends(require_student)):
    if not db.get(ContentSet, content_key):
        raise HTTPException(status_code=404, detail="학습 콘텐츠를 찾을 수 없습니다.")
    prog = progress_of(db, m, content_key)
    solved, wrong = list(prog.solved or []), list(prog.wrong or [])
    total = math_total()
    if p.action == "answer":
        if p.set != prog.math_set or p.index is None or not (0 <= p.index < total):
            raise HTTPException(status_code=400, detail="지금 세트의 문제가 아닙니다.")
        key = f"{p.set}-{p.index}"
        if p.correct:
            if p.index not in solved:
                solved.append(p.index)
        elif key not in wrong:
            wrong.append(key)
    elif p.action == "review":
        if p.key in wrong and p.correct:
            wrong.remove(p.key)
            s, i = (int(x) for x in p.key.split("-"))
            if s == prog.math_set and i not in solved:
                solved.append(i)
    elif p.action == "next-set":
        pending = {int(k.split("-")[1]) for k in wrong if k.startswith(f"{prog.math_set}-")}
        if len([i for i in solved if i not in pending]) < total:
            raise HTTPException(status_code=400, detail=f"{total}문제를 모두 맞혀야 다음 세트가 열립니다.")
        prog.math_set += 1
        solved = []
    else:
        raise HTTPException(status_code=400, detail="알 수 없는 요청입니다.")
    prog.solved, prog.wrong = sorted(solved), wrong
    prog.updated_at = datetime.utcnow()
    db.commit()
    return progress_out(prog)


# ── 3년 플랜 ──────────────────────────────────────────────────

def plan_payload(db: Session, member: Member) -> dict:
    plan = db.get(Plan, member.id)
    events = db.query(PlanEvent).filter(PlanEvent.member_id == member.id).order_by(PlanEvent.date).all()
    done = {d.event_id for d in db.query(SchoolEventDone).filter(SchoolEventDone.member_id == member.id).all()}
    sevents = (db.query(SchoolEvent).filter(SchoolEvent.school_id == member.school_id)
               .order_by(SchoolEvent.date).all()) if member.school_id else []
    return {
        "goal3": plan.goal3 if plan else "", "half": (plan.half if plan else None) or {},
        "months": (plan.months if plan else None) or {}, "weeks": (plan.weeks if plan else None) or {},
        "updated_at": plan.updated_at.isoformat() if plan and plan.updated_at else None,
        "events": [{"id": e.id, "date": e.date.isoformat(), "end": e.end.isoformat() if e.end else None,
                    "text": e.text, "done": bool(e.done), "school": False} for e in events],
        "school_events": [{"id": e.id, "date": e.date.isoformat(), "end": e.end.isoformat() if e.end else None,
                           "text": e.text, "done": e.id in done, "school": True} for e in sevents],
    }


@router.get("/plan", dependencies=[Depends(require_feature("plan"))])
def get_plan(db: Session = Depends(get_db), m: Member = Depends(require_student)):
    return plan_payload(db, m)


class PlanIn(BaseModel):
    goal3: Optional[str] = None
    half: Optional[dict] = None
    months: Optional[dict] = None
    weeks: Optional[dict] = None


def _clean_map(d: dict, max_items: int = 400) -> dict:
    out = {}
    for k, v in list((d or {}).items())[:max_items]:
        v = str(v or "").strip()
        if v:
            out[str(k)[:20]] = v[:500]
    return out


@router.put("/plan", dependencies=[Depends(require_feature("plan"))])
def save_plan(p: PlanIn, db: Session = Depends(get_db), m: Member = Depends(require_student)):
    ensure_school_open(db, m)
    plan = db.get(Plan, m.id) or Plan(member_id=m.id, half={}, months={}, weeks={})
    if plan not in db:
        db.add(plan)
    if p.goal3 is not None:
        plan.goal3 = p.goal3.strip()[:500]
    if p.half is not None:
        plan.half = _clean_map(p.half)
    if p.months is not None:
        plan.months = _clean_map(p.months)
    if p.weeks is not None:
        plan.weeks = _clean_map(p.weeks)
    plan.updated_at = datetime.utcnow()
    db.commit()
    return plan_payload(db, m)


class EventIn(BaseModel):
    date: Optional[str] = None
    end: Optional[str] = None
    text: Optional[str] = None
    done: Optional[bool] = None


@router.post("/plan/events", dependencies=[Depends(require_feature("plan"))])
def add_event(p: EventIn, db: Session = Depends(get_db), m: Member = Depends(require_student)):
    ensure_school_open(db, m)
    d, e = parse_date(p.date), parse_date(p.end)
    if not d:
        raise HTTPException(status_code=400, detail="날짜를 골라주세요.")
    if e and e < d:
        raise HTTPException(status_code=400, detail="끝나는 날이 시작일보다 빠릅니다.")
    db.add(PlanEvent(member_id=m.id, date=d, end=e if e and e != d else None,
                     text=need_text(p.text, "일정 내용", 200)))
    db.commit()
    return plan_payload(db, m)


@router.patch("/plan/events/{event_id}", dependencies=[Depends(require_feature("plan"))])
def edit_event(event_id: int, p: EventIn, db: Session = Depends(get_db), m: Member = Depends(require_student)):
    ev = db.get(PlanEvent, event_id)
    if not ev or ev.member_id != m.id:
        raise HTTPException(status_code=404, detail="일정을 찾을 수 없습니다.")
    if p.text is not None:
        ev.text = need_text(p.text, "일정 내용", 200)
    if p.date is not None:
        ev.date = parse_date(p.date)
    if p.end is not None:
        e = parse_date(p.end)
        ev.end = e if e and e > ev.date else None
    if p.done is not None:
        ev.done = p.done
    db.commit()
    return plan_payload(db, m)


@router.delete("/plan/events/{event_id}", dependencies=[Depends(require_feature("plan"))])
def delete_event(event_id: int, db: Session = Depends(get_db), m: Member = Depends(require_student)):
    ev = db.get(PlanEvent, event_id)
    if not ev or ev.member_id != m.id:
        raise HTTPException(status_code=404, detail="일정을 찾을 수 없습니다.")
    db.delete(ev)
    db.commit()
    return plan_payload(db, m)


@router.post("/plan/school-events/{event_id}/toggle", dependencies=[Depends(require_feature("plan"))])
def toggle_school_event(event_id: int, db: Session = Depends(get_db), m: Member = Depends(require_student)):
    ev = db.get(SchoolEvent, event_id)
    if not ev or ev.school_id != m.school_id:
        raise HTTPException(status_code=404, detail="학교 일정을 찾을 수 없습니다.")
    row = (db.query(SchoolEventDone).filter(SchoolEventDone.member_id == m.id,
                                            SchoolEventDone.event_id == event_id).first())
    if row:
        db.delete(row)
    else:
        db.add(SchoolEventDone(member_id=m.id, event_id=event_id))
    db.commit()
    return plan_payload(db, m)


# ── 학교에 질문하기 ────────────────────────────────────────────

def question_out(q: Question, majors_by_id: dict, student: Optional[Member] = None) -> dict:
    mj = majors_by_id.get(q.major_id) if q.major_id else None
    out = {"id": q.id, "kind": q.kind, "major_id": q.major_id, "major": mj.name if mj else "",
           "title": q.title, "body": q.body, "answer": q.answer or "", "answered_by": q.answered_by or "",
           "answered_at": q.answered_at.isoformat() if q.answered_at else None,
           "created_at": q.created_at.isoformat() if q.created_at else None}
    if student is not None:
        smj = majors_by_id.get(student.major_id)
        out["student"] = {"id": student.id, "name": student.name, "major": smj.name if smj else ""}
    return out


@router.get("/questions", dependencies=[Depends(require_feature("qna"))])
def my_questions(db: Session = Depends(get_db), m: Member = Depends(require_student)):
    by_id = {x.id: x for x in school_majors(db, m.school_id)}
    rows = db.query(Question).filter(Question.member_id == m.id).order_by(Question.created_at.desc()).all()
    return {"questions": [question_out(q, by_id) for q in rows],
            "majors": [major_out(x) for x in by_id.values()], "my_major_id": m.major_id}


class QuestionIn(BaseModel):
    kind: str
    major_id: Optional[int] = None
    title: str
    body: str = ""


@router.post("/questions", dependencies=[Depends(require_feature("qna"))])
def ask(p: QuestionIn, db: Session = Depends(get_db), m: Member = Depends(require_student)):
    ensure_school_open(db, m)
    if not m.school_id:
        raise HTTPException(status_code=400, detail="학교 가입 코드를 먼저 등록하면 학교에 질문할 수 있어요.")
    if p.kind not in ("school", "major"):
        raise HTTPException(status_code=400, detail="질문 종류를 골라주세요.")
    major_id = None
    if p.kind == "major":
        major = db.get(Major, p.major_id or m.major_id or 0)
        if not major or major.school_id != m.school_id:
            raise HTTPException(status_code=400, detail="학과를 골라주세요.")
        major_id = major.id
    q = Question(member_id=m.id, school_id=m.school_id, kind=p.kind, major_id=major_id,
                 title=need_text(p.title, "제목", 200), body=need_text(p.body, "내용", 4000))
    db.add(q)
    db.commit()
    _notify_staff(db, m, q)
    return my_questions(db, m)


def _notify_staff(db: Session, student: Member, q: Question) -> None:
    """새 질문을 볼 수 있는 선생님들 폰에 앱 푸시로 알린다(2027 특성화고신문 안내와 맞춤, 2026-11-19).
    선생님 질문 목록(routes_school.questions)과 같은 범위: 그 학교 선생님 중 '볼 수 있는 학생'이
    전체 학과이거나 이 학생의 학과인 사람. 누르면 앱의 질문 답변 화면(/t/qna)이 열린다."""
    staff = (db.query(Member)
             .filter(Member.role == "teacher", Member.school_id == student.school_id,
                     Member.is_active.is_(True))
             .all())
    ids = [t.id for t in staff if not t.scope_major_id or t.scope_major_id == student.major_id]
    push.send_to_members_later(ids, f"새 질문: {q.title[:60]}", f"{student.name} 학생이 학교에 질문했어요",
                               {"route": "/t/qna", "question_id": str(q.id)})


@router.delete("/questions/{qid}", dependencies=[Depends(require_feature("qna"))])
def delete_question(qid: int, db: Session = Depends(get_db), m: Member = Depends(require_student)):
    q = db.get(Question, qid)
    if not q or q.member_id != m.id:
        raise HTTPException(status_code=404, detail="질문을 찾을 수 없습니다.")
    if q.answer:
        raise HTTPException(status_code=400, detail="답변이 달린 질문은 지울 수 없습니다.")
    db.delete(q)
    db.commit()
    return my_questions(db, m)
