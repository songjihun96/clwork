"""준비해 데이터 구조.

개발 전달서의 '데이터 구조' 표를 그대로 옮겼다. 계정(비밀번호)은 UDJ 에 있고,
여기는 udj_user_id 로 이어진 회원 정보와 준비해 안의 역할만 둔다.

여러 칸을 JSON 문자열로 둔 것은(3년 플랜 목표, 학습 진도, 콘텐츠 목록 등)
한 덩어리로 읽고 쓰는 값이라 표를 잘게 나눌 이유가 없어서다.
"""

import json
from datetime import datetime

from sqlalchemy import (
    Boolean, Column, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint,
)
from sqlalchemy.types import TypeDecorator

from .database import Base
from .crypto import decrypt, encrypt


class Encrypted(TypeDecorator):
    """연락처·이메일처럼 개인정보인 칸. DB 에는 암호문으로만 남는다."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return encrypt(value) if value else ""

    def process_result_value(self, value, dialect):
        return decrypt(value) if value else ""


class JSONText(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return json.dumps(value if value is not None else None, ensure_ascii=False)

    def process_result_value(self, value, dialect):
        if not value:
            return None
        try:
            return json.loads(value)
        except ValueError:
            return None


# ── 학교 ─────────────────────────────────────────────────────

class School(Base):
    __tablename__ = "schools"

    id = Column(Integer, primary_key=True)
    # UDJ 학교 번호(나이스 수집분). 등록 때 검색해서 고른다. 직접 만든 학교면 비어 있다.
    udj_school_id = Column(Integer, unique=True, nullable=True)
    name = Column(String(80), nullable=False)
    field = Column(String(40), default="")              # 계열(공업·상업 등)
    # 이용 기간 = 이용권 기간. 오늘이 이 안이면 '이용권 결제 완료' 학교다(licensing.license_state)
    period_start = Column(Date, nullable=True)          # 이용 기간
    period_end = Column(Date, nullable=True)
    plan = Column(String(12), default="")               # 이용권 요금제: flat(학교 정액) | per_student(인원제) | ""
    seats = Column(Integer, nullable=True)               # 인원제면 가입할 수 있는 학생 수
    code_prefix = Column(String(3), unique=True, nullable=False)  # 가입 코드 접두어
    # 나이스(학교 기본정보) — kind, address, phone, homepage, coed, foundation
    basic = Column(JSONText, default=dict)
    # 학교알리미(공시 정보) — students, teachers, job_rate, college_rate, dormitory
    disclosure = Column(JSONText, default=dict)
    # 공공데이터에서 받은 원래 값(다시 불러오기 때 되돌릴 값). basic/disclosure 와 같은 모양
    public_snapshot = Column(JSONText, default=dict)
    # 칸별 출처. {"basic.address": {"by": "이름", "at": "2026-11-11"}} 처럼 학교가 고친 칸만 적는다
    edits = Column(JSONText, default=dict)
    public_fetched_at = Column(DateTime, nullable=True)
    neis_codes = Column(JSONText, default=dict)          # {"atpt": "J10", "school": "7530xxx"}
    created_at = Column(DateTime, default=datetime.utcnow)


class Major(Base):
    __tablename__ = "majors"

    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False, index=True)
    name = Column(String(60), nullable=False)
    content_key = Column(String(20), default="")   # 학습 콘텐츠 계열 키. 비면 '준비 중'
    order = Column(Integer, default=0)
    # 학교가 이 학과에 맞게 고친 자격증·취업처(2026-11-22). 비어 있으면(None) 계열 공통 내용을 쓴다.
    # certs = {craft: [...], industrial: [...], engineer: [...]}, jobs = {big: {jobs, where, prep}, ...}
    certs = Column(JSONText, nullable=True, default=None)
    jobs = Column(JSONText, nullable=True, default=None)
    # 누가 언제 고쳤는지 {"certs": {"by": "이름", "at": "2026-11-22"}, "jobs": {...}}
    career_edits = Column(JSONText, default=dict)


class SchoolEvent(Base):
    """학사일정. 학생 3년 플랜 캘린더에 '[학교]' 일정으로 합쳐 보인다."""

    __tablename__ = "school_events"

    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False, index=True)
    date = Column(Date, nullable=False)
    end = Column(Date, nullable=True)
    text = Column(String(120), nullable=False)
    source = Column(String(10), default="neis")      # neis | school
    edited_by = Column(String(60), default="")
    edited_at = Column(DateTime, nullable=True)


# ── 사람 ─────────────────────────────────────────────────────

class Member(Base):
    """준비해 회원. 계정(비밀번호)은 UDJ 에 있고 여기엔 준비해 안의 역할과 소속만 둔다."""

    __tablename__ = "members"

    id = Column(Integer, primary_key=True)
    udj_user_id = Column(Integer, unique=True, nullable=False, index=True)
    email = Column(Encrypted, nullable=False)
    email_hash = Column(String(64), unique=True, nullable=False, index=True)
    name = Column(String(60), nullable=False)
    phone = Column(Encrypted, default="")
    role = Column(String(10), nullable=False)        # student | teacher | super
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=True, index=True)
    # 학생
    major_id = Column(Integer, ForeignKey("majors.id"), nullable=True)
    join_code = Column(String(20), default="")
    # 입학 연도(학년 계산용). 비어 있으면 학교 이용 기간으로 정한 신입생 연도를 쓴다(common.entry_year_of)
    entry_year = Column(Integer, nullable=True)
    notify_consent = Column(Boolean, default=False)
    privacy_consent_at = Column(DateTime, nullable=True)
    # 선생님
    is_chief = Column(Boolean, default=False)        # 학교당 1명
    dept = Column(String(60), default="")            # 부서·직책
    scope_major_id = Column(Integer, nullable=True)  # 볼 수 있는 학생. None = 전체 학과
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_login_at = Column(DateTime, nullable=True)
    # 이 시각보다 먼저 발급된 로그인은 모두 무효(비밀번호 변경·재설정, '모든 기기에서 로그아웃'). 2026-11-18
    tokens_after = Column(DateTime, nullable=True)
    # 기수 게시판: 내 글에 댓글이 달리면 알림(앱 푸시·알림함). 학생이 끌 수 있다(2026-11-22)
    board_notify = Column(Boolean, default=True)
    # UDJ 운영자 정지 확인(2026-11-24): 마지막으로 UDJ 에 물은 때와 그 답(막힌 이유, 없으면 '')
    udj_checked_at = Column(DateTime, nullable=True)
    udj_block = Column(String(300), default="")
    # 휴면(2026-11-30 대표님 결정, 개인정보 안내 2027-01-04 시행분): 학교에 연결하지 않은 학생이 1년 동안
    # 이용하지 않으면 휴면으로 바꾸고, 휴면 5년이 지나면 파기한다(app/dormant.py, app/retention.py).
    # last_seen_at = 로그인한 채로 준비해를 쓴 마지막 날(하루 한 번만 적는다. 로그인 토큰이 7일이라
    # last_login_at 만 보면 매일 쓰는 학생도 오래 안 들어온 것처럼 보일 수 있다).
    last_seen_at = Column(DateTime, nullable=True)
    dormant_at = Column(DateTime, nullable=True)          # 휴면으로 바뀐 때. None = 휴면 아님
    dormant_notice_at = Column(DateTime, nullable=True)   # 휴면 30일 전 안내 메일을 보낸 때


class JoinCode(Base):
    __tablename__ = "join_codes"

    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False, index=True)
    code = Column(String(20), unique=True, nullable=False, index=True)
    major_id = Column(Integer, nullable=True)        # None = 전체 학과
    entry_year = Column(Integer, nullable=True)      # 재학생용 코드의 입학 연도. None = 예비 신입생
    # 학교 코드(2026-11-24 사용자 결정): 학교마다 하나만 쓰고 학생이 학과·학년을 고른다(반은 받지 않음).
    # 예전 학과별·학년별 코드(is_school=False)는 켤 때 모두 사용 중지한다.
    is_school = Column(Boolean, default=False)
    expires_on = Column(Date, nullable=True)
    memo = Column(String(120), default="")
    active = Column(Boolean, default=True)
    created_by = Column(String(60), default="")
    created_at = Column(DateTime, default=datetime.utcnow)


class PasswordToken(Base):
    """선생님 초대(비밀번호 설정)와 비밀번호 찾기에 쓰는 일회용 값. 해시만 저장한다."""

    __tablename__ = "password_tokens"

    id = Column(Integer, primary_key=True)
    udj_user_id = Column(Integer, nullable=False, index=True)
    purpose = Column(String(10), nullable=False)     # invite | reset
    token_hash = Column(String(64), nullable=False, index=True)
    attempts = Column(Integer, default=0)
    expires_at = Column(DateTime, nullable=False)
    used = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


# ── 우리학교활용능력1급(차시) ─────────────────────────────────

class Lesson(Base):
    """1~4차시. 모든 학교 공통이며 최종관리자가 관리한다."""

    __tablename__ = "lessons"

    n = Column(Integer, primary_key=True)
    title = Column(String(200), nullable=False)
    minutes = Column(Integer, default=30)
    url = Column(String(300), default="")
    source = Column(String(10), default="youtube")   # youtube | file(올린 영상 파일)
    description = Column(Text, default="")
    topics = Column(JSONText, default=list)
    task = Column(Text, default="")


class StoredFile(Base):
    """첨부파일. owner_kind = lesson | post"""

    __tablename__ = "files"

    id = Column(Integer, primary_key=True)
    owner_kind = Column(String(10), nullable=False)
    owner_id = Column(Integer, nullable=False, index=True)
    name = Column(String(200), nullable=False)
    size = Column(Integer, default=0)
    path = Column(String(300), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class WatchRecord(Base):
    """학생 × 차시: 시청률과 '내용 요약'·'느끼고 깨달은 점 및 실천'."""

    __tablename__ = "watch_records"
    __table_args__ = (UniqueConstraint("member_id", "lesson_n"),)

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False, index=True)
    lesson_n = Column(Integer, nullable=False)
    duration = Column(Integer, default=0)            # 영상 길이(초)
    segments = Column(JSONText, default=list)        # 실제로 재생한 구간 [[시작, 끝], ...]
    rate = Column(Integer, default=0)                # 시청률(%)
    summary = Column(Text, default="")
    reflection = Column(Text, default="")
    submitted_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow)


# ── 입학전 공부하기 ──────────────────────────────────────────

class ContentSet(Base):
    """계열별 학습 콘텐츠 한 벌. 학과가 content_key 로 이어 쓴다."""

    __tablename__ = "content_sets"

    key = Column(String(20), primary_key=True)       # mech, elec, elcn, sw ...
    name = Column(String(40), nullable=False)        # 기계, 전기 ...
    words = Column(JSONText, default=list)           # [[ [영어, 뜻], ... ] 200개씩 단계]
    terms = Column(JSONText, default=list)           # [[ [용어, 설명], ... ] 단계]
    certs = Column(JSONText, default=dict)           # {craft: [], industrial: [], engineer: []}
    jobs = Column(JSONText, default=dict)            # {big: {jobs, where, prep}, ...}
    has_math = Column(Boolean, default=True)
    updated_at = Column(DateTime, default=datetime.utcnow)


class StudyProgress(Base):
    """학생 × 계열: 기초수학 세트, 푼 문제, 틀린 문제(복습)."""

    __tablename__ = "study_progress"
    __table_args__ = (UniqueConstraint("member_id", "content_key"),)

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False, index=True)
    content_key = Column(String(20), nullable=False)
    math_set = Column(Integer, default=1)
    solved = Column(JSONText, default=list)          # 이번 세트에서 맞힌 번호
    wrong = Column(JSONText, default=list)           # 복습 목록 ["세트-번호", ...]
    updated_at = Column(DateTime, default=datetime.utcnow)


# ── 3년 플랜 ─────────────────────────────────────────────────

class Plan(Base):
    __tablename__ = "plans"

    member_id = Column(Integer, ForeignKey("members.id"), primary_key=True)
    goal3 = Column(Text, default="")
    half = Column(JSONText, default=dict)            # {"1g": 학년 목표, "1a": 상반기, "1b": 하반기 ...}
    months = Column(JSONText, default=dict)          # {"2027-03": "..."}
    weeks = Column(JSONText, default=dict)           # {"2027-03-01": "..."} (주 시작 일요일)
    updated_at = Column(DateTime, default=datetime.utcnow)


class PlanEvent(Base):
    __tablename__ = "plan_events"

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False, index=True)
    date = Column(Date, nullable=False)
    end = Column(Date, nullable=True)
    text = Column(String(200), nullable=False)
    done = Column(Boolean, default=False)


class SchoolEventDone(Base):
    """학생이 학교 학사일정에 한 완료 체크. 학교가 일정을 고쳐도 남는다."""

    __tablename__ = "school_event_done"
    __table_args__ = (UniqueConstraint("member_id", "event_id"),)

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False, index=True)
    event_id = Column(Integer, nullable=False)


# ── 소통 ─────────────────────────────────────────────────────

class Question(Base):
    """학교에 질문하기. 질문한 학생 본인과 관리자만 본다."""

    __tablename__ = "questions"

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False, index=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False, index=True)
    kind = Column(String(10), nullable=False)        # school | major
    major_id = Column(Integer, nullable=True)
    title = Column(String(200), nullable=False)
    body = Column(Text, default="")
    answer = Column(Text, default="")
    answered_by = Column(String(60), default="")
    answered_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class Post(Base):
    """공지사항(board=notice)과 학교게시판(board=info 학교정보, board=major 학과별)."""

    __tablename__ = "posts"

    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False, index=True)
    board = Column(String(10), nullable=False)
    major_id = Column(Integer, nullable=True)
    title = Column(String(200), nullable=False)
    body = Column(Text, default="")
    author = Column(String(60), default="")
    author_id = Column(Integer, nullable=True)
    notified = Column(Integer, default=0)            # 알림 메일 받은 사람 수
    created_at = Column(DateTime, default=datetime.utcnow)


class VideoLink(Base):
    """학교 추천 영상(major_id 없음)과 학과별 영상. 각각 10개까지."""

    __tablename__ = "video_links"

    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False, index=True)
    major_id = Column(Integer, nullable=True)
    title = Column(String(200), nullable=False)
    url = Column(String(300), nullable=False)
    order = Column(Integer, default=0)


class PushDevice(Base):
    """앱 푸시 알림을 받을 폰(Firebase 토큰). 앱이 로그인할 때 등록하고 로그아웃할 때 지운다.
    회원을 지울 때 함께 지우지만, 남아 있어도 보낼 때 회원이 없으면 건너뛴다(그래서 FK 를 걸지 않음)."""

    __tablename__ = "push_devices"

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, nullable=False, index=True)
    token = Column(String(512), unique=True, nullable=False)
    platform = Column(String(10), default="")        # ios | android
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)


class DormantMember(Base):
    """휴면 회원의 이름·이메일·휴대폰을 따로 떼어 둔 곳(분리 보관). 휴면이 되면 members 에서는 지우고
    여기로 옮기며, 다시 로그인하면 되돌린다. 회원을 파기할 때 같이 지운다(FK 는 PushDevice 처럼 걸지 않음)."""

    __tablename__ = "dormant_members"

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, unique=True, nullable=False, index=True)
    name = Column(Encrypted, default="")
    email = Column(Encrypted, default="")
    phone = Column(Encrypted, default="")
    moved_at = Column(DateTime, default=datetime.utcnow)


class MailLog(Base):
    __tablename__ = "mail_logs"

    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, nullable=True, index=True)
    kind = Column(String(10), nullable=False)        # notice | board | account | reset
    subject = Column(String(200), default="")
    recipients = Column(Integer, default=0)
    failed = Column(Integer, default=0)
    error = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)


class ConsultRequest(Base):
    __tablename__ = "consult_requests"

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False, index=True)
    school_id = Column(Integer, nullable=True)
    topic = Column(String(60), default="")
    memo = Column(Text, default="")
    status = Column(String(10), default="신청")       # 신청 | 상담 예정 | 상담 완료
    created_at = Column(DateTime, default=datetime.utcnow)


class AccessLog(Base):
    """개인정보 접속 기록. 선생님·관리자가 학생 자료를 볼 때 남긴다."""

    __tablename__ = "access_logs"

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, nullable=False, index=True)
    action = Column(String(60), nullable=False)
    target = Column(String(120), default="")
    ip = Column(String(60), default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


# ── 이용권 ───────────────────────────────────────────────────

class Setting(Base):
    """최종관리자가 바꾸는 운영 설정(이용권 가격·기간, 무료/이용권 회원 기능)."""

    __tablename__ = "settings"

    key = Column(String(40), primary_key=True)
    value = Column(JSONText, default=dict)
    updated_by = Column(String(60), default="")
    updated_at = Column(DateTime, default=datetime.utcnow)


class LicenseApplication(Base):
    """학교 이용권 신청. 사이트에서 받고, 운영사가 전화로 연락해 무통장 입금을 받은 뒤 개통한다."""

    __tablename__ = "license_applications"

    id = Column(Integer, primary_key=True)
    udj_school_id = Column(Integer, nullable=True)       # 학교 검색으로 고른 경우
    school_id = Column(Integer, nullable=True)           # 이미 준비해에 있는 학교(연장) 또는 개통 뒤 연결
    school_name = Column(String(80), nullable=False)
    region = Column(String(40), default="")
    contact_name = Column(String(60), nullable=False)
    contact_title = Column(String(60), default="")       # 부서·직책
    contact_phone = Column(Encrypted, nullable=False)
    contact_email = Column(Encrypted, default="")
    plan = Column(String(12), nullable=False)            # flat | per_student
    students = Column(Integer, nullable=True)            # 인원제 신청 인원
    start_wish = Column(Date, nullable=True)
    amount = Column(Integer, default=0)                  # 신청 때 가격으로 계산한 금액(원)
    memo = Column(Text, default="")
    status = Column(String(12), default="received")      # received | contacted | paid | done | cancelled
    admin_note = Column(Text, default="")
    handled_by = Column(String(60), default="")
    applicant_id = Column(Integer, nullable=True)        # 로그인한 선생님이 낸 연장 신청이면 그 회원
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow)


class RateEvent(Base):
    """횟수 제한(비밀번호 맞히기·문자 폭탄·가입 코드 맞히기 방지)에 쓰는 짧은 기록(2026-11-18).
    gunicorn 워커가 둘이라 메모리가 아니라 DB 에 센다. 이메일·IP 는 해시만 두고 하루 지나면 지운다."""

    __tablename__ = "rate_events"

    id = Column(Integer, primary_key=True)
    bucket = Column(String(24), nullable=False)
    key_hash = Column(String(64), nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class PhoneProof(Base):
    """준비해 서버를 거쳐 휴대폰 인증을 마친 기록(2026-11-18). 가입은 UDJ 가 인증 토큰을 직접 확인하지만,
    학교 연결·연락처 변경처럼 준비해 안에서 끝나는 일은 이 기록으로 '인증한 번호'인지 확인한다. 10분 뒤 쓸 수 없다."""

    __tablename__ = "phone_proofs"

    id = Column(Integer, primary_key=True)
    token_hash = Column(String(64), unique=True, nullable=False)
    phone = Column(Encrypted, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    used = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class DevInquiry(Base):
    """학교 관리자(선생님) → 개발자 '개발자에게 보내기'(건의·문의·오류 신고, 2026-11-21).
    기록해·우리동네 직업계고와 같은 구조. 최종관리자 화면에서 보고 답한다.
    답장 메일·연락처는 다른 개인정보처럼 암호화해 둔다."""

    __tablename__ = "dev_inquiries"

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=True, index=True)
    name = Column(String(60), default="")
    school_name = Column(String(120), default="")
    reply_email = Column(Encrypted, default="")
    phone = Column(Encrypted, default="")
    category = Column(String(12), nullable=False, default="question")  # suggest / question / bug / etc
    title = Column(String(150), nullable=False)
    body = Column(Text, default="")
    status = Column(String(10), nullable=False, default="new", index=True)  # new / answered / closed
    reply = Column(Text, default="")
    replied_at = Column(DateTime, nullable=True)
    notify_status = Column(String(10), default="")
    reply_mail_status = Column(String(10), default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


# ── 기수 게시판(2026-11-22) ──────────────────────────────────
# 같은 학교·같은 입학 연도(기수) 학생만 본다. scope=cohort 는 기수 전체, scope=major 는 같은 기수·같은 학과.
# 학생 화면에선 모두 익명(글쓴이·익명1·익명2…)이고, 그 학교 선생님은 관리 화면에서 작성자를 볼 수 있다.
# 신고가 REPORT_HIDE 번 쌓이면 자동으로 숨기고, 선생님이 지우거나 되살린다.

class BoardPost(Base):
    __tablename__ = "board_posts"

    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False, index=True)
    entry_year = Column(Integer, nullable=False, index=True)
    scope = Column(String(10), nullable=False)          # cohort | major
    major_id = Column(Integer, nullable=True, index=True)
    category = Column(String(10), nullable=False)       # info(정보공유) | free(자유)
    member_id = Column(Integer, nullable=True, index=True)   # 탈퇴하면 글도 지운다
    title = Column(String(100), nullable=False)
    body = Column(Text, default="")
    like_count = Column(Integer, default=0)
    comment_count = Column(Integer, default=0)
    scrap_count = Column(Integer, default=0)
    view_count = Column(Integer, default=0)             # 조회수(한 사람은 한 번만)
    tag = Column(String(10), default="")                # 말머리: question·info·review·daily
    report_count = Column(Integer, default=0)
    hidden = Column(Boolean, default=False)             # 신고가 쌓여 자동으로 숨김
    deleted_by = Column(String(60), default="")         # 지운 사람(본인이면 '작성자')
    deleted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, nullable=True)


class BoardComment(Base):
    __tablename__ = "board_comments"

    id = Column(Integer, primary_key=True)
    post_id = Column(Integer, ForeignKey("board_posts.id"), nullable=False, index=True)
    member_id = Column(Integer, nullable=True, index=True)
    anon_no = Column(Integer, default=0)                # 0 = 글쓴이, 1·2… = 익명1·익명2(글마다 따로 매긴다)
    parent_id = Column(Integer, nullable=True, index=True)   # 대댓글이면 위 댓글(한 단계만)
    school_id = Column(Integer, nullable=True, index=True)   # 쓴 학생의 학교(선생님 관리 범위)
    body = Column(Text, nullable=False)
    like_count = Column(Integer, default=0)
    report_count = Column(Integer, default=0)
    hidden = Column(Boolean, default=False)
    deleted_by = Column(String(60), default="")
    deleted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class BoardLike(Base):
    __tablename__ = "board_likes"
    __table_args__ = (UniqueConstraint("post_id", "member_id", name="uq_board_like"),)

    id = Column(Integer, primary_key=True)
    post_id = Column(Integer, ForeignKey("board_posts.id"), nullable=False, index=True)
    member_id = Column(Integer, nullable=False, index=True)


class BoardCommentLike(Base):
    __tablename__ = "board_comment_likes"
    __table_args__ = (UniqueConstraint("comment_id", "member_id", name="uq_board_comment_like"),)

    id = Column(Integer, primary_key=True)
    comment_id = Column(Integer, ForeignKey("board_comments.id"), nullable=False, index=True)
    member_id = Column(Integer, nullable=False, index=True)


class BoardScrap(Base):
    __tablename__ = "board_scraps"
    __table_args__ = (UniqueConstraint("post_id", "member_id", name="uq_board_scrap"),)

    id = Column(Integer, primary_key=True)
    post_id = Column(Integer, ForeignKey("board_posts.id"), nullable=False, index=True)
    member_id = Column(Integer, nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class BoardView(Base):
    """조회수를 한 사람에 한 번만 세려고 본 사람을 적어 둔다(글쓴이 본인은 세지 않는다)."""

    __tablename__ = "board_views"
    __table_args__ = (UniqueConstraint("post_id", "member_id", name="uq_board_view"),)

    id = Column(Integer, primary_key=True)
    post_id = Column(Integer, ForeignKey("board_posts.id"), nullable=False, index=True)
    member_id = Column(Integer, nullable=False, index=True)


class BoardReport(Base):
    __tablename__ = "board_reports"
    __table_args__ = (UniqueConstraint("kind", "target_id", "member_id", name="uq_board_report"),)

    id = Column(Integer, primary_key=True)
    kind = Column(String(10), nullable=False)           # post | comment
    target_id = Column(Integer, nullable=False, index=True)
    member_id = Column(Integer, nullable=False, index=True)
    reason = Column(String(20), default="")
    created_at = Column(DateTime, default=datetime.utcnow)


class BoardBlock(Base):
    """학생이 차단한 사람. 차단한 사람의 글·댓글은 내 화면에서 안 보인다(누구인지는 끝까지 모른다)."""

    __tablename__ = "board_blocks"
    __table_args__ = (UniqueConstraint("member_id", "blocked_id", name="uq_board_block"),)

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, nullable=False, index=True)
    blocked_id = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class BoardAlert(Base):
    """알림함: 내 글에 달린 댓글. 앱 푸시와 함께 남겨 웹에서도 본다."""

    __tablename__ = "board_alerts"

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, nullable=False, index=True)
    post_id = Column(Integer, nullable=False)
    comment_id = Column(Integer, nullable=True)
    text = Column(String(200), default="")
    read_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
