"""학교관리자(총괄·일반 선생님) 화면 API.

모든 학생 자료는 students_in_scope() 로 걸러 낸다. 일반 선생님의 '볼 수 있는 학생'을
특정 학과로 정하면 시청 현황·작성 내용·3년 플랜·질문 모두 그 학과 학생만 보인다.
"""

import logging
from datetime import date, datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from . import mailer, push, udj
from .auth import log_access, require_chief, require_staff
from .routes_board import _pending as board_pending
from .common import (
    current_school_year, entry_year_of, grade_label,
    delete_files, major_out, need_email, need_phone, need_text, new_join_code, parse_date, post_out, school_code,
    save_uploads, school_majors, scope_majors, student_in_scope, students_in_scope, valid_url,
)
from .content import CERT_LEVELS, JOB_CATS, career_of, cert_levels_of, guess_content, job_cats_of
from .licensing import school_license_out
from .crypto import lookup_hash
from .database import get_db
from .docs import docx_response, lessons_docx
from .models import (
    ContentSet, DevInquiry, JoinCode, Lesson, MailLog, Major, Member, Post, PushDevice, Question, School,
    SchoolEvent, VideoLink, WatchRecord,
)
from .public_data import fetch_school
from .routes_auth import issue_invite, purge_student
from .routes_student import WATCH_DONE, plan_payload, question_out

router = APIRouter(prefix="/api/school", tags=["school"])


def _major_filter(db: Session, staff: Member, major_id: Optional[int]):
    q = students_in_scope(db, staff)
    if major_id:
        q = q.filter(Member.major_id == major_id)
    return q.order_by(Member.name)


def _majors_by_id(db: Session, staff: Member) -> dict:
    return {x.id: x for x in school_majors(db, staff.school_id)}


@router.get("/context")
def context(db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    """선생님 화면 공통: 학교, 볼 수 있는 학과, 배지 숫자."""
    school = db.get(School, m.school_id)
    majors = scope_majors(db, m)
    student_ids = [s.id for s in students_in_scope(db, m).all()]
    waiting = (db.query(Question).filter(Question.member_id.in_(student_ids or [0]),
                                         Question.answer == "").count())
    return {"school": {"id": school.id, "name": school.name}, "majors": [major_out(x) for x in majors],
            "all_majors": [major_out(x) for x in school_majors(db, m.school_id)],
            "students": len(student_ids), "waiting_questions": waiting,
            "board_pending": board_pending(db, m.school_id)}   # 기수 게시판 확인할 신고(2026-11-22)


# ── 시청 현황 ──────────────────────────────────────────────────

@router.get("/progress")
def progress(major_id: Optional[int] = None, request: Request = None, db: Session = Depends(get_db),
             m: Member = Depends(require_staff)):
    lessons = db.query(Lesson).order_by(Lesson.n).all()
    by_id = _majors_by_id(db, m)
    students = _major_filter(db, m, major_id).all()
    recs = {}
    for r in db.query(WatchRecord).filter(WatchRecord.member_id.in_([s.id for s in students] or [0])).all():
        recs[(r.member_id, r.lesson_n)] = r
    rows = []
    for s in students:
        cells = []
        for l in lessons:
            r = recs.get((s.id, l.n))
            cells.append({"n": l.n, "rate": r.rate if r else 0, "submitted": bool(r and r.submitted_at)})
        rows.append({"id": s.id, "name": s.name, "major": by_id[s.major_id].name if s.major_id in by_id else "",
                     "lessons": cells})
    log_access(db, m, "시청 현황 열람", f"학과 {major_id or '전체'}", request)
    return {"lessons": [{"n": l.n, "title": l.title} for l in lessons], "students": rows, "done_rate": WATCH_DONE}


# ── 회원 관리·가입 코드 ─────────────────────────────────────────

@router.get("/members")
def members(major_id: Optional[int] = None, request: Request = None, db: Session = Depends(get_db),
            m: Member = Depends(require_staff)):
    by_id = _majors_by_id(db, m)
    rows = [{"id": s.id, "name": s.name, "major": by_id[s.major_id].name if s.major_id in by_id else "",
             "phone": s.phone, "email": s.email, "join_code": s.join_code or "",
             "joined_at": s.created_at.isoformat() if s.created_at else None,
             "notify": bool(s.notify_consent), "grade": grade_label(entry_year_of(db, s)),
             "entry_year": entry_year_of(db, s)}
            for s in _major_filter(db, m, major_id).all()]
    log_access(db, m, "회원 목록 열람", f"학과 {major_id or '전체'}", request)
    return rows


class EntryYearIn(BaseModel):
    entry_year: int


@router.put("/members/{student_id}/entry-year")
def set_entry_year(student_id: int, p: EntryYearIn, request: Request = None, db: Session = Depends(get_db),
                   m: Member = Depends(require_staff)):
    """학생의 입학 연도(기수) 고치기 — 유급·전학으로 기수와 실제 학년이 어긋난 학생(사용자 결정 2026-11-23).
    학년 표시·우리 기수 게시판이 이 값을 따른다. 이미 쓴 게시판 글은 쓴 때의 기수에 남는다."""
    s = student_in_scope(db, m, student_id)
    now = current_school_year()
    if not now - 5 <= p.entry_year <= now + 1:
        raise HTTPException(status_code=400, detail=f"입학 연도는 {now - 5}~{now + 1}년 사이로 넣어 주세요.")
    before = entry_year_of(db, s)
    s.entry_year = p.entry_year
    db.commit()
    log_access(db, m, "학생 기수 고침", f"{s.id}: {before}→{p.entry_year}", request)
    return {"id": s.id, "entry_year": s.entry_year, "grade": grade_label(s.entry_year)}


@router.delete("/members/{student_id}")
def remove_member(student_id: int, request: Request = None, db: Session = Depends(get_db),
                  m: Member = Depends(require_staff)):
    """가입한 학생을 준비해에서 지운다(사용자 결정 2026-11-26 — 총괄과 볼 수 있는 학과의 담당 선생님).
    학생 탈퇴와 같다: 준비해 기록(시청·요약·3년 플랜·질문·게시판 글)은 지우고,
    우리동네 직업계고·기록해 계정은 그대로 둔다 — 학교 코드로 다시 가입할 수 있다."""
    s = student_in_scope(db, m, student_id)
    label = f"{s.id}: {s.name}"
    purge_student(db, s)
    log_access(db, m, "가입한 학생 지움", label, request)
    return {"ok": True}


def _code_out(c: JoinCode, by_id: dict, used: int) -> dict:
    return {"id": c.id, "code": c.code, "major_id": c.major_id, "is_school": bool(c.is_school),
            "entry_year": c.entry_year,
            "major": by_id[c.major_id].name if c.major_id in by_id else "전체 학과",
            "target": "학교 코드 (학생이 학과·학년을 고름)" if c.is_school else (grade_label(c.entry_year) if c.entry_year else "예비 신입생"),
            "expires_on": c.expires_on.isoformat() if c.expires_on else None, "memo": c.memo or "",
            "active": bool(c.active), "expired": bool(c.expires_on and date.today() > c.expires_on),
            "created_by": c.created_by or "", "used": used,
            "created_at": c.created_at.isoformat() if c.created_at else None}


@router.get("/codes")
def codes(db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    """학교 코드 하나(2026-11-24 통합). 예전 앱이 읽던 모양 그대로 codes 목록에 학교 코드만 담는다."""
    by_id = _majors_by_id(db, m)
    school = db.get(School, m.school_id)
    jc = school_code(db, school, m.name)
    db.commit()
    used = db.query(Member).filter(Member.school_id == school.id, Member.role == "student").count()
    out = _code_out(jc, by_id, used)
    return {"codes": [out], "code": out, "school": school.name, "prefix": school.code_prefix,
            "can_edit": not m.scope_major_id}


def _need_whole_school(m: Member) -> None:
    if m.scope_major_id:
        raise HTTPException(status_code=403, detail="학교 코드는 학교 전체를 맡은 선생님만 바꿀 수 있어요.")


class CodeIn(BaseModel):
    major_id: Optional[int] = None
    grade: int = 0          # 0 = 예비 신입생(기본), 1~3 = 지금 그 학년인 재학생
    expires_on: Optional[str] = None
    memo: str = ""


@router.post("/codes")
def create_code(p: CodeIn, db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    """예전 '코드 만들기'(학과별·학년별). 2026-11-24 학교 코드 하나로 통합해 더는 만들지 않는다."""
    raise HTTPException(status_code=400, detail="이제 학교 코드 하나만 써요. 학생은 가입할 때 학과·학년을 직접 고릅니다.")


@router.post("/codes/renew")
def renew_code(db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    """학교 코드를 새 코드로 바꾼다(코드가 밖으로 퍼졌을 때). 예전 학교 코드는 바로 막힌다."""
    _need_whole_school(m)
    school = db.get(School, m.school_id)
    jc = school_code(db, school, m.name)
    jc.code = new_join_code(db, school.code_prefix)
    jc.active = True
    jc.created_by = m.name
    db.commit()
    return codes(db, m)


class CodeEdit(BaseModel):
    active: Optional[bool] = None
    expires_on: Optional[str] = None
    memo: Optional[str] = None


@router.patch("/codes/{code_id}")
def edit_code(code_id: int, p: CodeEdit, db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    c = db.get(JoinCode, code_id)
    if not c or c.school_id != m.school_id:
        raise HTTPException(status_code=404, detail="가입 코드를 찾을 수 없습니다.")
    if not c.is_school:
        raise HTTPException(status_code=400, detail="예전 가입 코드는 다시 쓸 수 없어요. 학교 코드를 써 주세요.")
    _need_whole_school(m)
    if p.expires_on:
        exp = parse_date(p.expires_on)
        if exp and exp < date.today():
            raise HTTPException(status_code=400, detail="가입 기한은 오늘 이후로 정해주세요.")
    if p.active is not None:
        c.active = p.active
    if p.expires_on is not None:
        c.expires_on = parse_date(p.expires_on)
    if p.memo is not None:
        c.memo = p.memo.strip()[:120]
    db.commit()
    return codes(db, m)


# ── 내용 요약·느낀 점 ──────────────────────────────────────────

@router.get("/work")
def work(lesson: int = 1, major_id: Optional[int] = None, request: Request = None,
         db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    by_id = _majors_by_id(db, m)
    students = _major_filter(db, m, major_id).all()
    recs = {r.member_id: r for r in db.query(WatchRecord).filter(
        WatchRecord.lesson_n == lesson, WatchRecord.member_id.in_([s.id for s in students] or [0])).all()}
    l = db.get(Lesson, lesson)
    log_access(db, m, "작성 내용 열람", f"{lesson}차시 학과 {major_id or '전체'}", request)
    return {
        "lesson": {"n": l.n, "title": l.title} if l else None,
        "lessons": [{"n": x.n, "title": x.title} for x in db.query(Lesson).order_by(Lesson.n).all()],
        "students": [{
            "id": s.id, "name": s.name, "major": by_id[s.major_id].name if s.major_id in by_id else "",
            "rate": recs[s.id].rate if s.id in recs else 0,
            "summary": recs[s.id].summary if s.id in recs else "",
            "reflection": recs[s.id].reflection if s.id in recs else "",
            "submitted_at": recs[s.id].submitted_at.isoformat() if s.id in recs and recs[s.id].submitted_at else None,
        } for s in students],
    }


@router.get("/work/docx")
def work_docx(student_id: Optional[int] = None, major_id: Optional[int] = None, plan: bool = False,
              request: Request = None, db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    school = db.get(School, m.school_id)
    if student_id:
        students = [student_in_scope(db, m, student_id)]
        name = f"준비해_{students[0].name}_내용요약.docx"
    else:
        students = _major_filter(db, m, major_id).all()
        by_id = _majors_by_id(db, m)
        label = by_id[major_id].name if major_id in by_id else "전체"
        name = f"준비해_{school.name}_{label}_내용요약.docx"
    log_access(db, m, "작성 내용 내려받기", f"학생 {student_id or '여러 명'}", request)
    if plan:
        name = name.replace("_내용요약", "_기록")
    return docx_response(lessons_docx(db, students, school, _majors_by_id(db, m), with_plan=plan), name)


# ── 학생 3년 플랜 ──────────────────────────────────────────────

@router.get("/plans")
def plans(major_id: Optional[int] = None, request: Request = None, db: Session = Depends(get_db),
          m: Member = Depends(require_staff)):
    """학생별 3년·학년 목표와 주간 목표·일정(선생님 주간 보기용)."""
    by_id = _majors_by_id(db, m)
    out = []
    for s in _major_filter(db, m, major_id).all():
        p = plan_payload(db, s)
        out.append({"id": s.id, "name": s.name, "major": by_id[s.major_id].name if s.major_id in by_id else "",
                    "goal3": p["goal3"], "half": p["half"], "weeks": p["weeks"], "events": p["events"],
                    "updated_at": p["updated_at"]})
    log_access(db, m, "3년 플랜 목록 열람", f"학과 {major_id or '전체'}", request)
    return out


@router.get("/students/{student_id}/work")
def student_work(student_id: int, request: Request = None, db: Session = Depends(get_db),
                 m: Member = Depends(require_staff)):
    """한 학생의 1~4차시 시청률·작성 내용(시청 현황 화면의 '작성 내용 보기')."""
    s = student_in_scope(db, m, student_id)
    by_id = _majors_by_id(db, m)
    recs = {r.lesson_n: r for r in db.query(WatchRecord).filter(WatchRecord.member_id == s.id).all()}
    log_access(db, m, "학생 작성 내용 열람", f"학생 {s.id}", request)
    return {"id": s.id, "name": s.name, "major": by_id[s.major_id].name if s.major_id in by_id else "",
            "lessons": [{"n": l.n, "title": l.title, "rate": recs[l.n].rate if l.n in recs else 0,
                         "summary": recs[l.n].summary if l.n in recs else "",
                         "reflection": recs[l.n].reflection if l.n in recs else "",
                         "submitted_at": recs[l.n].submitted_at.isoformat() if l.n in recs and recs[l.n].submitted_at else None}
                        for l in db.query(Lesson).order_by(Lesson.n).all()]}


@router.get("/plans/{student_id}")
def plan_detail(student_id: int, request: Request = None, db: Session = Depends(get_db),
                m: Member = Depends(require_staff)):
    s = student_in_scope(db, m, student_id)
    log_access(db, m, "3년 플랜 열람", f"학생 {s.id}", request)
    by_id = _majors_by_id(db, m)
    return {"student": {"id": s.id, "name": s.name, "major": by_id[s.major_id].name if s.major_id in by_id else ""},
            **plan_payload(db, s)}


# ── 영상 링크 ──────────────────────────────────────────────────

class VideoIn(BaseModel):
    title: str
    url: str


class VideosIn(BaseModel):
    major_id: Optional[int] = None
    items: List[VideoIn]


@router.get("/videos")
def get_videos(major_id: Optional[int] = None, db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    q = db.query(VideoLink).filter(VideoLink.school_id == m.school_id)
    q = q.filter(VideoLink.major_id == major_id) if major_id else q.filter(VideoLink.major_id.is_(None))
    return [{"id": v.id, "title": v.title, "url": v.url} for v in q.order_by(VideoLink.order).all()]


@router.put("/videos")
def put_videos(p: VideosIn, db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    if p.major_id:
        if p.major_id not in {x.id for x in scope_majors(db, m)}:
            raise HTTPException(status_code=403, detail="맡은 학과의 영상만 고칠 수 있습니다.")
    elif m.scope_major_id:
        raise HTTPException(status_code=403, detail="학교 추천 영상은 전체 학과를 맡은 선생님이 고칩니다.")
    if len(p.items) > 10:
        raise HTTPException(status_code=400, detail="영상은 10개까지 등록할 수 있어요.")
    for it in p.items:
        if not it.title.strip() or not valid_url(it.url.strip()):
            raise HTTPException(status_code=400, detail="영상마다 제목과 http(s)로 시작하는 주소를 넣어주세요.")
    q = db.query(VideoLink).filter(VideoLink.school_id == m.school_id)
    q = q.filter(VideoLink.major_id == p.major_id) if p.major_id else q.filter(VideoLink.major_id.is_(None))
    before = {v.url for v in q.all()}
    q.delete(synchronize_session=False)
    added = []
    for i, it in enumerate(p.items):
        url = it.url.strip()[:300]
        db.add(VideoLink(school_id=m.school_id, major_id=p.major_id, title=it.title.strip()[:200],
                         url=url, order=i))
        if url not in before:
            added.append(it.title.strip()[:200])
    db.commit()
    if added:
        _notify_videos(db, m, p.major_id, added)
    return get_videos(p.major_id, db, m)


def _notify_videos(db: Session, m: Member, major_id: Optional[int], titles: List[str]) -> None:
    """새 영상이 올라오면 앱 푸시로 알린다(2027 특성화고신문 안내와 맞춤, 2026-11-19).
    학교 추천 영상은 그 학교 학생 모두에게, 학과 영상은 그 학과 학생에게. 게시판 알림과 같이
    알림 받기에 동의한 학생만. 순서만 바꾸거나 제목만 고친 것(주소가 같은 영상)은 알리지 않는다."""
    q = db.query(Member).filter(Member.role == "student", Member.school_id == m.school_id,
                                Member.is_active.is_(True), Member.notify_consent.is_(True))
    if major_id:
        q = q.filter(Member.major_id == major_id)
    ids = [s.id for s in q.all()]
    if not ids:
        return
    school = db.get(School, m.school_id)
    major = db.get(Major, major_id) if major_id else None
    where = f"{major.name} 영상" if major else "학교 추천 영상"
    body = titles[0][:80] + (f" 외 {len(titles) - 1}개" if len(titles) > 1 else "")
    push.send_to_members_later(ids, f"{school.name} {where}이 올라왔어요", body,
                               {"route": "/videos", "major_id": str(major_id or "")})


# ── 질문 답변 ──────────────────────────────────────────────────

@router.get("/questions")
def questions(db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    by_id = _majors_by_id(db, m)
    students = {s.id: s for s in students_in_scope(db, m).all()}
    rows = (db.query(Question).filter(Question.school_id == m.school_id,
                                      Question.member_id.in_(list(students) or [0]))
            .order_by(Question.created_at.desc()).all())
    return [question_out(q, by_id, students.get(q.member_id)) for q in rows]


class AnswerIn(BaseModel):
    answer: str


@router.post("/questions/{qid}/answer")
def answer(qid: int, p: AnswerIn, db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    q = db.get(Question, qid)
    if not q or q.school_id != m.school_id:
        raise HTTPException(status_code=404, detail="질문을 찾을 수 없습니다.")
    student = student_in_scope(db, m, q.member_id)
    text = need_text(p.answer, "답변", 4000)
    first = not q.answer
    changed = text != (q.answer or "")
    q.answer = text
    q.answered_by = m.name
    q.answered_at = datetime.utcnow()
    db.commit()
    if changed:
        _notify_answer(db, m, q, student, first)
    return questions(db, m)


def _notify_answer(db: Session, m: Member, q: Question, student: Member, first: bool) -> None:
    """질문한 학생에게 답변이 달렸다고 메일과 앱 푸시로 알린다(질문은 본인과 선생님만 보므로 본인에게만)."""
    school = db.get(School, m.school_id)
    what = "답변" if first else "고친 답변"
    push.send_to_members_later([student.id], f"질문에 {what}이 달렸어요",
                               f"'{q.title[:60]}' — {m.name} 선생님",
                               {"route": "/qna", "question_id": str(q.id)})
    if not student.email:
        return
    subject = f"[준비해] {school.name}에서 질문에 {what}을 달았어요"
    body = (f"{student.name}님, '{q.title}' 질문에 {school.name} {m.name} 선생님이 {what}을 달았어요.\n\n"
            f"──────── 답변 ────────\n{q.answer[:3000]}\n──────────────────\n\n"
            f"준비해에서 보기: {mailer.site_url()}/qna\n\n"
            "이 메일은 준비해에서 학교에 질문한 분께 보냅니다.")
    log = MailLog(school_id=m.school_id, kind="answer", subject=q.title[:200], recipients=1)
    db.add(log)
    db.commit()
    mailer.send_many_later(log.id, [student.email], subject, body)


# ── 공지·게시판 ────────────────────────────────────────────────

BOARD_LABEL = {"notice": "공지사항", "info": "학교정보게시판", "major": "학과 게시판"}


def _check_board(db: Session, m: Member, board: str, major_id: Optional[int]) -> Optional[int]:
    if board not in BOARD_LABEL:
        raise HTTPException(status_code=400, detail="게시판을 다시 골라주세요.")
    if board == "major":
        if not major_id or major_id not in {x.id for x in scope_majors(db, m)}:
            raise HTTPException(status_code=403, detail="맡은 학과의 게시판에만 쓸 수 있습니다.")
        return major_id
    return None


@router.get("/posts")
def list_posts(board: str = "notice", major_id: Optional[int] = None, db: Session = Depends(get_db),
               m: Member = Depends(require_staff)):
    q = db.query(Post).filter(Post.school_id == m.school_id, Post.board == board)
    if board == "major":
        q = q.filter(Post.major_id == major_id)
    by_id = _majors_by_id(db, m)
    mails = (db.query(MailLog).filter(MailLog.school_id == m.school_id, MailLog.kind.in_(["notice", "board"]))
             .order_by(MailLog.id.desc()).limit(10).all())
    return {"posts": [post_out(db, p, by_id) for p in q.order_by(Post.created_at.desc()).all()],
            "mails": [{"id": x.id, "subject": x.subject, "recipients": x.recipients, "failed": x.failed,
                       "created_at": x.created_at.isoformat()} for x in mails],
            "mail_ready": mailer.is_ready()}


def _notify(db: Session, m: Member, post: Post) -> None:
    """공지·학교게시판은 그 학교 가입 학생 모두에게, 학과 게시판은 그 학과 학생에게 메일과 앱 푸시로 알린다."""
    q = db.query(Member).filter(Member.role == "student", Member.school_id == m.school_id,
                                Member.is_active.is_(True), Member.notify_consent.is_(True))
    if post.board == "major":
        q = q.filter(Member.major_id == post.major_id)
    members = q.all()
    targets = [s.email for s in members]
    school = db.get(School, m.school_id)
    label = BOARD_LABEL[post.board]
    # 앱 푸시(2026-11-18): 메일과 같은 학생에게. 누르면 공지(또는 게시판) 화면이 열린다.
    route = "/notice" if post.board == "notice" else "/board"
    push.send_to_members_later([s.id for s in members], f"{school.name} {label}", post.title[:100],
                               {"route": route, "post_id": str(post.id)})
    subject = f"[준비해] {school.name} {label}: {post.title}"
    log = MailLog(school_id=m.school_id, kind="notice" if post.board == "notice" else "board",
                  subject=post.title[:200], recipients=len(targets))
    db.add(log)
    post.notified = len(targets)
    db.commit()
    if targets:
        body = (f"{school.name}에서 {label}에 새 글을 올렸습니다.\n\n"
                f"제목: {post.title}\n\n{post.body[:1500]}\n\n"
                f"준비해에서 보기: {mailer.site_url()}/{'notice' if post.board == 'notice' else 'board'}\n\n"
                "이 메일은 준비해 가입 때 알림 받기에 동의한 분께 보냅니다.")
        mailer.send_many_later(log.id, targets, subject, body)


@router.post("/posts")
async def create_post(board: str = Form(...), title: str = Form(...), body: str = Form(""),
                      major_id: Optional[int] = Form(None), notify: bool = Form(True),
                      files: List[UploadFile] = File(default=[]),
                      db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    mid = _check_board(db, m, board, major_id)
    post = Post(school_id=m.school_id, board=board, major_id=mid, title=need_text(title, "제목", 200),
                body=need_text(body, "내용", 20000), author=m.name, author_id=m.id)
    db.add(post)
    db.commit()
    db.refresh(post)
    try:
        await save_uploads(db, "post", post.id, files)
    except HTTPException:
        db.delete(post)
        db.commit()
        raise
    if notify:
        _notify(db, m, post)
    return post_out(db, post, _majors_by_id(db, m))


@router.put("/posts/{post_id}")
async def edit_post(post_id: int, title: str = Form(...), body: str = Form(""),
                    remove_files: str = Form(""), files: List[UploadFile] = File(default=[]),
                    db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    post = db.get(Post, post_id)
    if not post or post.school_id != m.school_id:
        raise HTTPException(status_code=404, detail="글을 찾을 수 없습니다.")
    _check_board(db, m, post.board, post.major_id)
    post.title = need_text(title, "제목", 200)
    post.body = need_text(body, "내용", 20000)
    db.commit()
    ids = [int(x) for x in remove_files.split(",") if x.strip().isdigit()]
    if ids:
        delete_files(db, "post", post.id, ids)
    await save_uploads(db, "post", post.id, files)
    return post_out(db, post, _majors_by_id(db, m))


@router.delete("/posts/{post_id}")
def delete_post(post_id: int, db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    post = db.get(Post, post_id)
    if not post or post.school_id != m.school_id:
        raise HTTPException(status_code=404, detail="글을 찾을 수 없습니다.")
    _check_board(db, m, post.board, post.major_id)
    delete_files(db, "post", post.id)
    db.delete(post)
    db.commit()
    return {"ok": True}


# ── 학교 정보 ──────────────────────────────────────────────────

BASIC_FIELDS = ["kind", "address", "phone", "homepage", "foundation", "coed"]
DISCLOSURE_FIELDS = ["year", "students", "teachers", "job_rate", "college_rate", "dormitory"]


def school_info_out(db: Session, school: School) -> dict:
    majors = school_majors(db, school.id)
    counts = {mj.id: db.query(Member).filter(Member.major_id == mj.id, Member.role == "student").count()
              for mj in majors}
    sets = {c.key: c.name for c in db.query(ContentSet).all()}
    events = db.query(SchoolEvent).filter(SchoolEvent.school_id == school.id).order_by(SchoolEvent.date).all()
    return {
        "id": school.id, "name": school.name, "field": school.field or "",
        "period_start": school.period_start.isoformat() if school.period_start else None,
        "period_end": school.period_end.isoformat() if school.period_end else None,
        "code_prefix": school.code_prefix, "basic": school.basic or {}, "disclosure": school.disclosure or {},
        "edits": school.edits or {},
        "fetched_at": school.public_fetched_at.isoformat() if school.public_fetched_at else None,
        "linked": bool(school.udj_school_id),
        "license": school_license_out(db, school),
        "majors": [{**major_out(x), "students": counts.get(x.id, 0),
                    "content_name": sets.get(x.content_key or "", "")} for x in majors],
        "content_sets": [{"key": k, "name": v} for k, v in sets.items()],
        "events": [{"id": e.id, "date": e.date.isoformat(), "end": e.end.isoformat() if e.end else None,
                    "text": e.text, "source": e.source, "edited_by": e.edited_by or "",
                    "edited_at": e.edited_at.isoformat() if e.edited_at else None} for e in events],
    }


@router.get("/info")
def info(db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    return school_info_out(db, db.get(School, m.school_id))


class InfoIn(BaseModel):
    basic: Optional[dict] = None
    disclosure: Optional[dict] = None


@router.put("/info")
def save_info(p: InfoIn, db: Session = Depends(get_db), m: Member = Depends(require_chief)):
    school = db.get(School, m.school_id)
    edits = dict(school.edits or {})
    stamp = {"by": m.name, "at": date.today().isoformat()}
    for section, fields, incoming in (("basic", BASIC_FIELDS, p.basic), ("disclosure", DISCLOSURE_FIELDS, p.disclosure)):
        if incoming is None:
            continue
        cur = dict(getattr(school, section) or {})
        for f in fields:
            if f in incoming:
                v = str(incoming[f] if incoming[f] is not None else "").strip()[:200]
                if str(cur.get(f, "")) != v:
                    cur[f] = v
                    edits[f"{section}.{f}"] = stamp
        setattr(school, section, cur)
    school.edits = edits
    db.commit()
    return school_info_out(db, school)


class MajorIn(BaseModel):
    id: Optional[int] = None
    name: str
    content_key: str = ""


@router.put("/info/majors")
def save_majors(items: List[MajorIn], db: Session = Depends(get_db), m: Member = Depends(require_chief)):
    """학과 목록을 통째로 저장한다. 가입한 학생이 있는 학과는 지울 수 없다."""
    school = db.get(School, m.school_id)
    keys = {c.key for c in db.query(ContentSet).all()}
    current = {x.id: x for x in school_majors(db, school.id)}
    keep = set()
    names = set()
    for i, it in enumerate(items):
        name = need_text(it.name, "학과 이름", 60)
        if name in names:
            raise HTTPException(status_code=400, detail=f"'{name}' 학과가 두 번 들어 있습니다.")
        names.add(name)
        key = it.content_key if it.content_key in keys else ""
        if it.id and it.id in current:
            mj = current[it.id]
            mj.name, mj.content_key, mj.order = name, key, i
            keep.add(mj.id)
        else:
            db.add(Major(school_id=school.id, name=name, content_key=key, order=i))
    for mid, mj in current.items():
        if mid in keep:
            continue
        if db.query(Member).filter(Member.major_id == mid).first():
            raise HTTPException(status_code=400, detail=f"'{mj.name}'에는 가입한 학생이 있어 지울 수 없습니다.")
        db.delete(mj)
    db.commit()
    return school_info_out(db, school)


# ── 학과별 자격증·취업처(2026-11-22) ─────────────────────────
# 계열 공통 내용(운영자가 관리)을 학교가 학과에 맞게 고친다. 고친 학과만 학생 화면이 학교 내용을 보여 주고,
# '계열 기본으로 되돌리기'를 누르면 다시 공통 내용을 쓴다. 학과 담당 선생님은 그 학과만, 나머지는 모든 학과.

CAREER_LIST_MAX, CAREER_ITEM_MAX, CAREER_TEXT_MAX = 20, 60, 400


def _career_major(db: Session, m: Member, major_id: int) -> Major:
    mj = db.get(Major, major_id)
    if not mj or mj.school_id != m.school_id or (m.scope_major_id and m.scope_major_id != mj.id):
        raise HTTPException(status_code=404, detail="고칠 수 있는 학과가 아닙니다.")
    return mj


def _str_list(v, label: str) -> List[str]:
    if not isinstance(v, list):
        raise HTTPException(status_code=400, detail=f"{label} 목록이 올바르지 않습니다.")
    out, seen = [], set()
    for x in v:
        x = str(x or "").strip()[:CAREER_ITEM_MAX]
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    if len(out) > CAREER_LIST_MAX:
        raise HTTPException(status_code=400, detail=f"{label}은(는) {CAREER_LIST_MAX}개까지 적을 수 있어요.")
    return out


def career_out(db: Session, mj: Major) -> dict:
    cs = db.get(ContentSet, mj.content_key) if mj.content_key else None
    base_certs, base_jobs = career_of(cs, None)
    certs, jobs = career_of(cs, mj)
    return {
        "major": major_out(mj), "content_name": cs.name if cs else "",
        "cert_levels": cert_levels_of(cs) if cs else CERT_LEVELS,
        "job_cats": job_cats_of(cs, {c["key"]: 1 for c in JOB_CATS}),
        "certs": certs, "jobs": {k: v for k, v in jobs.items() if not k.startswith("_")},
        "base": {"certs": base_certs, "jobs": {k: v for k, v in base_jobs.items() if not k.startswith("_")}},
        "custom": {"certs": mj.certs is not None, "jobs": mj.jobs is not None},
        "edits": mj.career_edits or {},
    }


@router.get("/career")
def career_list(db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    out = []
    for mj in scope_majors(db, m):
        cs = db.get(ContentSet, mj.content_key) if mj.content_key else None
        out.append({**major_out(mj), "content_name": cs.name if cs else "",
                    "custom_certs": mj.certs is not None, "custom_jobs": mj.jobs is not None,
                    "edits": mj.career_edits or {}})
    return out


@router.get("/career/{major_id}")
def career_get(major_id: int, db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    return career_out(db, _career_major(db, m, major_id))


class CareerIn(BaseModel):
    # 보내지 않은 칸은 그대로. reset_certs / reset_jobs 를 켜면 계열 기본으로 되돌린다.
    certs: Optional[dict] = None
    jobs: Optional[dict] = None
    reset_certs: bool = False
    reset_jobs: bool = False


@router.put("/career/{major_id}")
def career_save(major_id: int, p: CareerIn, db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    mj = _career_major(db, m, major_id)
    cs = db.get(ContentSet, mj.content_key) if mj.content_key else None
    levels = [c["key"] for c in (cert_levels_of(cs) if cs else CERT_LEVELS)]
    cats = {c["key"] for c in JOB_CATS}
    edits = dict(mj.career_edits or {})
    stamp = {"by": m.name, "at": date.today().isoformat()}
    if p.reset_certs:
        mj.certs = None
        edits.pop("certs", None)
    elif p.certs is not None:
        mj.certs = {k: _str_list(p.certs.get(k, []), "자격증") for k in levels}
        edits["certs"] = stamp
    if p.reset_jobs:
        mj.jobs = None
        edits.pop("jobs", None)
    elif p.jobs is not None:
        jobs = {}
        for k, v in p.jobs.items():
            if k not in cats or not isinstance(v, dict):
                continue
            item = {"jobs": _str_list(v.get("jobs", []), "직업"),
                    "where": str(v.get("where") or "").strip()[:CAREER_TEXT_MAX],
                    "prep": str(v.get("prep") or "").strip()[:CAREER_TEXT_MAX]}
            if item["jobs"] or item["where"]:
                jobs[k] = item
        mj.jobs = jobs
        edits["jobs"] = stamp
    mj.career_edits = edits
    db.commit()
    return career_out(db, mj)


class EventIn(BaseModel):
    date: str
    end: Optional[str] = None
    text: str


@router.post("/info/events")
def add_school_event(p: EventIn, db: Session = Depends(get_db), m: Member = Depends(require_chief)):
    d, e = parse_date(p.date), parse_date(p.end)
    db.add(SchoolEvent(school_id=m.school_id, date=d, end=e if e and e > d else None,
                       text=need_text(p.text, "일정 내용", 120), source="school",
                       edited_by=m.name, edited_at=datetime.utcnow()))
    db.commit()
    return school_info_out(db, db.get(School, m.school_id))


@router.put("/info/events/{event_id}")
def edit_school_event(event_id: int, p: EventIn, db: Session = Depends(get_db), m: Member = Depends(require_chief)):
    ev = db.get(SchoolEvent, event_id)
    if not ev or ev.school_id != m.school_id:
        raise HTTPException(status_code=404, detail="일정을 찾을 수 없습니다.")
    d, e = parse_date(p.date), parse_date(p.end)
    ev.date, ev.end, ev.text = d, (e if e and e > d else None), need_text(p.text, "일정 내용", 120)
    ev.edited_by, ev.edited_at = m.name, datetime.utcnow()
    db.commit()
    return school_info_out(db, db.get(School, m.school_id))


@router.delete("/info/events/{event_id}")
def delete_school_event(event_id: int, db: Session = Depends(get_db), m: Member = Depends(require_chief)):
    ev = db.get(SchoolEvent, event_id)
    if not ev or ev.school_id != m.school_id:
        raise HTTPException(status_code=404, detail="일정을 찾을 수 없습니다.")
    db.delete(ev)
    db.commit()
    return school_info_out(db, db.get(School, m.school_id))


def apply_public(db: Session, school: School, data: dict) -> None:
    """공공데이터 값으로 기본·공시·학사일정을 되돌린다. 학과는 건드리지 않는다.

    학사일정 id 가 바뀌면 학생의 완료 체크가 끊기므로, 같은 날짜·이름인 일정은 그대로 둔다.
    """
    school.basic = data["basic"]
    school.disclosure = data["disclosure"]
    school.public_snapshot = {"basic": data["basic"], "disclosure": data["disclosure"]}
    school.edits = {}
    school.neis_codes = data["codes"]
    school.public_fetched_at = datetime.utcnow()
    if data["schedule"] or data.get("neis_ready"):
        wanted = {(d, n) for d, n in data["schedule"]}
        existing = db.query(SchoolEvent).filter(SchoolEvent.school_id == school.id).all()
        have = set()
        for ev in existing:
            k = (ev.date.isoformat(), ev.text)
            if ev.source == "neis" and k in wanted and not ev.end:
                have.add(k)
            else:
                db.delete(ev)
        for d, n in data["schedule"]:
            if (d, n) not in have:
                db.add(SchoolEvent(school_id=school.id, date=date.fromisoformat(d), text=n, source="neis"))
    db.commit()


@router.post("/info/reload")
def reload_public(db: Session = Depends(get_db), m: Member = Depends(require_chief)):
    school = db.get(School, m.school_id)
    if not school.udj_school_id:
        raise HTTPException(status_code=400, detail="공공데이터와 연결되지 않은 학교입니다. 최종관리자에게 문의해주세요.")
    apply_public(db, school, fetch_school(school.udj_school_id))
    return school_info_out(db, school)


# ── 선생님 계정 ────────────────────────────────────────────────

def teacher_out(db: Session, t: Member, by_id: dict) -> dict:
    return {"id": t.id, "name": t.name, "email": t.email, "phone": t.phone, "dept": t.dept or "",
            "is_chief": bool(t.is_chief), "scope_major_id": t.scope_major_id,
            "scope": by_id[t.scope_major_id].name if t.scope_major_id in by_id else "전체 학과",
            "last_login_at": t.last_login_at.isoformat() if t.last_login_at else None}


@router.get("/teachers")
def teachers(db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    by_id = _majors_by_id(db, m)
    rows = (db.query(Member).filter(Member.school_id == m.school_id, Member.role == "teacher")
            .order_by(Member.is_chief.desc(), Member.name).all())
    return {"teachers": [teacher_out(db, t, by_id) for t in rows], "me": m.id, "is_chief": bool(m.is_chief),
            "majors": [major_out(x) for x in by_id.values()]}


class TeacherIn(BaseModel):
    name: str
    email: str
    phone: str = ""
    dept: str = ""
    scope_major_id: Optional[int] = None


def _spare(m, school_id: Optional[int] = None) -> bool:
    """선생님으로 바꿔도 되는 학생 회원.
    학교에 연결되지 않은 학생(우리동네 직업계고 계정으로 한 번 들어와 본 것뿐)과,
    2026-12-03 사용자 요청("학생 계정도 선생님으로 등록 가능하게")으로 같은 학교 학생도 바꿀 수 있다.
    다른 학교 학생은 그 학교 회원을 빼앗게 되므로 막는다."""
    return bool(m and m.role == "student" and (not m.school_id or (school_id and m.school_id == school_id)))


def _taken_reason(m, school_id: Optional[int]) -> str:
    """선생님으로 바꿀 수 없는 회원일 때 학교 담당자가 알아볼 이유."""
    if m.role == "teacher":
        if school_id and m.school_id == school_id:
            return "이미 우리 학교 선생님으로 등록된 이메일입니다."
        return "다른 학교 선생님으로 등록된 이메일입니다. 다른 이메일을 넣어주세요."
    if m.role == "student":
        return "다른 학교 학생으로 등록된 이메일입니다. 다른 이메일을 넣거나 준비해 운영팀에 문의해주세요."
    return "이미 준비해에서 쓰는 이메일입니다. 다른 이메일을 넣어주세요."


def link_account(db: Session, email: str, name: str, phone: str, school_id: Optional[int] = None) -> tuple:
    """선생님 이메일에 맞는 UDJ 계정을 찾거나 새로 만든다. (profile, 원래 있던 계정인지, 바꿔 쓸 회원)"""
    spare = db.query(Member).filter(Member.email_hash == lookup_hash(email)).first()
    if spare and not _spare(spare, school_id):
        raise HTTPException(status_code=400, detail=_taken_reason(spare, school_id))
    found = udj.lookup(email)
    if found.get("exists"):
        prof = found["profile"]
        other = db.query(Member).filter(Member.udj_user_id == prof["udj_user_id"]).first()
        if other and other is not spare:
            if not _spare(other, school_id):
                raise HTTPException(status_code=400, detail=_taken_reason(other, school_id))
            spare = other
        return prof, True, spare
    import secrets
    # staff_invite: 관리자가 만드는 선생님 계정이라 문자 인증 없이 만든다(선생님은 초대 메일로 비밀번호를 정함).
    # 학생이 스스로 가입할 때(/auth/join)는 휴대폰 인증 토큰이 꼭 있어야 한다(2026-11-18).
    result = udj.create_user({"email": email, "password": secrets.token_urlsafe(24), "name": name, "phone": phone,
                              "staff_invite": True})
    return result["profile"], False, spare


def give_udj_teacher(school: School, t: Member) -> str:
    """준비해 선생님·총괄을 우리동네 직업계고에서도 그 학교 선생님으로(2026-12-03). 안 돼도 준비해 등록은 그대로."""
    try:
        res = udj.ensure_teacher(school.udj_school_id, t.udj_user_id)
    except Exception as e:  # noqa: BLE001 — UDJ 가 잠깐 안 돼도 선생님 등록은 끝나야 한다
        res = f"skip:{e}"
    if res.startswith("skip:"):
        logging.getLogger("readyhae").warning("UDJ 선생님 권한 못 줌 member=%s udj=%s school=%s: %s",
                                              t.id, t.udj_user_id, school.udj_school_id, res)
    return res


def create_teacher(db: Session, school: School, p: TeacherIn, is_chief: bool) -> Member:
    name = need_text(p.name, "이름", 60)
    email = need_email(p.email)
    phone = need_phone(p.phone) if (p.phone or is_chief) else ""
    profile, existed, spare = link_account(db, email, name, phone, school.id)
    t = spare or Member(udj_user_id=profile["udj_user_id"], email_hash="")
    if not spare:
        db.add(t)
    t.email = profile.get("email") or email
    t.email_hash = lookup_hash(t.email)
    t.name, t.phone, t.role, t.school_id, t.major_id = name, phone, "teacher", school.id, None
    # 학생이던 계정이면 학생 전용 값(가입 코드·입학 연도)을 비운다. 학생 때 남긴 기록은 지우지 않는다.
    t.join_code, t.entry_year = "", None
    t.is_chief = is_chief
    t.dept = (p.dept or "").strip()[:60]
    t.scope_major_id = None if is_chief else p.scope_major_id
    db.commit()
    db.refresh(t)
    give_udj_teacher(school, t)
    issue_invite(db, t, school.name, existed)
    return t


@router.post("/teachers")
def add_teacher(p: TeacherIn, db: Session = Depends(get_db), m: Member = Depends(require_chief)):
    if p.scope_major_id and p.scope_major_id not in _majors_by_id(db, m):
        raise HTTPException(status_code=400, detail="볼 수 있는 학과를 다시 골라주세요.")
    create_teacher(db, db.get(School, m.school_id), p, is_chief=False)
    return teachers(db, m)


class TeacherEdit(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    dept: Optional[str] = None
    scope_major_id: Optional[int] = None
    scope_all: Optional[bool] = None


def edit_teacher_record(db: Session, t: Member, p: TeacherEdit, school: School, can_scope: bool) -> None:
    if p.name is not None:
        t.name = need_text(p.name, "이름", 60)
    if p.phone is not None:
        t.phone = need_phone(p.phone) if (p.phone or t.is_chief) else ""
    if p.dept is not None:
        t.dept = p.dept.strip()[:60]
    if can_scope and not t.is_chief:
        if p.scope_all:
            t.scope_major_id = None
        elif p.scope_major_id is not None:
            if p.scope_major_id not in {x.id for x in school_majors(db, school.id)}:
                raise HTTPException(status_code=400, detail="볼 수 있는 학과를 다시 골라주세요.")
            t.scope_major_id = p.scope_major_id
    if p.email is not None and lookup_hash(p.email) != t.email_hash:
        # 로그인 아이디가 바뀐다 → 새 이메일의 계정으로 잇고 비밀번호 설정(로그인 안내) 메일을 보낸다
        email = need_email(p.email)
        profile, existed, spare = link_account(db, email, t.name, t.phone, school.id)
        if spare:
            purge_student(db, spare)
        t.udj_user_id = profile["udj_user_id"]
        t.email = profile.get("email") or email
        t.email_hash = lookup_hash(t.email)
        db.commit()
        give_udj_teacher(school, t)
        issue_invite(db, t, school.name, existed)
    db.commit()


@router.put("/teachers/{teacher_id}")
def edit_teacher(teacher_id: int, p: TeacherEdit, db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    t = db.get(Member, teacher_id)
    if not t or t.school_id != m.school_id or t.role != "teacher":
        raise HTTPException(status_code=404, detail="선생님을 찾을 수 없습니다.")
    if not m.is_chief and t.id != m.id:
        raise HTTPException(status_code=403, detail="일반 선생님은 본인 정보만 고칠 수 있습니다.")
    edit_teacher_record(db, t, p, db.get(School, m.school_id), can_scope=bool(m.is_chief))
    return teachers(db, m)


@router.post("/teachers/{teacher_id}/resend")
def resend_invite(teacher_id: int, db: Session = Depends(get_db), m: Member = Depends(require_chief)):
    t = db.get(Member, teacher_id)
    if not t or t.school_id != m.school_id or t.role != "teacher":
        raise HTTPException(status_code=404, detail="선생님을 찾을 수 없습니다.")
    ok = issue_invite(db, t, db.get(School, m.school_id).name, existing_account=False)
    return {"ok": ok}


@router.delete("/teachers/{teacher_id}")
def delete_teacher(teacher_id: int, db: Session = Depends(get_db), m: Member = Depends(require_chief)):
    t = db.get(Member, teacher_id)
    if not t or t.school_id != m.school_id or t.role != "teacher":
        raise HTTPException(status_code=404, detail="선생님을 찾을 수 없습니다.")
    if t.is_chief:
        raise HTTPException(status_code=400, detail="총괄 선생님은 지울 수 없습니다. 담당자가 바뀌면 최종관리자에게 총괄 지정을 요청해주세요.")
    # 준비해 권한만 없앤다. 우리동네 직업계고 계정은 다른 서비스도 쓰므로 남긴다.
    # 2026-12-01: 학생으로 먼저 들어왔다가 선생님이 된 계정은 시청·학습 기록 등이 남아 있어
    # 회원 행만 지우면 외래 키(study_progress 등) 때문에 500 이 났다(운영실 오류). 그 계정의
    # 준비해 자료를 함께 지운다. 개발자에게 보낸 문의는 운영 기록이라 남기고 보낸 사람 연결만 끊는다.
    db.query(DevInquiry).filter(DevInquiry.member_id == t.id).update(
        {DevInquiry.member_id: None}, synchronize_session=False)
    purge_student(db, t)    # 게시판·시청·학습·플랜·질문·푸시 기기를 지우고 회원 행 삭제(커밋 포함)
    return teachers(db, m)
