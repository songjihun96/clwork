"""출근해 표(2026-12-03, 1차 범위).

사람은 세 갈래다.
  · Member  — 우동직(UDJ) 계정으로 들어오는 학생·선생님·운영자
  · Counselor — 강사잇다 계정으로 들어오는 상담 강사(학생 정보는 하나도 보지 못한다)
학교(School)는 운영자가 연다. 학생은 학교 코드로 들어오고, 선생님은 담당 교사로 등록된 이메일이면 들어온다.
"""

from datetime import datetime

from sqlalchemy import (Boolean, Column, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint)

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


# ── 2·3차 범위(2026-12-06, T-20261206-75e91c) ───────────────────────────
# 새 표만 더한다(위 표의 칸은 그대로). 서버가 켜질 때 main._init_db 의 create_all 이 없는 표만 만든다.
# JSON 칸은 Text 에 json.dumps(ensure_ascii=False) 로 넣는다. 날짜(Date)는 한국 날짜(common.today_kst), DateTime 은 UTC.
# 기능은 settings_flags 의 스위치로 켜고 끈다(기본 꺼짐).


class LifePlan(Base):
    """인생플랜 본문. 학생 1명당 1줄. 준비해 plans 구조에서 상·하반기를 빼고 단계목표 1·3·5년을 둔다."""
    __tablename__ = "life_plans"

    member_id = Column(Integer, ForeignKey("members.id"), primary_key=True)
    life_goal = Column(Text, default="")
    stages = Column(Text, default="{}")               # {"1y": "", "3y": "", "5y": ""}
    months = Column(Text, default="{}")               # {"2027-03": "..."}
    weeks = Column(Text, default="{}")                # {"2027-03-01": "..."} 키는 그 주 월요일(common.monday)
    updated_at = Column(DateTime, default=datetime.utcnow)


class PlanEvent(Base):
    """학생 개인 일정(하루 또는 시작~끝 기간). 달력에서 넣고 지운다."""
    __tablename__ = "plan_events"

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False, index=True)
    start_date = Column(Date, nullable=False, index=True)
    end_date = Column(Date, nullable=True)            # 없으면 하루 일정
    text = Column(String(200), nullable=False)
    done = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class SchoolEvent(Base):
    """담당 선생님이 넣는 학교 일정. 학생 달력에 [학교]로 보인다. 같은 학교 선생님 누구나 고친다."""
    __tablename__ = "school_events"

    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False, index=True)
    start_date = Column(Date, nullable=False, index=True)
    end_date = Column(Date, nullable=True)
    text = Column(String(120), nullable=False)
    source = Column(String(10), default="school")     # school / neis(나중 대비)
    created_by = Column(Integer, nullable=True)       # members.id(FK 없음 — 선생님 계정이 지워져도 일정은 남게)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)


class TeacherQuote(Base):
    """출근길 한마디 선생님 추가분. 그 학교 그 날짜(KST)는 자동 명언 대신 이 글이 나온다. 지우면 자동 명언으로 돌아간다."""
    __tablename__ = "teacher_quotes"
    __table_args__ = (UniqueConstraint("school_id", "show_date"),)

    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False, index=True)
    show_date = Column(Date, nullable=False)
    text = Column(String(300), nullable=False)
    signature = Column(String(60), default="")        # 화면 표시 이름(예: 담당 선생님)
    created_by = Column(Integer, nullable=True)       # members.id
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)


class LaborQuestion(Base):
    """노동법 질문 통계 전용. 누가 물었는지 남지 않게 member_id·질문 원문·AI 답변은 저장하지 않는다.
    학교·주제·때만 남기고, 선생님 통계는 이 줄 수를 센다. 횟수 제한은 rate_events 를 쓴다."""
    __tablename__ = "labor_questions"

    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False, index=True)
    topic = Column(String(30), nullable=False, default="etc")   # labor.py 주제 키
    grounded = Column(Boolean, default=False)         # 공식 근거 찾음 / 못 찾아 1350·게시판 안내
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class VideoView(Base):
    """영상별 '시청해에서 보기'를 누른 학생. 학생 1명당 영상 1번만 센다(다시 누르면 last_at 만 바뀜)."""
    __tablename__ = "video_views"
    __table_args__ = (UniqueConstraint("member_id", "video_key"),)

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False, index=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False, index=True)
    video_key = Column(String(40), nullable=False)    # settings_flags.DEFAULT_VIDEOS 의 key
    first_at = Column(DateTime, default=datetime.utcnow)
    last_at = Column(DateTime, default=datetime.utcnow)


class CoverLetter(Base):
    """이직용 자기소개서(학생 본인만 본다). items 의 키는 resume_categories.KEYS."""
    __tablename__ = "cover_letters"

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False, index=True)
    title = Column(String(120), default="")
    items = Column(Text, default="{}")                # {항목키: 글}
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)


class PushSubscription(Base):
    """웹 푸시 구독(기기 하나에 1줄). 보내다 410/404 가 오면 disabled_at 을 채운다."""
    __tablename__ = "push_subscriptions"
    __table_args__ = (UniqueConstraint("endpoint_hash"),)

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False, index=True)
    endpoint = Column(Text, nullable=False)
    endpoint_hash = Column(String(64), nullable=False)    # sha256 hex
    p256dh = Column(String(200), nullable=False)
    auth = Column(String(100), nullable=False)
    user_agent = Column(String(200), default="")
    fail_count = Column(Integer, default=0)
    disabled_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_ok_at = Column(DateTime, nullable=True)


class NotifyPref(Base):
    """알림 통로 추가 동의(members 에 칸을 더하지 않으려고 따로 둠, 1인 1줄).
    줄이 없으면 push_ok=False·kakao_ok=False 로 본다(지금 동작 그대로). 카카오 번호는 members.phone_enc 를 쓴다."""
    __tablename__ = "notify_prefs"

    member_id = Column(Integer, ForeignKey("members.id"), primary_key=True)
    push_ok = Column(Boolean, default=False)
    kakao_ok = Column(Boolean, default=False)
    kakao_ok_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow)


class MemberConsent(Base):
    """기능별 AI 이용 동의(members 에 칸을 더하지 않으려고 따로 둠, 1인 1줄).
    줄이 없으면 labor_ai_ok=False 로 본다(동의 안 함). 고민 게시판 AI 동의(members.ai_ok)와는 따로 받는다.
    동의를 끄면 labor_ai_ok=False 로 바꾸고 labor_ai_ok_at 은 마지막으로 켠 때를 그대로 둔다."""
    __tablename__ = "member_consents"

    member_id = Column(Integer, ForeignKey("members.id"), primary_key=True)
    labor_ai_ok = Column(Boolean, default=False)      # 노동법 궁금해요: 질문을 AI 로 보내도 된다(학생만)
    labor_ai_ok_at = Column(DateTime, nullable=True)  # 마지막으로 동의한 때(UTC)
    updated_at = Column(DateTime, default=datetime.utcnow)
