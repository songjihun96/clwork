"""'내용 요약'·'느끼고 깨달은 점 및 실천'을 Word(.docx)로 묶는다.

학생은 자기 것을, 선생님은 학생별 또는 볼 수 있는 학생 전체를 한 파일로 받는다.
학생마다 새 쪽에서 시작한다. 글꼴은 한글 PC에 기본으로 있는 '맑은 고딕'.
"""

import io
from typing import Dict, List
from urllib.parse import quote

from docx import Document
from docx.enum.text import WD_BREAK
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from .models import Lesson, Major, Member, School, WatchRecord

FONT = "맑은 고딕"


def _font(run, size=None, bold=False, color=None):
    run.font.name = FONT
    run._element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    if size:
        run.font.size = Pt(size)
    run.bold = bold
    if color:
        run.font.color.rgb = RGBColor.from_string(color)


def _para(doc, text, size=10.5, bold=False, color=None, space_after=4):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(space_after)
    lines = str(text or "").split("\n")
    for i, line in enumerate(lines):
        r = p.add_run(line)
        _font(r, size, bold, color)
        if i < len(lines) - 1:
            r.add_break()
    return p


def _plan_section(db: Session, doc, s: Member) -> None:
    from .models import Plan, PlanEvent

    p = db.get(Plan, s.id)
    half = (p.half if p else None) or {}
    _para(doc, "3년 플랜", 14, True, "1C2B4F", 4)
    _para(doc, "3년 목표", 10.5, True, None, 2)
    _para(doc, (p.goal3 if p and p.goal3 else "(작성하지 않음)"), 10.5, False, None, 10)
    for y in (1, 2, 3):
        _para(doc, f"{y}학년", 11.5, True, "1C2B4F", 2)
        for key, label in (("g", "최종 목표"), ("a", "상반기(3~8월)"), ("b", "하반기(9~2월)")):
            _para(doc, f"{label}: {half.get(f'{y}{key}') or '-'}", 10, False, None, 2)
    months = (p.months if p else None) or {}
    if months:
        _para(doc, "월별 목표", 11.5, True, "1C2B4F", 2)
        for k in sorted(months):
            _para(doc, f"{k[:4]}년 {int(k[5:7])}월: {months[k]}", 10, False, None, 2)
    events = db.query(PlanEvent).filter(PlanEvent.member_id == s.id).order_by(PlanEvent.date).all()
    if events:
        _para(doc, "일정", 11.5, True, "1C2B4F", 2)
        for e in events:
            when = e.date.isoformat() + (f" ~ {e.end.isoformat()}" if e.end else "")
            _para(doc, f"{'☑' if e.done else '☐'} {when}  {e.text}", 10, False, None, 2)


def lessons_docx(db: Session, students: List[Member], school: School, majors: Dict[int, Major],
                 with_plan: bool = False) -> Document:
    lessons = db.query(Lesson).order_by(Lesson.n).all()
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = FONT
    style.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)

    for idx, s in enumerate(students):
        recs = {r.lesson_n: r for r in db.query(WatchRecord).filter(WatchRecord.member_id == s.id).all()}
        if idx:
            doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        major = majors.get(s.major_id)
        _para(doc, "우리학교활용능력1급 · 내용 요약과 느낀 점", 16, True, "1C2B4F", 2)
        _para(doc, f"{school.name if school else ''} {major.name if major else ''} · {s.name}", 11, False, "5A6479", 12)
        for l in lessons:
            r = recs.get(l.n)
            _para(doc, f"{l.n}차시. {l.title}", 12.5, True, "1C2B4F", 2)
            rate = f"시청률 {r.rate}%" if r else "시청 기록 없음"
            when = f" · 제출 {r.submitted_at:%Y-%m-%d}" if r and r.submitted_at else " · 아직 제출하지 않음"
            _para(doc, rate + when, 9.5, False, "5A6479", 6)
            _para(doc, "내용 요약", 10.5, True, None, 2)
            _para(doc, (r.summary if r and r.summary else "(작성하지 않음)"), 10.5, False, None, 8)
            _para(doc, "느끼고 깨달은 점 및 실천", 10.5, True, None, 2)
            _para(doc, (r.reflection if r and r.reflection else "(작성하지 않음)"), 10.5, False, None, 14)
        if with_plan:
            _plan_section(db, doc, s)
    if not students:
        _para(doc, "내려받을 학생이 없습니다.")
    return doc


def docx_response(doc: Document, filename: str) -> StreamingResponse:
    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )
