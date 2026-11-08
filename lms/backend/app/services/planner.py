"""개인 학습 계획 자동 생성.

남은 필수 차시를 마감이 가까운 수강부터 줄 세우고, 하루 학습 시간(분)에 맞춰 날짜에 나눠 담는다.
마감 안에 다 못 담으면 계획 메모에 '하루 n분이 필요합니다'라고 알려 준다.
"""

import math
from datetime import date, datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import select

from ..core.db import utcnow
from ..models import (Course, Curriculum, Enrollment, LearningPlan, LearningPlanItem,
                      Lesson)
from .progress import course_progress, lesson_duration

KST = ZoneInfo("Asia/Seoul")


def remaining_lessons(db, user_id: int):
    """[(마감, 강의, 차시, 남은 분)] — 마감 순."""
    out = []
    seen = set()
    ens = db.scalars(select(Enrollment).where(Enrollment.user_id == user_id,
                                              Enrollment.status.in_(("not_started", "in_progress")))).all()
    far = datetime(2999, 1, 1, tzinfo=KST)
    for e in sorted(ens, key=lambda x: x.due_at or far):
        courses = ([it.course for it in db.get(Curriculum, e.curriculum_id).items if it.required]
                   if e.curriculum_id else [db.get(Course, e.course_id)])
        for c in courses:
            if c is None or c.id in seen:
                continue
            seen.add(c.id)
            prog = course_progress(db, user_id, c)
            for l in c.lessons:
                if l.id in prog["remaining_required"]:
                    secs = lesson_duration(db, l) or 600
                    left = secs * (1 - prog["lessons"].get(l.id, 0))
                    out.append((e.due_at, c, l, max(5, math.ceil(left / 60))))
    return out


def build_plan(db, p, daily_minutes: int, target: Optional[date], weekdays_only: bool, use_ai_note: bool) -> LearningPlan:
    for old in db.scalars(select(LearningPlan).where(LearningPlan.user_id == p.id, LearningPlan.active.is_(True))):
        old.active = False
    rest = remaining_lessons(db, p.id)
    today = datetime.now(KST).date()
    plan = LearningPlan(user_id=p.id, title="자동 학습 계획", target_date=target, daily_minutes=daily_minutes, source="auto")
    db.add(plan)
    db.flush()
    day, used = today, 0

    def next_day(d):
        d += timedelta(days=1)
        while weekdays_only and d.weekday() >= 5:
            d += timedelta(days=1)
        return d

    if weekdays_only and day.weekday() >= 5:
        day = next_day(day - timedelta(days=1))
    late = []
    for due, c, l, minutes in rest:
        if used and used + minutes > daily_minutes:
            day, used = next_day(day), 0
        db.add(LearningPlanItem(plan_id=plan.id, day=day, lesson_id=l.id, title=f"{c.title} · {l.title}", minutes=minutes))
        used += minutes
        if due and day > due.astimezone(KST).date():
            late.append(c.title)
    total = sum(r[3] for r in rest)
    notes = [f"남은 필수 학습 {len(rest)}개, 약 {total}분."]
    if late:
        dues = [r[0] for r in rest if r[0]]
        days_left = max(1, (min(dues).astimezone(KST).date() - today).days) if dues else None
        need = math.ceil(total / days_left) if days_left else None
        notes.append(f"하루 {daily_minutes}분으로는 마감을 넘깁니다({', '.join(sorted(set(late))[:3])}). "
                     + (f"하루 약 {need}분이 필요합니다." if need else ""))
    if target and day > target:
        notes.append(f"목표일({target})보다 {(day - target).days}일 늦게 끝납니다.")
    if use_ai_note and rest:
        from . import ai
        res = ai.coach(db, db.info.get("tenant"), p.id,
                       {"remaining_lessons": len(rest), "remaining_minutes": total, "daily_minutes": daily_minutes,
                        "late_courses": len(set(late))},
                       "이 학습 계획을 지키기 위한 조언을 짧게 해 주세요.")
        if res.ok:
            notes.append("AI 조언: " + res.data["answer"])
            plan.source = "ai"
    plan.note = "\n".join(notes)
    db.flush()
    return plan
