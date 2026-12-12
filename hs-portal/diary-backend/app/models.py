"""기록해 자체 데이터 모델.

계정의 원본은 UDJ 다. 이곳의 User 는 그 사본이며, 로그인할 때마다 UDJ 에서
받은 값으로 갱신된다. 비밀번호 해시는 두지 않는다 — 한 곳에만 있어야
비밀번호를 바꿨을 때 어긋나지 않는다.
"""

import enum
from datetime import date, datetime

from sqlalchemy import (
    Boolean, Column, Date, DateTime, Enum, ForeignKey, Index, Integer, String, Text,
    UniqueConstraint,
)
from sqlalchemy.orm import object_session, relationship

from .database import Base


class Role(str, enum.Enum):
    student = "student"
    teacher = "teacher"
    school = "school"
    admin = "admin"


class OrderStatus(str, enum.Enum):
    pending = "pending"
    paid = "paid"
    approved = "approved"
    rejected = "rejected"
    expired = "expired"


ORDER_STATUS_LABEL = {
    "pending": "입금 대기",
    "paid": "입금 확인",
    "approved": "승인 완료",
    "rejected": "거절·환불",
    "expired": "기간 만료",
}


class User(Base):
    """UDJ 계정의 사본.

    udj_user_id 가 진짜 식별자다. 이메일은 바뀔 수 있으므로 기준으로 삼지 않는다.
    소속(학교·담당 교사·학급)은 로그인할 때마다 새로 받아 덮어쓴다. 그래야 UDJ
    에서 재학생 인증을 받거나 학년이 바뀌어도 여기 자동으로 반영된다.
    """

    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    udj_user_id = Column(Integer, unique=True, nullable=False, index=True)
    email = Column(String(120), nullable=False, index=True)
    name = Column(String(60), default="")
    role = Column(Enum(Role), nullable=False, default=Role.student)

    # UDJ 에서 받아오는 소속 정보
    school_id = Column(Integer, nullable=True, index=True)     # UDJ 의 학교 ID
    school_name = Column(String(120), default="")
    department = Column(String(60), default="")
    grade = Column(Integer, nullable=True)
    verified = Column(Boolean, default=False)                  # 재학생 인증 완료 여부
    teacher_udj_id = Column(Integer, nullable=True, index=True)  # 담당 교사(UDJ ID)
    class_name = Column(String(40), default="")

    # 학년 자동 계산(개인 구매 학생). 학교 소속 학생은 코드·선생님이 학년을 정하므로
    # 이 값이 비어 있다. 개인 학생은 "그 학년도에 몇 학년이었는지"를 한 번 적어 두고,
    # 해마다 3월에 학년도가 바뀌면 거기서 계산한다(로그인할 때마다 +1 하지 않는다).
    grade_base = Column(Integer, nullable=True)        # 기준 학년
    grade_base_year = Column(Integer, nullable=True)   # 기준 학년도(3월 시작)
    school_level = Column(String(10), default="high")  # high / middle

    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_login_at = Column(DateTime, nullable=True)
    # 로그인 횟수(서비스 이용 횟수 통계용). 무엇을 했는지는 담지 않는다.
    login_count = Column(Integer, default=0)

    # 첫 달 무료. 기록해에 처음 들어온 학생에게 가입일부터 1개월(달력 기준)을 준다.
    # end_at 은 **이 시각부터 무료가 아니다**(한국 날짜 자정). 비어 있으면 무료 대상이
    # 아니다 — 정책이 생기기 전 가입자는 비어 있어 예전과 같다.
    # 지금 상태(무료 중/종료/유료 전환)는 저장하지 않고 이 두 값과 결제 기록으로 계산한다
    # (저장해 두면 날짜가 지나도 값이 안 바뀌어 어긋난다).
    free_trial_start_at = Column(DateTime, nullable=True)
    free_trial_end_at = Column(DateTime, nullable=True, index=True)

    # UDJ 운영자 정지 확인(2026-11-24): 마지막으로 UDJ 에 물은 때와 그 답(막힌 이유, 없으면 '')
    udj_checked_at = Column(DateTime, nullable=True)
    udj_block = Column(String(300), default="")
    # 전국·지역 게시판: 내 글에 댓글이 달리면 알림(2026-11-23). 학생이 끌 수 있다.
    community_notify = Column(Boolean, default=True)
    # 준비해 총괄·선생님이라 기록해에서 그 권한으로 보는 학교(UDJ 학교 ID)와 권한(school/teacher), 2026-11-29.
    # 준비해에 못 물을 때 이 값을 쓴다.
    readyhae_chief_school = Column(Integer, nullable=True)
    readyhae_role = Column(String(10), default="")

    def apply_profile(self, p: dict) -> None:
        """UDJ 가 준 프로필로 갱신한다.

        학년·반·학과는 조심해서 다룬다. 학생이 이용권 코드를 넣으면
        코드를 만든 선생님의 반으로 옮겨 담는데, 여기서 UDJ 값으로
        덮어쓰면 다음 로그인 때 되돌아간다.

        그래서 UDJ 가 값을 준 경우에만 바꾼다. UDJ 에 그 정보가 없으면
        (직업계고는 대개 없다) 기록해에서 정한 것을 그대로 둔다.
        """
        self.email = (p.get("email") or "")[:120]
        self.name = (p.get("name") or "")[:60]
        self.role = Role(p.get("role") or "student")
        # UDJ 는 재학생 인증 전인 학생의 학교를 모른다(빈 값). 그 학생이 선생님께 받은
        # 이용권 코드로 기록해에서 학교가 정해졌다면, 빈 값으로 덮어쓰지 않는다 —
        # 덮어쓰면 다음 로그인 때 학교가 사라져 받은 이용권을 못 쓴다.
        if p.get("school_id") or not self.school_id:
            self.school_id = p.get("school_id")
            self.school_name = (p.get("school_name") or "")[:120]
        self.verified = bool(p.get("verified"))
        # 담당 선생님: UDJ 재학생 인증이 있으면 그 선생님. UDJ 가 비워 보내도 학생이 그 선생님이
        # 만든 이용권 코드로 좌석을 받았으면 코드로 이어진 담당을 지킨다(2026-11-29 — 예전에는
        # 다음 로그인 때 지워져 코드로 이어 준 담임이 끊겼다). 좌석을 회수하면 다음 로그인 때 풀린다.
        teacher = p.get("teacher_udj_id")
        if teacher is None and self.teacher_udj_id and self._seat_from_teacher(self.teacher_udj_id):
            teacher = self.teacher_udj_id
        self.teacher_udj_id = teacher
        self.is_active = bool(p.get("is_active", True))

        if p.get("department"):
            self.department = p["department"][:60]
        # 학년을 스스로 관리하는(자동 계산) 개인 학생은 UDJ 값으로 덮지 않는다.
        if p.get("grade") is not None and not self.grade_base_year:
            self.grade = p["grade"]
        if p.get("class_name"):
            self.class_name = p["class_name"][:40]
        # 학교 계정의 학교급(중·고)은 UDJ 가 정한다. 학생의 school_level 은 개인 학생
        # 학년 계산용이라 여기서 건드리지 않는다.
        if self.role == Role.school and p.get("school_level") in ("high", "middle"):
            self.school_level = p["school_level"]
        self.apply_readyhae_chief(p)

    def _seat_from_teacher(self, teacher_udj_id: int) -> bool:
        """이 학생이 그 선생님(UDJ id)에게서 이 학교 좌석을 받았는가(이용권 코드·좌석 배정)."""
        db = object_session(self)
        if db is None or not self.id or not self.school_id:
            return False
        return bool(
            db.query(SeatHolder.id)
            .join(User, User.id == SeatHolder.granted_by)
            .filter(SeatHolder.user_id == self.id, SeatHolder.school_id == self.school_id,
                    User.udj_user_id == teacher_udj_id, User.role == Role.teacher,
                    User.school_id == self.school_id)
            .first()
        )

    def apply_readyhae_chief(self, p: dict) -> None:
        """준비해 권한이 기록해에도 따라간다(2026-11-29 사용자 결정).

        준비해 총괄 → 그 학교의 기록해 학교 관리자, 준비해 선생님 → 그 학교의 기록해 선생님.
        준비해에서 이메일로 넣은 총괄·선생님은 UDJ 에서는 학생(또는 기록해 선생님) 계정이라,
        UDJ 프로필만 따르면 학생 화면이 나왔다. UDJ role 은 그대로 두고 기록해 사본만 바꾼다.
        준비해에서 빠지면 다음 로그인·내 정보 갱신 때 UDJ 값으로 돌아간다.
        UDJ 에서 이미 선생님이면 준비해 총괄일 때만(같은 학교) 학교 관리자로 올리고, 선생님은 그대로 둔다.
        """
        from . import readyhae
        was = self.readyhae_chief_school
        staff = None
        if self.role in (Role.student, Role.teacher):
            staff = readyhae.staff_of(self.udj_user_id)
            if staff is None:      # 준비해에 못 물었다 → 마지막으로 알던 값
                staff = ({"role": self.readyhae_role or "school", "udj_school_id": was,
                          "school_name": self.school_name} if was else False)
            if staff and self.role == Role.teacher:
                # 기록해 선생님은 같은 학교 준비해 총괄일 때만 학교 관리자로. 다른 학교 선생님이면 건드리지 않는다
                if staff["role"] != "school" or p.get("school_id") not in (None, staff["udj_school_id"]):
                    staff = False
        if staff:
            self.role = Role.school if staff["role"] == "school" else Role.teacher
            self.school_id = staff["udj_school_id"]
            self.school_name = (staff.get("school_name") or self.school_name or "")[:120]
            self.readyhae_chief_school = staff["udj_school_id"]
            self.readyhae_role = staff["role"]
        elif was:
            # 준비해에서 빠졌다 — 그때 넣은 학교를 지우고 UDJ 값으로 되돌린다
            self.readyhae_chief_school = None
            self.readyhae_role = ""
            if self.role not in (Role.school, Role.teacher):
                self.school_id = p.get("school_id")
                self.school_name = (p.get("school_name") or "")[:120]


class JournalEntry(Base):
    """학교생활일지 · 수업일지."""

    __tablename__ = "journal_entries"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    kind = Column(String(20), nullable=False, default="diary")   # diary / lesson
    entry_date = Column(Date, nullable=False, index=True)
    title = Column(String(120), default="")          # 예전 글은 비어 있을 수 있다
    subject = Column(String(80), default="")        # 수업 일지의 교과명(자유문자열, 예전 글 호환)
    # lesson 일지가 가리키는 과목. 세특을 과목별로 완전히 분리하는 열쇠다.
    # 예전 글은 비어 있어 subject 문자열만으로 화면에 보인다.
    subject_id = Column(Integer, ForeignKey("school_subjects.id"), nullable=True)
    teacher_name = Column(String(60), default="")
    content = Column(Text, default="{}")            # {항목키: 본문} JSON
    # 제출한 시점. 값이 있으면 선생님이 볼 수 있다.
    sent_at = Column(DateTime, nullable=True, index=True)
    share_token = Column(String(64), unique=True, index=True, nullable=True)

    # 선생님이 남긴 한마디. 학생 화면에 그대로 보인다.
    # 누가 썼는지 이름을 값으로 복사해 두는 이유는, 그 선생님 계정이 나중에
    # 사라지거나 학교를 옮겨도 학생에게는 계속 보여야 하기 때문이다.
    feedback = Column(Text, default="")
    feedback_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    feedback_by_name = Column(String(60), default="")
    feedback_at = Column(DateTime, nullable=True)
    # 학생이 피드백을 확인한 시점. 선생님 화면에서 읽었는지 알 수 있다.
    feedback_read_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User", foreign_keys=[user_id])


class JournalResumeTag(Base):
    """일지 하나에 학생이 달아 둔 "자기소개서 항목 카테고리".

    일지 1 : 카테고리 N. 카테고리 키는 ai.RESUME_CATEGORY_KEYS(자소서 항목 키와
    같다)라 따로 표를 두지 않는다. 자소서를 쓸 때 "이 항목에 쓸 만한 내 기록"
    맨 위에 이 표에 걸린 일지를 먼저 올린다.
    """

    __tablename__ = "journal_resume_tags"
    __table_args__ = (
        UniqueConstraint("journal_id", "category", name="uq_journal_resume_tag"),
    )

    id = Column(Integer, primary_key=True)
    journal_id = Column(Integer, ForeignKey("journal_entries.id", ondelete="CASCADE"),
                        nullable=False, index=True)
    # 주인이 누구인지 여기에도 둔다. 자소서 화면이 "내 일지 중 이 카테고리"를
    # 찾을 때 일지 표를 거치지 않고 바로 거른다.
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    category = Column(String(40), nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class CoverLetter(Base):
    """개인 자기소개서. 구독한 이용자만 만들 수 있다."""

    __tablename__ = "cover_letters"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String(120), default="")
    content = Column(Text, default="{}")            # {항목키: 본문} JSON
    # 희망 직업군(ai.JOB_CATEGORIES 의 키). 비어 있으면 고르지 않은 것.
    job_category = Column(String(40), default="")
    # 지원동기·입사 후 목표에서 AI 가 만든 질문과 학생의 답.
    # {"apply_motive": {"questions": [...], "answers": {...}}, "future_goal": {...}}
    question_answers = Column(Text, default="{}")
    # 항목마다 학생이 "내 일지에서 직접 고르기"로 고른 기록. {항목키: [일지 id, ...]}
    # AI 초안은 이 기록을 핵심 근거로 쓴다.
    picked_records = Column(Text, default="{}")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User")


class InterviewQuestionSet(Base):
    """완성한 자기소개서로 AI 가 만든 예상 면접 질문 30개(2026-11).

    만들 때마다 한 묶음씩 모두 남긴다(사용자 결정). 자소서를 고친 뒤에도
    예전 묶음을 다시 볼 수 있어야 하므로, 만들 때의 자소서 제목과 글의
    지문(letter_hash)을 함께 둔다 — 지문이 지금 글과 다르면 "그 뒤로
    자소서가 바뀌었다"고 화면에 알린다. 자소서를 지우면 함께 지운다.
    """

    __tablename__ = "interview_question_sets"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    cover_letter_id = Column(Integer, ForeignKey("cover_letters.id"), nullable=False, index=True)
    letter_title = Column(String(120), default="")
    letter_hash = Column(String(64), default="")
    # [{"id", "category", "question", "intent", "source"}] — category 는
    # ai_service.INTERVIEW_CATEGORIES 의 키.
    questions_json = Column(Text, default="[]")
    model_name = Column(String(80), default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class Subscription(Base):
    """개인 구독. 학교 제출용 일지는 무료, 자기소개서만 구독 대상이다."""

    __tablename__ = "subscriptions"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False, index=True)
    started_at = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User")


class SubscriptionOrder(Base):
    """구독 결제 주문."""

    __tablename__ = "subscription_orders"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    # 계정이 지워져도 정산 근거가 남도록 값으로 복사해 둔다.
    user_email = Column(String(120), default="")
    months = Column(Integer, nullable=False, default=1)
    amount = Column(Integer, nullable=False, default=0)
    status = Column(Enum(OrderStatus), nullable=False, default=OrderStatus.pending)

    deposit_code = Column(String(30), default="", index=True)
    # 실제로 입금할 사람 이름. 통장에 찍히는 이름과 신청자 이름이 다른 경우가
    # 많아(부모님이 대신 넣는 등) 미리 받아두면 대조가 훨씬 쉬워진다.
    depositor_name = Column(String(40), default="")
    # 이 주문에 안내한 입금 계좌. 계좌를 여러 개 쓸 때 어디로 오기로 했는지 남긴다.
    # 실제로 다른 계좌에 들어와도 확인은 되지만, 안내한 곳을 알아야 대조가 쉽다.
    bank_key = Column(String(20), default="")
    order_uid = Column(String(64), unique=True, index=True, nullable=True)
    payment_key = Column(String(200), default="")
    pay_method = Column(String(30), default="")
    receipt_url = Column(String(300), default="")
    # 토스 테스트 키(test_sk_)로 승인된 결제. 돈이 오가지 않았으므로 매출에서 뺀다(우리업무 정산).
    is_test = Column(Boolean, default=False)
    refunded_at = Column(DateTime, nullable=True)
    # 실제로 돌려준 금액과 사유. 부분 환불이 있으므로 amount 와 별도로 남긴다.
    refund_amount = Column(Integer, default=0)
    refund_reason = Column(String(200), default="")
    # 계좌이체로 받은 건은 사람이 직접 돌려줘야 한다. 어디로 보낼지 받아둔다.
    refund_bank = Column(String(40), default="")
    refund_account = Column(String(60), default="")
    refund_holder = Column(String(40), default="")
    # 실제로 송금을 마친 시점. 이 값이 있어야 환불이 끝난 것이다.
    refund_paid_at = Column(DateTime, nullable=True)
    # 환불을 거절한 경우. 부정 이용이나 약관 위반 같은 제한 사유에만 쓴다.
    # 7일 이내 청약철회는 법이 준 권리라 거절할 수 없다.
    refund_denied_at = Column(DateTime, nullable=True)
    refund_denied_reason = Column(String(300), default="")
    # 계좌가 틀려 송금하지 못했을 때. 이용자가 고칠 때까지 남는다.
    refund_account_issue = Column(String(200), default="")
    # 환불을 거절한 경우. 부정 이용이나 약관 위반에만 쓴다.
    # 7일 이내 청약철회는 법이 준 권리라 거절할 수 없다.
    refund_denied_at = Column(DateTime, nullable=True)
    refund_denied_reason = Column(String(300), default="")

    # 미성년자 결제 보호(민법 제5조)
    minor_consent = Column(Boolean, default=False)
    guardian_contact = Column(String(120), default="")
    # 개인 유료 신청서의 신청자 이름·전화번호(2026-11-21). 입금 확인 때 연락하는 데 쓴다.
    applicant_name = Column(String(40), default="")
    applicant_phone = Column(String(20), default="")

    note = Column(String(200), default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    due_at = Column(DateTime, nullable=True)
    paid_at = Column(DateTime, nullable=True)
    handled_at = Column(DateTime, nullable=True)

    user = relationship("User")


class SchoolSubject(Base):
    """학교·학과·학년별 개설 과목. UDJ 에서 수집한 결과를 복사해 둔다."""

    __tablename__ = "school_subjects"
    __table_args__ = (
        UniqueConstraint("school_id", "department", "grade", "name",
                         name="uq_diary_school_subject"),
    )

    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, nullable=False, index=True)   # UDJ 의 학교 ID
    department = Column(String(60), default="")
    grade = Column(Integer, nullable=True)
    name = Column(String(80), nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AuditLog(Base):
    """관리자·학교 계정의 활동 기록.

    학생 일기는 민감한 개인정보다. 담당 교사가 아닌 계정의 열람은 누가 무엇을
    보았는지 남겨야 한다. 안전성 확보조치 기준 제8조에 따라 1년 보관한다.
    """

    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True)
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    actor_email = Column(String(120), default="")
    actor_role = Column(String(20), default="")
    action = Column(String(60), nullable=False, index=True)
    target_type = Column(String(40), default="")
    target_id = Column(String(40), default="")
    detail = Column(String(300), default="")
    ip = Column(String(45), default="")
    user_agent = Column(String(200), default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class Setting(Base):
    """운영 설정(구독 가격, 계좌 정보 등)."""

    __tablename__ = "settings"

    key = Column(String(60), primary_key=True)
    value = Column(Text, default="")


class UnmatchedDeposit(Base):
    """어느 주문에도 붙지 않은 입금 내역.

    계좌를 여러 개 쓰면 안내한 곳이 아닌 계좌로 들어오는 일이 생긴다.
    금액이 틀렸거나, 아예 모르는 입금일 수도 있다. 그런 것들을 계좌를 가리지
    않고 한곳에 모아 두고 사람이 판단한다.

    같은 내역을 두 번 붙여넣어도 쌓이지 않도록 지문(fingerprint)으로 막는다.
    """

    __tablename__ = "unmatched_deposits"

    id = Column(Integer, primary_key=True)
    # 계좌 + 원문 줄의 해시. 중복 등록을 막는 열쇠다.
    fingerprint = Column(String(64), unique=True, index=True, nullable=False)
    bank_key = Column(String(20), default="")     # 어느 계좌 내역에서 나왔는지
    line = Column(String(200), default="")        # 붙여넣은 원문 그대로
    amount = Column(Integer, default=0)
    name = Column(String(40), default="")
    reason = Column(String(120), default="")      # 왜 못 붙였는지
    status = Column(String(12), default="open")   # open/linked/ignored
    linked_order_id = Column(Integer, nullable=True)
    note = Column(String(200), default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    resolved_at = Column(DateTime, nullable=True)


class SchoolSeat(Base):
    """학교가 사 둔 좌석.

    결제 주체가 학생에서 학교로 바뀌었다. 학교가 인원수를 정해 결제하면
    그만큼의 좌석이 생기고, 학교가 학생에게 나눠준다.

    학년별로 파는 구조라 한 학교가 여러 번 살 수 있다. 그때는 좌석 수를
    더하고 기간을 뒤로 민다.

    상품(product)마다 별도 풀이다 — 자기소개서 좌석과 연구 좌석은 서로 다른
    풀이라, 학교가 하나만 사거나 둘 다 살 수 있다. 기존 행은 전부
    "essay"(자기소개서)로 채워져 있다(연구 좌석 개념이 나오기 전에는 이것
    하나뿐이었으므로).
    """

    __tablename__ = "school_seats"
    __table_args__ = (
        UniqueConstraint("school_id", "product", name="uq_school_seat_product"),
    )

    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, nullable=False, index=True)
    product = Column(String(20), nullable=False, default="essay", index=True)  # essay/research
    seats = Column(Integer, nullable=False, default=0)
    started_at = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class SeatHolder(Base):
    """좌석을 받은 학생.

    학교가 산 좌석을 누구에게 줄지는 학교가 정한다. 좌석 수보다 많이
    줄 수 없고, 회수하면 다른 학생에게 넘길 수 있다.
    """

    __tablename__ = "seat_holders"
    __table_args__ = (
        UniqueConstraint("school_id", "user_id", "product", name="uq_seat_once"),
    )

    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    product = Column(String(20), nullable=False, default="essay", index=True)  # essay/research
    granted_at = Column(DateTime, default=datetime.utcnow)
    granted_by = Column(Integer, nullable=True)

    user = relationship("User")


class SeatOrder(Base):
    """학교가 넣은 좌석 주문.

    학교가 인원수를 적어 신청하면, 관리자가 실제 인원을 확인한 뒤 승인한다.
    확인 과정에서 인원이 달라질 수 있어 신청 인원과 확정 인원을 따로 둔다.
    """

    __tablename__ = "seat_orders"

    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, nullable=False, index=True)
    school_name = Column(String(120), default="")
    product = Column(String(20), nullable=False, default="essay", index=True)  # essay/research
    requested_by = Column(Integer, nullable=True)      # 신청한 학교 계정
    requester_email = Column(String(255), default="")

    seats = Column(Integer, nullable=False)            # 학교가 적은 인원
    approved_seats = Column(Integer, nullable=True)    # 관리자가 확인한 인원
    unit_price = Column(Integer, nullable=False)       # 1명당 금액
    discount_percent = Column(Integer, default=0)      # 인원 구간 할인율(%)
    months = Column(Integer, nullable=False, default=12)
    amount = Column(Integer, nullable=False)           # 인원 x 단가

    note = Column(String(300), default="")             # 학년 등 메모
    status = Column(Enum(OrderStatus), nullable=False, default=OrderStatus.pending)
    deposit_code = Column(String(30), default="", index=True)
    depositor_name = Column(String(40), default="")
    bank_key = Column(String(20), default="")

    created_at = Column(DateTime, default=datetime.utcnow)
    due_at = Column(DateTime, nullable=True)
    paid_at = Column(DateTime, nullable=True)
    handled_at = Column(DateTime, nullable=True)
    admin_note = Column(String(300), default="")


class SeatCode(Base):
    """학교가 학생에게 나눠주는 등록 코드.

    학생 목록에서 한 명씩 체크하는 것은 200명이 넘어가면 쓸 수 없다.
    학교가 코드를 만들어 종이나 안내문으로 나눠주고, 학생이 직접 입력해
    좌석을 받게 한다.

    코드마다 쓸 수 있는 횟수를 정한다. 학급별로 다른 코드를 만들면
    누가 어디서 등록했는지도 구분된다.
    """

    __tablename__ = "seat_codes"

    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, nullable=False, index=True)
    code = Column(String(20), nullable=False, unique=True, index=True)
    product = Column(String(20), nullable=False, default="essay", index=True)  # essay/research
    label = Column(String(60), default="")        # 2학년 3반 등

    # 코드를 만든 선생님의 학년·반·학과. 학생이 이 코드를 넣으면
    # 그대로 옮겨 담는다.
    #
    # 예전에는 학생이 직접 골랐다. 그러면 오타가 나고, 반을 잘못 고르면
    # 담당 선생님과 이어지지 않는다. 코드에 딸려 오게 하면 그 문제가
    # 사라진다. 코드를 만든 사람이 곧 그 반의 담당이기 때문이다.
    grade = Column(Integer, nullable=True)
    class_no = Column(String(20), default="")     # 3반
    department = Column(String(60), default="")   # 기계과

    max_uses = Column(Integer, nullable=False, default=1)
    used_count = Column(Integer, nullable=False, default=0)
    is_active = Column(Boolean, default=True)
    expires_at = Column(DateTime, nullable=True)
    created_by = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class AiConsent(Base):
    """AI 기능 이용 동의.

    학생이 쓴 글이 분석을 위해 외부로 나간다. 개인정보 보호법상
    국외 이전은 별도 동의를 받아야 하고, 개인정보처리방침 제7조에도
    "이용자가 별도로 동의하고 직접 요청한 경우에만" 이라고 적어 두었다.

    철회한 기록도 남긴다. 언제 동의했고 언제 거뒀는지 확인할 수 있어야
    나중에 다툼이 생겼을 때 근거가 된다.
    """

    __tablename__ = "ai_consents"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False,
                     unique=True, index=True)
    agreed = Column(Boolean, default=False)
    # 동의를 받을 때 보여준 방침의 시행일. 방침이 바뀌면 다시 받아야 한다.
    policy_date = Column(String(20), default="")
    agreed_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User")


class JournalAnalysis(Base):
    """일지를 AI 로 분석한 결과.

    같은 일지를 다시 분석하지 않으려고 남긴다. 부를 때마다 돈이 나가고
    시간도 걸리므로, 글이 바뀌지 않았으면 저장해 둔 것을 그대로 쓴다.

    글이 바뀌었는지는 내용의 지문(SHA-256)으로 가린다. 원문 자체는
    여기에 두지 않는다. 원문은 JournalEntry 에만 있고, 이 표는
    분석 결과만 갖는다.
    """

    __tablename__ = "journal_analyses"
    __table_args__ = (
        UniqueConstraint("journal_id", "content_hash", name="uq_analysis_once"),
    )

    id = Column(Integer, primary_key=True)
    journal_id = Column(Integer, ForeignKey("journal_entries.id"),
                        nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    # 분석할 때의 글 지문. 글이 바뀌면 값이 달라져 다시 분석하게 된다.
    content_hash = Column(String(64), nullable=False, index=True)
    model_name = Column(String(60), default="")

    cleaned_content = Column(Text, default="")     # 다듬은 글
    analysis_json = Column(Text, default="{}")     # 경험·역량·키워드

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AiJob(Base):
    """AI 작업 하나.

    AI 는 몇 초에서 수십 초가 걸린다. 그동안 웹 요청을 붙들고 있으면
    gunicorn 워커가 묶여, 자소서와 상관없는 다른 학생의 일지 저장까지
    멈춘다. 그래서 요청을 여기 적어 두고 바로 응답한 뒤,
    뒤에서 하나씩 처리한다.
    """

    __tablename__ = "ai_jobs"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    kind = Column(String(30), nullable=False)      # analyze / generate / verify / ...
    status = Column(String(20), default="queued", index=True)
    # queued(기다리는 중) → running(도는 중) → done(끝) / failed(실패)

    # 같은 요청을 연타해도 작업이 중복 생기지 않게 막는 열쇠(kind+무엇에
    # 대한 것인지). main.py가 enqueue 전에 이 값으로 진행 중인 작업이
    # 있는지 먼저 찾는다.
    dedup_key = Column(String(200), nullable=True, index=True)

    payload_json = Column(Text, default="{}")      # 무엇을 처리할지
    result_json = Column(Text, default="{}")       # 결과
    error = Column(String(300), default="")        # 화면에 보여줄 말

    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)


class TeacherSubjectAssignment(Base):
    """교사가 담당하는 과목.

    담당 학급(User.class_name, 담임 한 명)과는 별개 개념이다. 한 교사가
    여러 과목을 가르칠 수 있어 여러 행을 가질 수 있다. 세특을 만들 때
    이 표에 없는 과목의 기록은 절대 쓰지 않는다.
    """

    __tablename__ = "teacher_subject_assignments"
    __table_args__ = (
        UniqueConstraint("teacher_id", "subject_id", name="uq_teacher_subject"),
    )

    id = Column(Integer, primary_key=True)
    teacher_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    school_id = Column(Integer, nullable=False, index=True)
    subject_id = Column(Integer, ForeignKey("school_subjects.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    teacher = relationship("User")
    subject = relationship("SchoolSubject")


class StudentEnrollment(Base):
    """학년도별 학생 소속(학년·반·번호·학과).

    User 의 grade/class_name/department 는 "지금" 스냅샷이라 학년이
    바뀌면 지난 기록의 소속도 함께 바뀐 것처럼 보인다. 학년도를 못박아
    이력을 남기면 지난 학년도 기록은 그대로 남는다.

    student_no 가 비어 있는 행(과거 호환용으로 좌석코드만 쓰고 번호는
    안 정한 경우)은 유일성 제약에서 자동으로 빠진다 — NULL 은 서로
    다른 값으로 취급되는 표준 SQL 규칙을 그대로 이용한다.
    """

    __tablename__ = "student_enrollments"
    __table_args__ = (
        UniqueConstraint("school_id", "academic_year", "grade", "class_no",
                         "student_no", name="uq_enrollment_seat"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    school_id = Column(Integer, nullable=False, index=True)
    academic_year = Column(Integer, nullable=False)
    grade = Column(Integer, nullable=True)
    class_no = Column(String(20), default="")
    student_no = Column(Integer, nullable=True)
    department = Column(String(60), default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User")


class StudentRecordAiDraft(Base):
    """AI 세특·행동특성 초안.

    AI 는 확정하지 않는다. 만든 결과는 항상 draft 로 저장되고, 교사가
    검토·수정한 뒤 confirmed 로 바꿔야 생기부에 쓸 수 있는 상태가 된다.

    이미 confirmed 된 행이 있는데 다시 생성을 누르면, 그 행을 덮어쓰지
    않고 새 draft 행을 추가한다. 확정본은 교사가 스스로 지우기 전까지
    항상 남아 있어야 한다.
    """

    __tablename__ = "student_record_ai_drafts"

    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    teacher_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    type = Column(String(30), nullable=False)   # subject_special_note / behavioral_characteristics
    subject_id = Column(Integer, ForeignKey("school_subjects.id"), nullable=True)

    content = Column(Text, default="")          # 교사가 고칠 수 있는 현재 본문
    ai_original = Column(Text, default="")      # AI 가 처음 만든 원문(비교용, 고치지 않음)
    source_journal_ids = Column(Text, default="[]")   # 근거로 쓴 일지/관찰 기록 id 목록(JSON)
    source_kind = Column(String(20), default="journal")  # journal(수업일지) / observation(누가기록)
    status = Column(String(12), default="draft", index=True)  # draft/reviewed/confirmed
    model_name = Column(String(60), default="")

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    confirmed_at = Column(DateTime, nullable=True)

    student = relationship("User", foreign_keys=[student_id])
    teacher = relationship("User", foreign_keys=[teacher_id])
    subject = relationship("SchoolSubject")


class TeacherObservation(Base):
    """교사 관찰 기록.

    NEIS 누가기록이나 학교생활기록부를 대신하는 기능이 아니다 — 수업·학교
    생활에서 교사가 직접 관찰한 내용을 날짜별로 개인적으로 쌓아 두는,
    이 서비스만의 독립적인 기록이다. 세특·행동특성 문장을 이걸로 자동
    생성하는 기능도 만들지 않는다.

    JournalEntry.feedback("선생님 한마디")와는 완전히 다른 것이다 — feedback은
    학생에게 보이라고 남기는 것이고, 이것은 그 반대로 교사 본인만 보는
    비공개 기록이다. 학생 포트폴리오 생성에도 이 데이터는 절대 쓰지
    않는다(학생 원본 기록만 근거로 삼는다). 특정 일지에 달 수도, 학생
    전체에 대한 기록으로 남길 수도 있다. 작성한 교사 본인 외에는(다른
    교사·학교·관리자·학생 누구도) API 단에서 절대 조회할 수 없다 — UI에서
    숨기는 것으로 끝내지 않는다.
    """

    __tablename__ = "teacher_observations"

    id = Column(Integer, primary_key=True)
    teacher_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    journal_id = Column(Integer, ForeignKey("journal_entries.id"), nullable=True, index=True)
    subject_id = Column(Integer, ForeignKey("school_subjects.id"), nullable=True)
    # 관찰이 실제로 있었던 날짜. 입력한 시점(created_at)과 다를 수 있다
    # (예: 지난주 관찰한 것을 오늘 정리해 적는 경우).
    observed_at = Column(Date, nullable=False, default=date.today)
    title = Column(String(120), default="")
    content = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    subject = relationship("SchoolSubject")


class TeacherObservationTemplate(Base):
    """교사가 자주 쓰는 관찰 문구를 저장해 둔 것.

    관찰 기록을 쓸 때 눌러서 바로 넣는 초안일 뿐이다 — AI가 학생 행동을
    지어내는 기능이 아니라, 교사가 미리 등록해 둔 정해진 문구를 다시
    꺼내 쓰는 것뿐이다. 작성한 교사 본인에게만 보인다.
    """

    __tablename__ = "teacher_observation_templates"

    id = Column(Integer, primary_key=True)
    teacher_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String(60), nullable=False)
    content = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Portfolio(Base):
    """학생 포트폴리오 한 편.

    학교생활 기록을 취업·진학용으로 재구성한 결과물이다. 원본 JournalEntry는
    여기서 절대 고치지 않는다 — 편집한 내용은 전부 PortfolioBlock 쪽에
    따로 쌓인다(원본과 편집본을 분리해야 나중에 "이 내용의 근거"를 보여줄
    수 있고, 학생이 마음대로 고쳐도 원래 일지는 안전하다).
    """

    __tablename__ = "portfolios"

    id = Column(Integer, primary_key=True)
    student_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String(120), default="")
    description = Column(Text, default="")
    purpose = Column(String(20), default="free")        # growth/university/employment/interview/school_life/free
    theme_type = Column(String(30), default="custom")
    career_goal = Column(String(120), default="")
    cover_image_id = Column(Integer, ForeignKey("portfolio_images.id"), nullable=True)
    visibility = Column(String(10), default="private")   # private/shared
    status = Column(String(10), default="draft")         # draft/published
    share_token = Column(String(64), unique=True, index=True, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    student = relationship("User")


class PortfolioPage(Base):
    """포트폴리오 안의 페이지 한 장(표지, 프로젝트 소개 등)."""

    __tablename__ = "portfolio_pages"

    id = Column(Integer, primary_key=True)
    portfolio_id = Column(Integer, ForeignKey("portfolios.id"), nullable=False, index=True)
    title = Column(String(120), default="")
    sort_order = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PortfolioBlock(Base):
    """페이지 안의 블록 하나(제목·글·사진·타임라인 등).

    content_json/style_json 은 block_type 마다 모양이 다른 자유 JSON이다.
    허용된 block_type 이 아니면 main.py 가 저장을 거부한다.
    """

    __tablename__ = "portfolio_blocks"

    id = Column(Integer, primary_key=True)
    page_id = Column(Integer, ForeignKey("portfolio_pages.id"), nullable=False, index=True)
    block_type = Column(String(20), nullable=False)
    sort_order = Column(Integer, default=0)
    content_json = Column(Text, default="{}")
    style_json = Column(Text, default="{}")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PortfolioImage(Base):
    """포트폴리오에 올린 사진 한 장.

    원본은 그대로 두고, 화면에 빠르게 보여줄 웹 최적화본과 목록용
    썸네일을 함께 만들어 둔다. storage_key 들은 로컬 디스크 상의
    상대 경로이며, 실제 파일은 /api/portfolio-images/{id}(?variant=) 로
    스트리밍한다 — 정적 파일 서버를 직접 노출하지 않아야 다른 학생의
    사진 id를 추측해 접근하는 것을 막을 수 있다(스트리밍 엔드포인트에서
    소유자를 확인한다).
    """

    __tablename__ = "portfolio_images"

    id = Column(Integer, primary_key=True)
    student_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    portfolio_id = Column(Integer, ForeignKey("portfolios.id"), nullable=True, index=True)
    page_id = Column(Integer, ForeignKey("portfolio_pages.id"), nullable=True)
    block_id = Column(Integer, ForeignKey("portfolio_blocks.id"), nullable=True)
    storage_key = Column(String(200), nullable=False)
    web_key = Column(String(200), default="")
    thumbnail_key = Column(String(200), default="")
    title = Column(String(120), default="")
    caption = Column(Text, default="")
    sort_order = Column(Integer, default=0)
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class PortfolioSource(Base):
    """포트폴리오(또는 그 페이지·블록)가 어느 원본 기록에서 나왔는지.

    "이 내용의 근거 보기" 기능을 위한 것이다. AI가 만든 내용일 때
    반드시 채워 넣어, 학생이 원본 일지로 되짚어 갈 수 있게 한다.
    """

    __tablename__ = "portfolio_sources"

    id = Column(Integer, primary_key=True)
    portfolio_id = Column(Integer, ForeignKey("portfolios.id"), nullable=False, index=True)
    page_id = Column(Integer, ForeignKey("portfolio_pages.id"), nullable=True)
    block_id = Column(Integer, ForeignKey("portfolio_blocks.id"), nullable=True)
    journal_id = Column(Integer, ForeignKey("journal_entries.id"), nullable=True)
    experience_id = Column(Integer, ForeignKey("experiences.id"), nullable=True)
    source_type = Column(String(20), default="journal")
    created_at = Column(DateTime, default=datetime.utcnow)


class Experience(Base):
    """학생 기록에서 추출한 경험 한 건(문제해결/협업/성장 등).

    자소서 기능의 "경험 재료"와 같은 개념을 포트폴리오에도 쓴다.
    content_json 에 상황/문제/행동/결과/배운 점을 담는다.
    """

    __tablename__ = "experiences"

    id = Column(Integer, primary_key=True)
    student_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String(120), default="")
    type = Column(String(30), default="")
    summary = Column(Text, default="")
    content_json = Column(Text, default="{}")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    student = relationship("User")


class ExperienceSource(Base):
    """Experience 가 어느 JournalEntry 에서 나왔는지."""

    __tablename__ = "experience_sources"

    id = Column(Integer, primary_key=True)
    experience_id = Column(Integer, ForeignKey("experiences.id"), nullable=False, index=True)
    journal_id = Column(Integer, ForeignKey("journal_entries.id"), nullable=False)


class PortfolioThemeRecommendation(Base):
    """테마 추천 결과 캐시.

    학생 기록이 그대로면 같은 추천을 반복해서 AI로 다시 만들지 않는다.
    source_snapshot 은 "추천에 쓴 재료가 그때와 같은지" 가리는 지문이다.
    """

    __tablename__ = "portfolio_theme_recommendations"

    id = Column(Integer, primary_key=True)
    student_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    theme_type = Column(String(30), nullable=False)
    title = Column(String(120), default="")
    reason = Column(Text, default="")
    source_count = Column(Integer, default=0)
    score = Column(Integer, default=0)
    source_snapshot = Column(String(64), default="")
    created_at = Column(DateTime, default=datetime.utcnow)


# ── 연구 플랫폼 ──────────────────────────────────────────────
# "기록해"의 새 핵심 기능. 학생이 관심 키워드에서 출발해 AI 코치와
# 대화하며 연구 주제를 좁히고, 장기간에 걸쳐 연구를 진행한다.
# 기존 일지·포트폴리오와는 별개 데이터라 삭제하거나 뒤섞지 않는다.
























# ── 최종 논문 / 연구 포트폴리오 ────────────────────────────────
# 둘 다 같은 연구 데이터를 쓰지만 표현 방식이 다르다(§41) — 논문은 학술
# 형식, 포트폴리오는 시각적으로 읽기 쉬운 형식. AI는 원본 데이터(연구
# 질문·확인된 참고자료·실제 분석 결과·연구심사 결과)만 근거로 초안을
# 만들고, 학생이 반드시 직접 검토·수정한다.







# ── 공동 연구(팀) ────────────────────────────────────────────
# 기존 ResearchProject 는 손대지 않는다. "이 연구가 팀 연구인가"는
# ResearchTeam 행이 있는지로만 판단한다 — 개인 연구 51개 엔드포인트가
# 전부 그대로 동작하게 하기 위해서다(main.py._own_research_or_404 참고).














# ── 외부 교사 질문 ────────────────────────────────────────────
# 담임도 같은 학교도 아닌 교사와 이어지는 완전히 별도 경로다 — 기존
# viewable_students/assert_is_homeroom 스코프를 전혀 쓰지 않는다.
# 학생↔교사 양방향으로 신원을 가린다(교사 정보는 지시서 §17이 명시한
# 요구사항이고, 학생 정보도 같은 수준으로 보호한다 — 낯선 교사에게
# 이름·학교가 노출될 이유가 없다).


# ══════════════════════════════════════════════════════════
# 기록해 공지사항 (UDJ 공지와 별개)
# ══════════════════════════════════════════════════════════
# 표 이름에 diary_ 를 붙인다. UDJ 와 같은 DB 를 쓰는 환경이 와도 UDJ 의
# notices·notification_logs 표와 부딪치지 않게.

class DiaryNotice(Base):
    """기록해 공지. 기록해 관리자만 쓰고, 기록해 공지사항 화면에만 보인다.
    원하면 기록해 학교 계정(중·고)의 '공지 알림 이메일'로 알린다."""

    __tablename__ = "diary_notices"

    id = Column(Integer, primary_key=True)
    author_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    title = Column(String(150), nullable=False)
    body = Column(Text, default="")
    category = Column(String(12), nullable=False, default="notice")
    is_important = Column(Boolean, nullable=False, default=False)
    status = Column(String(10), nullable=False, default="draft", index=True)   # draft / published
    published_at = Column(DateTime, nullable=True)
    starts_at = Column(DateTime, nullable=True)
    ends_at = Column(DateTime, nullable=True)
    target_level = Column(String(10), nullable=False, default="all")          # all / high / middle
    email_enabled = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class DiarySchoolNoticeSetting(Base):
    """학교별 기록해 공지 알림 메일 설정. school_id 는 UDJ 학교 ID 다(학교 계정과 같은 값).
    행이 없으면 '알림 받음 · 주소는 학교 계정 로그인 메일'로 본다."""

    __tablename__ = "diary_school_notice_settings"

    school_id = Column(Integer, primary_key=True)
    notice_email = Column(String(120), default="")
    enabled = Column(Boolean, nullable=False, default=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class DiaryNotificationLog(Base):
    """기록해 공지 메일 발송 기록. 같은 공지·같은 학교는 한 줄(중복 발송 방지)."""

    __tablename__ = "diary_notification_logs"
    __table_args__ = (
        UniqueConstraint("notice_id", "channel", "target_key", name="uq_diary_notification_target"),
    )

    id = Column(Integer, primary_key=True)
    notice_id = Column(Integer, ForeignKey("diary_notices.id"), nullable=False, index=True)
    channel = Column(String(8), nullable=False, default="email")
    target_key = Column(String(40), nullable=False)          # school:12
    school_id = Column(Integer, nullable=True, index=True)
    school_name = Column(String(120), default="")
    address = Column(String(120), default="")
    status = Column(String(10), nullable=False, default="pending", index=True)
    error = Column(String(300), default="")
    attempts = Column(Integer, nullable=False, default=0)
    sent_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class HelpUsage(Base):
    """AI 도우미 사용 횟수(학생별·하루). 하루 한도를 지키는 데만 쓴다 — 질문·답 내용은 두지 않는다(2026-10-24)."""

    __tablename__ = "help_usage"
    __table_args__ = (UniqueConstraint("user_id", "day", "kind", name="uq_help_usage"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    day = Column(Date, nullable=False, index=True)
    kind = Column(String(10), nullable=False)        # chat / assist
    count = Column(Integer, nullable=False, default=0)


class HelpStat(Base):
    """AI 도우미 운영 통계(하루·항목별 건수). 누가 무엇을 물었는지는 남기지 않는다(비식별 집계).

    key 예: chat · assist · unanswered · error · blocked · kb:lesson_solved_unsolved · page:/journals"""

    __tablename__ = "help_stats"
    __table_args__ = (UniqueConstraint("day", "key", name="uq_help_stat"),)

    id = Column(Integer, primary_key=True)
    day = Column(Date, nullable=False, index=True)
    key = Column(String(60), nullable=False)
    count = Column(Integer, nullable=False, default=0)


class DailyDiary(Base):
    """하루 일기(2026-10-31) — 그날 쓴 일지들을 AI 가 일기처럼 엮은 글과 핵심 사건.

    학생이 [일기 만들기]를 눌렀을 때만 만들고, 본인만 본다(선생님·학교 화면에 나가지 않는다).
    근거 일지가 바뀌면 source_hash 가 달라져 '다시 만들기'를 권한다. 학생이 지울 수 있고, 탈퇴하면 함께 지운다."""

    __tablename__ = "daily_diaries"
    __table_args__ = (UniqueConstraint("user_id", "day", name="uq_daily_diary"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    day = Column(Date, nullable=False, index=True)
    title = Column(String(80), default="")
    body = Column(Text, default="")
    events_json = Column(Text, default="[]")       # [{"text", "journal_id", "kind"}]
    source_ids = Column(Text, default="[]")        # 근거 일지 id
    source_hash = Column(String(64), default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class DiaryVideo(Base):
    """기록해 영상(2026-10-31) — 무료(누구나)·유료(이용권 구매자만).

    올린 파일은 MEDIA_ROOT/videos/ 에 두고(배포 zip 이 덮어쓰지 않는 곳) 서버가 권한을 확인한 뒤 흘려보낸다.
    유료 영상은 짧게 사는 시청 티켓으로만 재생된다(주소가 새도 오래 못 쓴다). 무료 영상은 유튜브 링크도 쓸 수 있다."""

    __tablename__ = "diary_videos"

    id = Column(Integer, primary_key=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, default="")
    tier = Column(String(10), nullable=False, default="free")       # free / paid
    source = Column(String(10), nullable=False, default="upload")   # upload / youtube
    youtube_id = Column(String(20), default="")
    file_name = Column(String(120), default="")                     # MEDIA_ROOT/videos/ 아래 이름
    mime = Column(String(40), default="")
    size_bytes = Column(Integer, nullable=True)
    upload_parts = Column(Integer, nullable=False, default=0)       # 받은 조각 수(이어 올리기)
    upload_done = Column(Boolean, nullable=False, default=False)
    is_published = Column(Boolean, nullable=False, default=False)
    sort_order = Column(Integer, nullable=False, default=0)
    view_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class JournalUseConsent(Base):
    """학생이 따로 낸 '일지 활용 동의서'(구글폼 등)를 관리자가 옮겨 적은 기록.

    이 기록이 있고 철회되지 않은 학생의 일지만 관리자가 (가려서) 내려받을 수 있다.
    동의서에 '쓰지 말았으면 하는 일지'를 적었으면 excluded_ids 로 뺀다.
    동의 범위는 수업일지·학교생활일지뿐이다(2026-11 동의서: 자기소개서·하루 일기·
    AI 대화·선생님 한마디는 쓰지 않는다고 적었다).
    """

    __tablename__ = "journal_use_consents"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    # 동의서에 학생이 적은 그대로(오타가 있어도 고치지 않고 남긴다)
    form_name = Column(String(60), default="")
    form_email = Column(String(160), default="")
    form_school = Column(String(120), default="")
    age_14_plus = Column(Boolean, nullable=False, default=True)
    guardian_name = Column(String(60), default="")
    guardian_agreed = Column(Boolean, nullable=False, default=False)
    consented_on = Column(Date, nullable=False)
    # 동의 범위(쓴 날 기준). 비우면 처음부터 / 동의한 날까지.
    period_from = Column(Date, nullable=True)
    period_to = Column(Date, nullable=True)
    excluded_note = Column(Text, default="")        # 동의서의 '쓰지 말았으면 하는 일지'
    excluded_ids = Column(Text, default="[]")       # 관리자가 뺀 일지 id 목록(JSON)
    revoked_at = Column(DateTime, nullable=True)
    revoked_note = Column(String(300), default="")
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class DiaryInquiry(Base):
    """선생님·학교 계정이 개발사(운영자)에게 보내는 건의·문의(2026-11-21).
    기록해 관리자 화면에서 보고 답한다. 답하면 보낸 사람 메일로도 알린다."""

    __tablename__ = "diary_inquiries"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    role = Column(String(10), nullable=False, default="teacher")      # teacher / school
    name = Column(String(60), default="")
    school_name = Column(String(120), default="")
    reply_email = Column(String(120), default="")                    # 답장 받을 메일
    phone = Column(String(20), default="")                           # 선택
    category = Column(String(12), nullable=False, default="question")  # suggest / question / bug / etc
    title = Column(String(150), nullable=False)
    body = Column(Text, default="")
    status = Column(String(10), nullable=False, default="new", index=True)  # new / answered / closed
    reply = Column(Text, default="")
    replied_at = Column(DateTime, nullable=True)
    replied_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    notify_status = Column(String(10), default="")    # 운영자 알림 메일: sent / failed / skipped
    reply_mail_status = Column(String(10), default="")  # 답변 메일: sent / failed / skipped
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PushDevice(Base):
    """앱 푸시 알림을 받을 폰(Firebase 토큰, 2026-11-22). 앱이 로그인하면 등록, 로그아웃하면 지운다.
    탈퇴할 때 함께 지운다. 남아 있어도 보낼 때 계정이 없으면 건너뛴다(FK 없음 — 준비해와 같은 방식)."""

    __tablename__ = "push_devices"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, nullable=False, index=True)
    token = Column(String(512), unique=True, nullable=False)
    platform = Column(String(10), default="")        # ios | android
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)


class TrialReminder(Base):
    """무료 체험 종료 알림을 보낸 기록(2026-11-22). 같은 단계(7·3·1일 전)는 한 번만 보낸다."""

    __tablename__ = "trial_reminders"
    __table_args__ = (UniqueConstraint("user_id", "stage", "trial_end", name="uq_trial_reminder"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, nullable=False, index=True)
    stage = Column(Integer, nullable=False)           # 7 | 3 | 1
    trial_end = Column(DateTime, nullable=False)      # 그때의 무료 종료 시각(기간을 바꾸면 다시 보낸다)
    devices = Column(Integer, default=0)              # 보낸 폰 수(0 = 앱 없음)
    sent_at = Column(DateTime, default=datetime.utcnow)


# ── 전국·지역 익명 게시판(2026-11-23, 강승구 쌤 요청) ─────────────────
# 전국(scope=nation) × 정보공유·자유, 우리 지역(scope=region, 학교 시·도) × 정보공유·자유.
# 다른 시·도 지역 게시판은 볼 수 없다. 학교 정보가 없는 개인 학생은 전국 게시판만 쓴다.
# 관리는 운영자(관리자) — 신고가 여러 번이면 자동으로 숨긴다. 자세한 규칙은 community.py.


class CommunityPost(Base):
    __tablename__ = "community_posts"
    # 게시판 목록(범위·종류별 최신순)을 빨리 찾도록
    __table_args__ = (Index("ix_community_posts_board", "scope", "category", "id"),)

    id = Column(Integer, primary_key=True)
    scope = Column(String(10), nullable=False, index=True)   # nation | region
    region = Column(String(10), default="", index=True)      # 시·도(서울·경기…). 전국 글은 빈 값
    category = Column(String(10), nullable=False)            # free·cert·career·info(community.BOARD_KEYS)
    user_id = Column(Integer, nullable=True, index=True)     # 탈퇴하면 글도 지운다(FK 없음)
    school_id = Column(Integer, nullable=True)               # 쓸 때의 학교(운영자 확인용)
    title = Column(String(100), nullable=False)
    body = Column(Text, default="")
    like_count = Column(Integer, default=0)
    comment_count = Column(Integer, default=0)
    scrap_count = Column(Integer, default=0)
    view_count = Column(Integer, default=0)                  # 조회수(한 사람은 한 번만 센다)
    tag = Column(String(10), default="")                     # 말머리: question·info·review·daily
    report_count = Column(Integer, default=0)
    hidden = Column(Boolean, default=False)                  # 신고가 쌓여 자동으로 숨김
    deleted_by = Column(String(60), default="")              # 지운 사람(본인이면 '작성자')
    deleted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, nullable=True)


class CommunityComment(Base):
    __tablename__ = "community_comments"

    id = Column(Integer, primary_key=True)
    post_id = Column(Integer, ForeignKey("community_posts.id"), nullable=False, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    anon_no = Column(Integer, default=0)       # 0 = 글쓴이, 1·2… = 익명1·익명2(글마다 따로 매긴다)
    parent_id = Column(Integer, nullable=True, index=True)   # 대댓글이면 위 댓글(한 단계만)
    body = Column(Text, nullable=False)
    like_count = Column(Integer, default=0)
    report_count = Column(Integer, default=0)
    hidden = Column(Boolean, default=False)
    deleted_by = Column(String(60), default="")
    deleted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class CommunityLike(Base):
    __tablename__ = "community_likes"
    __table_args__ = (UniqueConstraint("post_id", "user_id", name="uq_community_like"),)

    id = Column(Integer, primary_key=True)
    post_id = Column(Integer, ForeignKey("community_posts.id"), nullable=False, index=True)
    user_id = Column(Integer, nullable=False, index=True)


class CommunityCommentLike(Base):
    __tablename__ = "community_comment_likes"
    __table_args__ = (UniqueConstraint("comment_id", "user_id", name="uq_community_comment_like"),)

    id = Column(Integer, primary_key=True)
    comment_id = Column(Integer, ForeignKey("community_comments.id"), nullable=False, index=True)
    user_id = Column(Integer, nullable=False, index=True)


class CommunityView(Base):
    """조회수를 한 사람에 한 번만 세려고 본 사람을 적어 둔다(글쓴이 본인은 세지 않는다)."""

    __tablename__ = "community_views"
    __table_args__ = (UniqueConstraint("post_id", "user_id", name="uq_community_view"),)

    id = Column(Integer, primary_key=True)
    post_id = Column(Integer, ForeignKey("community_posts.id"), nullable=False, index=True)
    user_id = Column(Integer, nullable=False, index=True)


class CommunityScrap(Base):
    """스크랩: 나중에 다시 볼 글. 다른 학생은 누가 스크랩했는지 모른다."""

    __tablename__ = "community_scraps"
    __table_args__ = (UniqueConstraint("post_id", "user_id", name="uq_community_scrap"),)

    id = Column(Integer, primary_key=True)
    post_id = Column(Integer, ForeignKey("community_posts.id"), nullable=False, index=True)
    user_id = Column(Integer, nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class CommunityReport(Base):
    __tablename__ = "community_reports"
    __table_args__ = (UniqueConstraint("kind", "target_id", "user_id", name="uq_community_report"),)

    id = Column(Integer, primary_key=True)
    kind = Column(String(10), nullable=False)           # post | comment
    target_id = Column(Integer, nullable=False, index=True)
    user_id = Column(Integer, nullable=False, index=True)
    reason = Column(String(20), default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class CommunityBlock(Base):
    """학생이 차단한 사람. 차단한 사람의 글·댓글은 내 화면에서 안 보인다(누구인지는 끝까지 모른다)."""

    __tablename__ = "community_blocks"
    __table_args__ = (UniqueConstraint("user_id", "blocked_id", name="uq_community_block"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, nullable=False, index=True)
    blocked_id = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class CommunityAlert(Base):
    """알림함: 내 글에 달린 댓글. 앱 푸시와 함께 남겨 웹에서도 본다."""

    __tablename__ = "community_alerts"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, nullable=False, index=True)
    post_id = Column(Integer, nullable=False)
    comment_id = Column(Integer, nullable=True)
    text = Column(String(200), default="")
    read_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class SchoolRegion(Base):
    """UDJ 학교의 시·도(지역 게시판용). 로그인할 때 받은 값, 없으면 UDJ 에 물어 적어 둔다."""

    __tablename__ = "school_regions"

    school_id = Column(Integer, primary_key=True, autoincrement=False)
    region = Column(String(10), default="")
    fetched_at = Column(DateTime, default=datetime.utcnow)
