"""출근해 표(2026-12-03, 1차 범위).

사람은 세 갈래다.
  · Member  — 우동직(UDJ) 계정으로 들어오는 학생·선생님·운영자
  · Counselor — 강사잇다 계정으로 들어오는 상담 강사(학생 정보는 하나도 보지 못한다)
학교(School)는 운영자가 연다. 학생은 학교 코드로 들어오고, 선생님은 담당 교사로 등록된 이메일이면 들어온다.
"""

from datetime import datetime

from sqlalchemy import (Boolean, Column, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint)
from sqlalchemy.orm import object_session

from .database import Base


class School(Base):
    __tablename__ = "schools"

    id = Column(Integer, primary_key=True)
    udj_school_id = Column(Integer, unique=True, nullable=True, index=True)
    name = Column(String(120), nullable=False)
    code = Column(String(12), unique=True, index=True)          # 학생이 넣는 학교 코드
    active = Column(Boolean, default=True)
    # 이용 끝(이 날까지 쓸 수 있다). 졸업 후 1년까지 포함한 날짜를 운영자가 넣는다.
    period_end = Column(Date, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class Member(Base):
    __tablename__ = "members"

    id = Column(Integer, primary_key=True)
    udj_user_id = Column(Integer, unique=True, nullable=False, index=True)
    role = Column(String(10), nullable=False, default="student")   # student / teacher / super / none
    name = Column(String(60), default="")
    email = Column(String(120), default="")
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=True, index=True)
    class_name = Column(String(20), default="")       # 3-2 처럼
    # 학생이 넣는 회사명(2026-12-03 사용자 결정: 학생이 넣고, 학생 본인과 담당 선생님만 본다). 암호화해 둔다.
    company_enc = Column(Text, default="")
    start_date = Column(Date, nullable=True)          # 현장실습 시작일(○주차 계산)
    phone_enc = Column(Text, default="")              # 문자 받을 번호(선택). 암호화
    sms_ok = Column(Boolean, default=False)           # 문자 받기 동의
    email_ok = Column(Boolean, default=True)          # 메일 받기
    ai_ok = Column(Boolean, default=False)            # 고민 게시판 AI 첫 답변(글이 AI 업체로 간다는 동의)
    ai_ok_at = Column(DateTime, nullable=True)
    privacy_ok_at = Column(DateTime, nullable=True)   # 출근해 개인정보 수집·이용 동의(학생 첫 등록 때)
    joined_at = Column(DateTime, nullable=True)       # 학교에 들어온 때
    is_active = Column(Boolean, default=True)
    tokens_after = Column(DateTime, nullable=True)
    udj_checked_at = Column(DateTime, nullable=True)
    udj_block = Column(String(300), default="")
    last_seen_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    # ── 자기소개서·면접 질문 AI 동의(2026-12-06) ──
    # members 표에 칸을 더하지 않고 cover_ai_consents 표에 둔다(DB 협의: 이미 있는 표는 ALTER 하지 않음 →
    # 옛 개발 DB·운영 DB 에서도 따로 마이그레이션 없이 켜진다). 고민 게시판용 ai_ok 와는 따로다.
    # 읽을 때마다 DB 에서 바로 읽는다(캐시 없음). 바꾸면 그 세션에 flush 까지 해 두고, commit 은 부르는 쪽이 한다.
    def _cover_consent(self):
        db = object_session(self)
        if db is None or self.id is None:
            return None
        return db.query(CoverAiConsent).filter(CoverAiConsent.member_id == self.id).first()

    @property
    def cover_ai_ok(self) -> bool:
        c = self._cover_consent()
        return bool(c and c.agreed)

    @cover_ai_ok.setter
    def cover_ai_ok(self, value) -> None:
        db = object_session(self)
        if db is None:
            raise RuntimeError("cover_ai_ok 는 DB 세션에 들어 있는 Member 에서만 바꿀 수 있다")
        if self.id is None:
            db.flush()
        value = bool(value)
        now = datetime.utcnow()
        c = self._cover_consent()
        if c is None:
            if not value:
                return   # 기록 없음 = 동의 안 함
            c = CoverAiConsent(member_id=self.id)
            db.add(c)
        if value and not c.agreed:
            c.agreed, c.agreed_at, c.revoked_at = True, now, None
        elif not value and c.agreed:
            c.agreed, c.revoked_at = False, now
        c.updated_at = now
        db.flush()

    @property
    def cover_ai_ok_at(self):
        """동의한 때(동의 중일 때만). 철회했으면 None."""
        c = self._cover_consent()
        return c.agreed_at if (c and c.agreed) else None

    # 회의 기록의 이름(resume_ai_ok)으로 불러도 같은 값을 쓴다.
    resume_ai_ok = cover_ai_ok
    resume_ai_ok_at = cover_ai_ok_at


class StaffInvite(Base):
    """담당 교사로 등록된 이메일. 이 이메일의 우동직 계정이 로그인하면 그 학교 담당 교사가 된다."""
    __tablename__ = "staff_invites"
    __table_args__ = (UniqueConstraint("school_id", "email"),)

    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False, index=True)
    email = Column(String(120), nullable=False, index=True)
    added_by = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class Counselor(Base):
    __tablename__ = "counselors"

    id = Column(Integer, primary_key=True)
    gangsa_user_id = Column(Integer, unique=True, nullable=False, index=True)
    name = Column(String(60), default="")
    email = Column(String(200), default="")
    certified = Column(Boolean, default=False)        # 강사잇다 인증강사
    blocked = Column(Boolean, default=False)          # 출근해 운영자가 막음
    gangsa_inactive = Column(Boolean, default=False)  # 강사잇다에서 정지·탈퇴
    checked_at = Column(DateTime, nullable=True)
    tokens_after = Column(DateTime, nullable=True)
    last_login_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class WeeklyCheck(Base):
    """한 주 체크. 한 주(월요일 시작)에 하나, 다시 내면 덮어쓴다."""
    __tablename__ = "weekly_checks"
    __table_args__ = (UniqueConstraint("member_id", "week_start"),)

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False, index=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False, index=True)
    week_start = Column(Date, nullable=False, index=True)
    weather = Column(String(1), nullable=False)       # s 맑음 / c 흐림
    score = Column(Integer, nullable=False)           # 1~5 (맑음=좋음, 흐림=나쁨)
    items = Column(Text, default="[]")                # 고른 번호 JSON
    etc_text = Column(Text, default="")
    help = Column(Integer, nullable=True)             # 흐림일 때 0 괜찮아요 / 1 게시판 / 2 선생님께
    submitted_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)


class Alert(Base):
    """선생님께 가는 위험 신호(한 주 체크 조건, 위험한 고민 글)."""
    __tablename__ = "alerts"

    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False, index=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False, index=True)
    source = Column(String(10), nullable=False)       # check / post
    ref_id = Column(Integer, nullable=True)           # weekly_checks.id 또는 posts.id
    reason = Column(Text, default="")
    status = Column(Integer, default=0)               # 0 확인 전 / 1 연락함 / 2 해결
    memo = Column(Text, default="")                   # 상담 메모(선생님만)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow)
    updated_by = Column(Integer, nullable=True)


class Record(Base):
    """기록 3종: work 업무일지 / meeting 회의록 / selfdev 자기개발일지."""
    __tablename__ = "records"

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False, index=True)
    kind = Column(String(10), nullable=False)
    entry_date = Column(Date, nullable=False, index=True)
    content = Column(Text, default="{}")              # {칸 키: 글}
    ncs = Column(Text, default="[]")                  # 고른 NCS 능력 키 JSON
    # 고른 자기소개서 항목 키 JSON(업무일지·자기개발일지만, 회의록은 []). 예전 줄은 NULL 일 수 있다.
    resume_categories = Column(Text, nullable=True, default="[]", server_default="[]")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)


class CoverLetter(Base):
    """학생 자기소개서(이직용, 2026-12-06). 기록해 cover_letters 와 칸이 같다(user_id → member_id).
    본인만 본다. 학교 이용 기간이 끝나도 읽기·내려받기·지우기는 된다. 탈퇴·기간 종료 1년 뒤 retention 이 지운다."""
    __tablename__ = "cover_letters"

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False, index=True)
    title = Column(String(120), default="")
    content = Column(Text, default="{}")              # {항목키: 본문} JSON
    job_category = Column(String(40), default="")     # 기록해 JOB_CATEGORIES 키 또는 ''
    # 지원동기·입사 후 목표의 AI 질문과 학생의 답. {"apply_motive": {"questions": [...], "answers": {...}}, ...}
    question_answers = Column(Text, default="{}")
    # 항목마다 고른 기록 {항목키: [records.id, ...]}(본인 work·selfdev 만). 지운 기록 id 는 읽을 때 건너뛴다.
    picked_records = Column(Text, default="{}")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class InterviewQuestionSet(Base):
    """자기소개서로 만든 예상 면접 질문 묶음. 만들 때마다 한 줄씩 남긴다(기록해와 같음).
    letter_hash 가 지금 글과 다르면 '그 뒤로 자소서가 바뀌었다'고 알린다. 자소서를 지우면 먼저 지운다(FK CASCADE 안 씀)."""
    __tablename__ = "interview_question_sets"

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False, index=True)
    cover_letter_id = Column(Integer, ForeignKey("cover_letters.id"), nullable=False, index=True)
    letter_title = Column(String(120), default="")
    letter_hash = Column(String(64), default="")
    questions_json = Column(Text, default="[]")       # [{"id","category","question","intent","source"}]
    model_name = Column(String(80), default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class CoverAiConsent(Base):
    """자기소개서·면접 질문 AI 외부 전송 동의(고민 게시판 Member.ai_ok 와 따로).
    한 학생에 한 줄. 줄이 없으면 동의 안 함. 철회하면 agreed=False·revoked_at 을 남긴다.
    코드에서는 Member.cover_ai_ok / cover_ai_ok_at 으로 읽고 쓴다."""
    __tablename__ = "cover_ai_consents"

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id"), unique=True, nullable=False, index=True)
    agreed = Column(Boolean, default=False)
    policy_date = Column(String(20), default="")      # 동의 때의 개인정보 처리방침 날짜(넣을 수 있으면)
    agreed_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Post(Base):
    """고민 게시판 글. 비밀글은 없다 — 담당 선생님은 우리 학교 글을 모두 본다."""
    __tablename__ = "posts"

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False, index=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False, index=True)
    title = Column(String(120), nullable=False)
    body = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    # 채택 기준 시각: 처음 올린 때, '답변 다시 받기'를 하면 그때로 바뀐다(3·7·14일을 다시 센다)
    clock_at = Column(DateTime, default=datetime.utcnow)
    adopted_answer_id = Column(Integer, nullable=True)
    adopted_by = Column(String(10), default="")       # student / teacher
    adopted_at = Column(DateTime, nullable=True)
    closed_at = Column(DateTime, nullable=True)       # 14일 미채택 종료
    danger = Column(Boolean, default=False)           # 위험한 내용(선생님께 바로 알림, AI 답변 안 함)
    ai_state = Column(String(10), default="off")      # off 동의 안 함 / wait / done / fail / danger / skip
    ai_answer = Column(Text, default="")
    remind_at = Column(DateTime, nullable=True)       # 3일 채택 알림 보낸 때
    answer_mail_at = Column(DateTime, nullable=True)  # 새 답변 알림 메일 보낸 때(묶어 보내기)
    deleted_at = Column(DateTime, nullable=True)


class Answer(Base):
    __tablename__ = "answers"
    __table_args__ = (UniqueConstraint("post_id", "counselor_id"),)

    id = Column(Integer, primary_key=True)
    post_id = Column(Integer, ForeignKey("posts.id"), nullable=False, index=True)
    counselor_id = Column(Integer, ForeignKey("counselors.id"), nullable=False, index=True)
    body = Column(Text, nullable=False)
    hidden = Column(Boolean, default=False)           # 운영자가 숨김
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)


class TeacherComment(Base):
    """고민 글에 담당 선생님이 남기는 코멘트(2026-12-05 강승구 요청).
    강사 답변이 아니라서 채택 대상이 아니고, 강사 채택 수·인증마크에도 넣지 않는다. 강사 화면에는 보이지 않는다."""
    __tablename__ = "teacher_comments"

    id = Column(Integer, primary_key=True)
    post_id = Column(Integer, ForeignKey("posts.id"), nullable=False, index=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False, index=True)   # 쓴 선생님
    body = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)
    deleted_at = Column(DateTime, nullable=True)


class Reask(Base):
    """학생의 '답변 다시 받기'."""
    __tablename__ = "reasks"

    id = Column(Integer, primary_key=True)
    post_id = Column(Integer, ForeignKey("posts.id"), nullable=False, index=True)
    reasons = Column(Text, default="[]")
    note = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)


class Setting(Base):
    __tablename__ = "settings"

    key = Column(String(60), primary_key=True)
    value = Column(Text, default="")


class JobMark(Base):
    """한 번만 해야 하는 자동 작업(금요일 안내 등). 같은 key 를 두 번 넣지 못해 서버가 여럿이어도 한 번만 한다."""
    __tablename__ = "job_marks"

    key = Column(String(80), primary_key=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class NotifyLog(Base):
    """나간 알림(메일·문자). 받는 사람 주소·번호와 본문은 남기지 않는다."""
    __tablename__ = "notify_logs"

    id = Column(Integer, primary_key=True)
    kind = Column(String(30), nullable=False, index=True)   # check_remind / alert / answer / adopt_remind
    channel = Column(String(6), nullable=False)             # email / sms
    member_id = Column(Integer, nullable=True, index=True)
    ok = Column(Boolean, default=False)
    error = Column(String(300), default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class AccessLog(Base):
    """선생님·운영자가 학생 내용을 볼 때 남기는 기록."""
    __tablename__ = "access_logs"

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, nullable=False, index=True)
    action = Column(String(60), default="")
    target = Column(String(120), default="")
    ip = Column(String(45), default="")
    created_at = Column(DateTime, default=datetime.utcnow)


class RateEvent(Base):
    __tablename__ = "rate_events"

    id = Column(Integer, primary_key=True)
    bucket = Column(String(40), index=True)
    key_hash = Column(String(64), index=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
