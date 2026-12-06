"""보관 기간·탈퇴(개인정보 처리방침 4장과 맞춘다).

  · 학생 탈퇴: 바로 지운다(한 주 체크·기록·고민 글과 거기 달린 답변·알림·알림 발송 기록·회사 이력·
    자기소개서·면접 질문·자기소개서 AI 동의·이력관리 이력서·자기소개서·거기 달린 선생님 코멘트·이력관리 AI 동의·
    학생 정보).
  · 학교 이용 기간이 끝나고 1년이 지나면 그 학교 학생을 같은 방식으로 지운다(그 전에 연장하면 계속 보관).
  · 선생님·운영자 접속 기록 2년, 알림 발송 기록 1년, 로그인 횟수 기록 하루.
우동직(UDJ) 계정은 지우지 않는다 — 출근해 안의 기록만 지운다.
"""

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from .common import today_kst
from .models import (AccessLog, Alert, Answer, CompanyHistory, CoverAiConsent, CoverLetter, InterviewQuestionSet, Member,
                     NotifyLog, Post, RateEvent, Reask, Record, Resume, ResumeAiConsent, ResumeComment,
                     ResumeCoverLetter, School, TeacherComment, WeeklyCheck)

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
    # 자기소개서: 면접 질문 → 자기소개서 → AI 동의 순(FK 가 가리키는 쪽을 나중에 지운다)
    letter_ids = [i for (i,) in db.query(CoverLetter.id).filter(CoverLetter.member_id == m.id).all()]
    if letter_ids:   # 이 학생 글을 가리키는 묶음은 member_id 가 무엇이든 함께 지운다(FK 남김 방지)
        db.query(InterviewQuestionSet).filter(InterviewQuestionSet.cover_letter_id.in_(letter_ids)).delete(
            synchronize_session=False)
    for model in (InterviewQuestionSet, CoverLetter, CoverAiConsent):
        db.query(model).filter(model.member_id == m.id).delete(synchronize_session=False)
    # 이력관리(2026-12-06): 코멘트(받은 것·쓴 것) → 이력관리 자소서 → 이력서·AI 동의 순서로 지운다(FK ondelete 없음).
    db.query(ResumeComment).filter((ResumeComment.student_member_id == m.id) | (ResumeComment.member_id == m.id)
                                   ).delete(synchronize_session=False)
    for model in (ResumeCoverLetter, Resume, ResumeAiConsent):
        db.query(model).filter(model.member_id == m.id).delete(synchronize_session=False)
    for model in (Alert, WeeklyCheck, Record, NotifyLog, TeacherComment, CompanyHistory):   # TeacherComment: 선생님이 쓴 코멘트
        db.query(model).filter(model.member_id == m.id).delete(synchronize_session=False)
    db.delete(m)
    db.commit()


def run(db: Session) -> dict:
    cut = today_kst() - timedelta(days=KEEP_AFTER_END_DAYS)
    purged = 0
    for s in db.query(School).filter(School.period_end.isnot(None), School.period_end < cut).all():
        for m in db.query(Member).filter(Member.school_id == s.id, Member.role == "student").all():
            purge_member(db, m)
            purged += 1
    now = datetime.utcnow()
    db.query(AccessLog).filter(AccessLog.created_at < now - timedelta(days=ACCESS_LOG_DAYS)).delete(synchronize_session=False)
    db.query(NotifyLog).filter(NotifyLog.created_at < now - timedelta(days=NOTIFY_LOG_DAYS)).delete(synchronize_session=False)
    db.query(RateEvent).filter(RateEvent.created_at < now - timedelta(days=1)).delete(synchronize_session=False)
    db.commit()
    return {"purged": purged}
