"""보관 기간·탈퇴(개인정보 처리방침 4장과 맞춘다).

  · 학생 탈퇴: 바로 지운다(한 주 체크·기록·고민 글과 거기 달린 답변·알림·알림 발송 기록·학생 정보).
  · 학교 이용 기간이 끝나고 1년이 지나면 그 학교 학생을 같은 방식으로 지운다(그 전에 연장하면 계속 보관).
  · 선생님·운영자 접속 기록 2년, 알림 발송 기록 1년, 로그인 횟수 기록 하루.
  · 2·3차 범위(2026-12-06): 학생 탈퇴·파기 때 인생플랜·개인 일정·영상 누름·이직용 자기소개서·웹 푸시 기기·
    알림 통로 동의·노동법 AI 동의(settings 'labor_ai_ok:<id>')도 함께 지운다.
    학교 단위 표(학교 일정·선생님 한마디·노동법 주제 개수)는 그 학교 학생을 지울 때(이용 끝+1년) 같이 지운다.
우동직(UDJ) 계정은 지우지 않는다 — 출근해 안의 기록만 지운다.
"""

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from .common import today_kst
from .models import AccessLog, Alert, Answer, Member, NotifyLog, Post, RateEvent, Reask, Record, School, TeacherComment, WeeklyCheck
from .models import (CoverLetter, LaborQuestion, LifePlan, NotifyPref, PlanEvent, PushSubscription, SchoolEvent, Setting,
                     TeacherQuote, VideoView)

# member_id 를 가진 2·3차 새 표
MEMBER_TABLES_P2 = (LifePlan, PlanEvent, VideoView, CoverLetter, PushSubscription, NotifyPref)
# school_id 를 가진 학교 단위 2·3차 새 표
SCHOOL_TABLES_P2 = (SchoolEvent, TeacherQuote, LaborQuestion)

KEEP_AFTER_END_DAYS = 365
ACCESS_LOG_DAYS = 730
NOTIFY_LOG_DAYS = 365


def purge_member(db: Session, m: Member) -> None:
    post_ids = [i for (i,) in db.query(Post.id).filter(Post.member_id == m.id).all()]
    if post_ids:
        db.query(Answer).filter(Answer.post_id.in_(post_ids)).delete(synchronize_session=False)
        db.query(Reask).filter(Reask.post_id.in_(post_ids)).delete(synchronize_session=False)
        db.query(TeacherComment).filter(TeacherComment.post_id.in_(post_ids)).delete(synchronize_session=False)
        db.query(Post).filter(Post.id.in_(post_ids)).delete(synchronize_session=False)
    for model in (Alert, WeeklyCheck, Record, NotifyLog, TeacherComment):   # TeacherComment: 선생님이 쓴 코멘트
        db.query(model).filter(model.member_id == m.id).delete(synchronize_session=False)
    for model in MEMBER_TABLES_P2:
        db.query(model).filter(model.member_id == m.id).delete(synchronize_session=False)
    db.query(Setting).filter(Setting.key == f"labor_ai_ok:{m.id}").delete(synchronize_session=False)
    db.delete(m)
    db.commit()


def purge_school_data(db: Session, school_id: int) -> None:
    """학교 단위 2·3차 표를 지운다(학교 줄 자체는 남긴다 — 학교를 지우는 기능은 아직 없다)."""
    for model in SCHOOL_TABLES_P2:
        db.query(model).filter(model.school_id == school_id).delete(synchronize_session=False)
    db.commit()


def run(db: Session) -> dict:
    cut = today_kst() - timedelta(days=KEEP_AFTER_END_DAYS)
    purged = 0
    for s in db.query(School).filter(School.period_end.isnot(None), School.period_end < cut).all():
        for m in db.query(Member).filter(Member.school_id == s.id, Member.role == "student").all():
            purge_member(db, m)
            purged += 1
        purge_school_data(db, s.id)
    now = datetime.utcnow()
    db.query(AccessLog).filter(AccessLog.created_at < now - timedelta(days=ACCESS_LOG_DAYS)).delete(synchronize_session=False)
    db.query(NotifyLog).filter(NotifyLog.created_at < now - timedelta(days=NOTIFY_LOG_DAYS)).delete(synchronize_session=False)
    db.query(RateEvent).filter(RateEvent.created_at < now - timedelta(days=1)).delete(synchronize_session=False)
    db.commit()
    return {"purged": purged}
