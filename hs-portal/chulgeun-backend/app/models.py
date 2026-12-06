"""출근해 표(2026-12-03, 1차 범위).

사람은 세 갈래다.
  · Member  — 우동직(UDJ) 계정으로 들어오는 학생·선생님·운영자
  · Counselor — 강사잇다 계정으로 들어오는 상담 강사(학생 정보는 하나도 보지 못한다)
학교(School)는 운영자가 연다. 학생은 학교 코드로 들어오고, 선생님은 담당 교사로 등록된 이메일이면 들어온다.
"""

from datetime import datetime

from sqlalchemy import (Boolean, Column, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint)

from .database import Base


def _today_kst():
    """common.today_kst(common 이 models 를 불러 오므로 여기서는 늦게 부른다)."""
    from . import common
    return common.today_kst()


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
    # 업종·직무(2026-12-06, 선택): 강사에게 '직업계고 3학년 · 현장실습 3주차 · 제조업'처럼 보여 준다.
    # 업종은 화면 목록(app/jobfields.INDUSTRIES)에서 고른 값, 직무는 짧은 글. 둘 다 40자까지(API 이름 industry·job_role).
    # 강사에게 보낼 때는 board.mask_for_counselor 로 가린다. 학생 본인이 고치고 담당 선생님은 보기만 한다.
    # 예전 줄은 NULL·'' = 미입력(scripts/migrate_add_member_industry.py 로 칸을 더한다).
    industry = Column(String(40), nullable=True, default="", server_default="")
    job_role = Column(String(40), nullable=True, default="", server_default="")
    # 2026-12-06 추가(scripts/migrate_company_history.py 로 운영 DB 에 칸을 더한다).
    # company_enc 는 지우지 않는다 — 회사 이력(CompanyHistory)을 저장할 때마다 '현재' 회사 사본으로 맞춰 둔다(되돌리기·옛 코드용).
    department = Column(String(60), nullable=True, default="", server_default="")   # 학과(평문). 비어 있으면 로그인 때 우동직 값으로 채움
    graduation_year = Column(Integer, nullable=True)  # 졸업 연도. NULL=모름(잠그지 않음). 이 해 1월 1일(KST)부터 학과·반·시작일 잠금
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

    # 자기소개서·면접 질문 AI 동의(2026-12-06)는 members 표·Member 속성에 두지 않고 cover_ai_consents 표(CoverAiConsent)
    # 하나에만 둔다(DB 협의: 이미 있는 표는 ALTER 하지 않음). 읽고 쓰기는 cover_letters.ai_consented / set_ai_consent 로만
    # 한다(정책 날짜·동의/철회 시각을 거기서 함께 기록). 2026-12-06 통합 검토로 Member.cover_ai_ok·resume_ai_ok 속성은 없앴다.


class CompanyHistory(Base):
    """학생의 현장실습·취업 회사 이력(여러 줄, 2026-12-06).
    회사 이름은 members.company_enc 와 같은 방식(crypto.encrypt)으로 암호화한다.
    끝 연도가 NULL 이면 '현재', 시작 연도가 NULL 이면 '시작 모름'. '현재' 줄은 학생마다 하나, 끝<시작 금지는 API 에서 검사한다(DB 제약 없음)."""
    __tablename__ = "company_history"
    __table_args__ = (Index("ix_company_history_member_sort", "member_id", "sort_order"),)

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False, index=True)
    sort_order = Column(Integer, nullable=False, default=0, server_default="0")
    company_enc = Column(Text, nullable=False, default="", server_default="")
    # NULL = 시작 연·월 모름(옮기기 때 현장실습 시작일이 없던 학생, 대표 결정 2026-12-06 "비워 둠").
    # API 로 새로 저장하는 줄은 늘 연·월을 넣는다.
    start_year = Column(Integer, nullable=True)
    start_month = Column(Integer, nullable=True)      # 1~12
    end_year = Column(Integer, nullable=True)         # NULL = 현재
    end_month = Column(Integer, nullable=True)        # 1~12
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)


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
    코드에서는 cover_letters.ai_consented / set_ai_consent 로만 읽고 쓴다(API 응답 이름은 cover_ai_ok)."""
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
    # 2026-12-06: 강사는 채택 전·닫히기 전에만 고치거나 지울 수 있다(board.edit_answer/delete_answer).
    # 지우면 줄을 실제로 지운다(DB 협의 — 스키마 변경 없이 UNIQUE 를 지키면서 다시 쓸 수 있게). 보낸 알림은 그대로.


class TeacherComment(Base):
    """고민 글에 담당 선생님이 남기는 코멘트(2026-12-05 강승구 요청).
    강사 답변이 아니라서 채택 대상이 아니고, 강사 채택 수·인증마크에도 넣지 않는다.
    2026-12-06 대표 결정: 강사 화면(/api/c·강사잇다 창구)에도 작성자 '담당 선생님'으로만 보인다(선생님 이름·학교 빼고,
    본문은 board.mask_for_counselor 로 가림). 다만 12/5에 '강사에게 안 보인다'고 안내했으므로 COMMENT_VISIBLE_FROM
    (UTC ISO 시각, 없으면 2026-12-06 0시) 뒤에 쓴 코멘트만 보이고, 그 앞의 코멘트는 계속 숨긴다(board.counselor_comments)."""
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


# ── 이력관리(2026-12-06) ─────────────────────────────────────
# 새 표 4개만 더한다(기존 표·칸 변경 없음 — members 에 칸을 더하지 않는다). 앱 시작 때 create_all 로 생기고,
# 운영은 scripts/migrate_add_resume_tables.py(s2) 로 미리 만들 수 있다.
# 본문(이력서 전체·자소서 제목·답·코멘트 글)은 crypto.encrypt(CHULGEUN_FIELD_KEY) 로 암호화한다.
# 클래스 이름은 ResumeCoverLetter — 자기소개서 메뉴의 CoverLetter(cover_letters 표)와 다른 표다.
# 지우는 순서(FK ondelete 없음): resume_comments → chulgeun_cover_letters → chulgeun_resumes·resume_ai_consents
# (retention.purge_member).
class Resume(Base):
    """학생 1명당 이력서 1줄. content_enc = 암호화한 JSON(이름·연락처·한 줄 소개·학력·경력·자격증·수상·활동·기술).
    항목 키는 routes_resume.py 상수. shared_at 이 있으면 담당 선생님이 읽기 전용으로 본다(NULL=숨김, 기본)."""
    __tablename__ = "chulgeun_resumes"
    __table_args__ = (UniqueConstraint("member_id", name="uq_resumes_member"),)

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False)
    content_enc = Column(Text, nullable=False, default="", server_default="")
    shared_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)


class ResumeCoverLetter(Base):
    """이력관리 탭의 이직용 자기소개서(학생 1:N, 20개까지 — API 검사). 문항은 resume_questions.py 13개 고정(자유 문항 없음).
    title_enc = 암호화한 제목, content_enc = 암호화한 JSON {"target_company": 글, "answers": {문항키: 글}}.
    고른 기록은 저장하지 않는다(picked_records 칸 없음 — 회의 결정: 운영 표를 처음 만들기 전에 뺌)."""
    __tablename__ = "chulgeun_cover_letters"
    __table_args__ = (Index("ix_chulgeun_cover_letters_member_updated", "member_id", "updated_at"),)

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False)
    title_enc = Column(Text, nullable=False, default="", server_default="")
    content_enc = Column(Text, nullable=False, default="", server_default="")
    ai_drafted_at = Column(DateTime, nullable=True)
    shared_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)


class ResumeComment(Base):
    """담당 선생님 코멘트(이력서·자소서 공용, 고민 글용 teacher_comments 와 따로).
    target_type 'resume'|'cover_letter', section = 자소서 문항 키(빈 값=전체). 선생님 1명이 한 자리(이력서 전체·
    자소서 전체·자소서 문항 하나)에 하나만 단다. 알림(문자·메일)은 보내지 않는다. body 는 암호화.
    학생 탈퇴·보관 만료 때 student_member_id·member_id 둘 다로 지운다."""
    __tablename__ = "resume_comments"
    __table_args__ = (Index("ix_chulgeun_resume_comments_target", "target_type", "target_id"),)

    id = Column(Integer, primary_key=True)
    target_type = Column(String(12), nullable=False)
    target_id = Column(Integer, nullable=False)
    student_member_id = Column(Integer, ForeignKey("members.id"), nullable=False, index=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False, index=True)   # 쓴 선생님
    section = Column(String(40), nullable=True, default="", server_default="")
    body = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)
    deleted_at = Column(DateTime, nullable=True)


class ResumeAiConsent(Base):
    """이력관리 AI 초안 동의(학생 1명당 1줄). 고민 게시판 members.ai_ok 와 따로 받는다.
    agreed_at 이 NULL 이면 동의 안 함(거둔 경우 줄은 남기고 NULL 로 바꾸고 revoked_at 을 남긴다).
    policy_date = 동의 때의 개인정보 처리방침 날짜(비워 둘 수 있음)."""
    __tablename__ = "resume_ai_consents"

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False, unique=True)
    agreed_at = Column(DateTime, nullable=True)
    policy_date = Column(String(20), nullable=True, default="", server_default="")
    revoked_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow)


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
# 이직용 자기소개서는 새 표를 만들지 않고 위의 CoverLetter(cover_letters, 2026-12-06 T-20261206-c89101 운영 배포분)를
# 그대로 쓴다 — 항목별 글은 content({항목키: 본문} JSON) 칸. 'items' 칸은 없다(운영 표에도 없음).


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
    # 물은 한국 날짜(common.today_kst). 시각은 남기지 않는다(created_at 칸 없음, DB 협의). 통계 기간은 이 칸만 본다.
    # 코드가 빠뜨려도 통계에서 사라지지 않게 기본값으로 오늘(KST)을 넣는다. 보관: asked_on 2년 지난 줄은 retention 이 지움.
    asked_on = Column(Date, nullable=False, index=True, default=_today_kst)


class VideoView(Base):
    """영상별 '시청해에서 보기'를 누른 학생. 학생 1명당 영상 1번만 센다(다시 누르면 last_at 만 바뀜).
    학교 칸은 두지 않는다 — 선생님 통계는 members.school_id(지금 학교)와 이어 센다(DB 협의).
    운영에는 아직 이 표가 없어 정의만 바꾼다. 예전 개발용 SQLite 에 school_id 칸이 있는 표가 남아 있으면 그 파일을 새로 만든다."""
    __tablename__ = "video_views"
    __table_args__ = (UniqueConstraint("member_id", "video_key"),)

    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False, index=True)
    video_key = Column(String(40), nullable=False)    # settings_flags.DEFAULT_VIDEOS 의 key
    first_at = Column(DateTime, default=datetime.utcnow)
    last_at = Column(DateTime, default=datetime.utcnow)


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
    # 노동법 AI 동의(고민 게시판 동의 members.ai_ok 와 따로 받는다). 선생님은 쓰지 않는다.
    labor_ai_ok = Column(Boolean, default=False)
    labor_ai_ok_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow)
