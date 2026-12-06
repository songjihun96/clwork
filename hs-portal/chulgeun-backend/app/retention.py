"""보관 기간·탈퇴(개인정보 처리방침 4장과 맞춘다).

  · 학생 탈퇴: 바로 지운다(한 주 체크·기록·고민 글과 거기 달린 답변·알림·알림 발송 기록·회사 이력·
    자기소개서·면접 질문·자기소개서 AI 동의·이력관리 이력서·자기소개서·거기 달린 선생님 코멘트·이력관리 AI 동의·
    학생 정보).
  · 학교 이용 기간이 끝나고 1년이 지나면 그 학교 학생을 같은 방식으로 지운다(그 전에 연장하면 계속 보관).
  · 선생님·운영자 접속 기록 2년, 알림 발송 기록 1년, 로그인 횟수 기록 하루.
  · 2·3차 범위(2026-12-06): 학생 탈퇴·파기 때 인생플랜·개인 일정·영상 누름·이직용 자기소개서·웹 푸시 기기·
    알림 통로 동의·노동법 AI 동의(settings 'labor_ai_ok:<id>')도 함께 지운다.
    학교 단위 표(학교 일정·선생님 한마디·노동법 주제 개수)는 그 학교 학생을 지울 때(이용 끝+1년) 같이 지운다.
  · 노동법 주제 개수는 asked_on(한국 날짜) 2년 지난 줄을 매일 정리에서 지운다.
  · 선생님이 담당에서 빠지면 그 선생님이 쓴 학교 일정·한마디의 created_by 를 NULL 로 비운다(글은 학교 자료로 남김).
    학교 설정에서 뺄 때는 바로, 그 밖의 길(운영자 화면·다시 로그인 때 목록에 없음)은 매일 정리에서 맞춘다.
우동직(UDJ) 계정은 지우지 않는다 — 출근해 안의 기록만 지운다.
"""

from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from .common import today_kst
from .models import (AccessLog, Alert, Answer, CompanyHistory, CoverAiConsent, CoverLetter, InterviewQuestionSet, Member,
                     NotifyLog, Post, RateEvent, Reask, Record, Resume, ResumeAiConsent, ResumeComment,
                     ResumeCoverLetter, School, TeacherComment, WeeklyCheck)
from .models import (LaborQuestion, LifePlan, NotifyPref, PlanEvent, PushSubscription, SchoolEvent, Setting,
                     TeacherQuote, VideoView)

# member_id 를 가진 2·3차 새 표. cover_letters(자기소개서)는 위 purge_member 의 자기소개서 순서(면접 질문 → 자기소개서 →
# AI 동의)로 따로 지우므로 여기 넣지 않는다(FK 순서).
MEMBER_TABLES_P2 = (LifePlan, PlanEvent, VideoView, PushSubscription, NotifyPref)
# school_id 를 가진 학교 단위 2·3차 새 표
SCHOOL_TABLES_P2 = (SchoolEvent, TeacherQuote, LaborQuestion)

KEEP_AFTER_END_DAYS = 365
ACCESS_LOG_DAYS = 730
NOTIFY_LOG_DAYS = 365
LABOR_STATS_DAYS = 730   # 노동법 주제 개수(labor_questions): asked_on 2년 지난 줄은 지운다(db_agreement 4항 기본값, 대표 확인)
# 작성자(created_by)를 남기는 학교 단위 표 — 선생님이 빠지면 created_by 만 비우고 글은 학교 자료로 남긴다
AUTHORED_SCHOOL_TABLES = (SchoolEvent, TeacherQuote)


def detach_teacher(db: Session, member_id: int, school_id: Optional[int] = None) -> int:
    """선생님이 학교 담당에서 빠지거나 탈퇴하면 그 선생님이 쓴 학교 일정·한마디의 created_by 를 NULL 로 비운다.
    글(일정·한마디·서명)은 학생에게 공개된 학교 자료로 남긴다. 비운 줄 수를 돌려준다(커밋은 부르는 쪽)."""
    n = 0
    for T in AUTHORED_SCHOOL_TABLES:
        q = db.query(T).filter(T.created_by == member_id)
        if school_id is not None:
            q = q.filter(T.school_id == school_id)
        n += q.update({T.created_by: None}, synchronize_session=False)
    return n


def detach_orphan_authors(db: Session) -> int:
    """지금 그 학교 담당 선생님이 아닌 created_by 를 모두 비운다(정기 정리).
    담당 목록에서 빠지는 길이 여럿(학교 설정·운영자 화면·다시 로그인할 때 목록에 없음·계정 삭제)이라
    길마다 고치지 않고 하루 한 번 여기서 한꺼번에 맞춘다. 비운 줄 수를 돌려준다(커밋은 부르는 쪽)."""
    teachers = {(sid, mid) for (mid, sid) in
                db.query(Member.id, Member.school_id).filter(Member.role == "teacher", Member.school_id.isnot(None)).all()}
    n = 0
    for T in AUTHORED_SCHOOL_TABLES:
        pairs = db.query(T.school_id, T.created_by).filter(T.created_by.isnot(None)).distinct().all()
        for sid, mid in pairs:
            if (sid, mid) not in teachers:
                n += detach_teacher(db, mid, sid)
    return n


def purge_old_labor_stats(db: Session, today=None) -> int:
    """노동법 주제 개수 중 asked_on 이 2년(730일) 넘게 지난 줄을 지운다. 지운 수를 돌려준다(커밋은 부르는 쪽)."""
    cut = (today or today_kst()) - timedelta(days=LABOR_STATS_DAYS)
    return db.query(LaborQuestion).filter(LaborQuestion.asked_on < cut).delete(synchronize_session=False)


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
    labor_purged = purge_old_labor_stats(db)
    detached = detach_orphan_authors(db)
    db.commit()
    return {"purged": purged, "labor_purged": labor_purged, "detached": detached}
