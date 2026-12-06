"""DB 표. 명세서 7장을 따른다. 파일은 storage 폴더에 두고 files 표에 주소만 둔다."""
from datetime import date, datetime

from sqlalchemy import (JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text,
                        UniqueConstraint, Index)
from sqlalchemy.orm import Mapped, mapped_column, relationship, synonym

from .db import Base
from .util import now


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    role: Mapped[str] = mapped_column(String(12), index=True)  # teacher / instructor / admin
    email: Mapped[str] = mapped_column(String(200), unique=True)
    pw_hash: Mapped[str] = mapped_column(String(100), default="")
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    suspended: Mapped[bool] = mapped_column(Boolean, default=False)
    deleted: Mapped[bool] = mapped_column(Boolean, default=False)  # 탈퇴
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    token_ver: Mapped[int] = mapped_column(Integer, default=0)  # 비밀번호 바꾸면 올려서 옛 로그인·링크를 끊는다
    unsubscribed: Mapped[bool] = mapped_column(Boolean, default=False)  # 알림 메일 수신 거부
    agree_marketing: Mapped[bool] = mapped_column(Boolean, default=False)
    agreed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # 관리자 전용
    admin_name: Mapped[str] = mapped_column(String(50), default="")
    is_ceo: Mapped[bool] = mapped_column(Boolean, default=False)  # 대표 권한(인증강사 최종 승인)
    otp_secret: Mapped[str] = mapped_column(String(64), default="")
    last_login: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    teacher: Mapped["Teacher | None"] = relationship(back_populates="user", uselist=False)
    instructor: Mapped["Instructor | None"] = relationship(back_populates="user", uselist=False)


class StoredFile(Base):
    __tablename__ = "files"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    kind: Mapped[str] = mapped_column(String(20))  # photo / teacher_doc / app_file / plan / article_photo
    orig_name: Mapped[str] = mapped_column(String(200))
    path: Mapped[str] = mapped_column(String(300))
    size: Mapped[int] = mapped_column(Integer, default=0)
    mime: Mapped[str] = mapped_column(String(100), default="application/octet-stream")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Teacher(Base):
    __tablename__ = "teachers"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    name: Mapped[str] = mapped_column(String(50))
    school: Mapped[str] = mapped_column(String(100))
    school_type: Mapped[str] = mapped_column(String(30))  # 중학교 / 특성화고 / 마이스터고 / 일반고(직업계열)
    track: Mapped[str] = mapped_column(String(3), index=True)  # mid / voc — 관리자만 바꾼다
    region: Mapped[str] = mapped_column(String(10))
    phone: Mapped[str] = mapped_column(String(40), default="")
    job_years: Mapped[int] = mapped_column(Integer, default=0)
    verify: Mapped[str] = mapped_column(String(10), default="pending")  # pending / approved / rejected
    verify_method: Mapped[str] = mapped_column(String(10), default="doc")  # email / doc / code(2026-12-06~)
    doc_file_id: Mapped[int | None] = mapped_column(ForeignKey("files.id", ondelete="SET NULL"), nullable=True)
    doc_name: Mapped[str] = mapped_column(String(200), default="")
    reject_reason: Mapped[str] = mapped_column(String(300), default="")
    verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    evaluator: Mapped[bool] = mapped_column(Boolean, default=True)  # 시강 추천 참여
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    user: Mapped[User] = relationship(back_populates="teacher")


class Field(Base):
    __tablename__ = "fields"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    track: Mapped[str] = mapped_column(String(3), index=True)
    sort: Mapped[int] = mapped_column(Integer, default=0)


class Instructor(Base):
    __tablename__ = "instructors"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    name: Mapped[str] = mapped_column(String(50))
    photo_file_id: Mapped[int | None] = mapped_column(ForeignKey("files.id", ondelete="SET NULL"), nullable=True)
    start_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # 생년월일 앞 6자리(YYMMDD). 강사 본인 내 프로필(GET/PUT)에서만 읽고 쓴다 — 선생님·관리자·공개 응답에 넣지 않는다.
    birth6: Mapped[str | None] = mapped_column(String(6), nullable=True, default=None)
    biz: Mapped[str] = mapped_column(String(8), default="nonbiz")
    regions_all: Mapped[bool] = mapped_column(Boolean, default=False)
    regions: Mapped[list] = mapped_column(JSON, default=list)
    appeal: Mapped[str] = mapped_column(String(100), default="")
    strengths: Mapped[str] = mapped_column(Text, default="")
    careers: Mapped[list] = mapped_column(JSON, default=list)
    contact_email: Mapped[str] = mapped_column(String(200), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    company: Mapped[str] = mapped_column(String(100), default="")  # 기사 신청 때 다음에 자동으로 채움
    alert: Mapped[dict] = mapped_column(JSON, default=dict)  # {on, fields:[id]}
    memo: Mapped[str] = mapped_column(String(300), default="")  # 관리자만
    pro_until: Mapped[date | None] = mapped_column(Date, nullable=True)  # subscriptions 에서 계산해 둔 값
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    user: Mapped[User] = relationship(back_populates="instructor")
    fields: Mapped[list["InstructorField"]] = relationship(cascade="all, delete-orphan", lazy="selectin")
    videos: Mapped[list["InstructorVideo"]] = relationship(cascade="all, delete-orphan", lazy="selectin",
                                                           order_by="InstructorVideo.sort")
    # 강사에타 '우리 지역'. instructors 표에 칸을 더하면 create_all 이 기존 DB 에 ALTER 를 못 하므로 따로 된 표에 둔다.
    # 읽을 때만 불러온다(lazy="select") — 다른 화면의 강사 조회에는 쿼리가 늘지 않는다.
    eta_region: Mapped["EtaInstructorRegion | None"] = relationship(uselist=False, lazy="select",
                                                                    cascade="all, delete-orphan")

    @property
    def home_region(self) -> str:
        """강사에타 주 활동 지역(시·도). 정하지 않았으면 ''."""
        return self.eta_region.home_region if self.eta_region else ""

    @home_region.setter
    def home_region(self, value: str):
        """지역을 바꾸면 바꾼 시각도 함께 적는다(1일 1번 제한은 API 가 home_region_changed_at 으로 확인)."""
        if self.eta_region is None:
            self.eta_region = EtaInstructorRegion(home_region=value or "", home_region_changed_at=now())
        elif self.eta_region.home_region != (value or ""):
            self.eta_region.home_region = value or ""
            self.eta_region.home_region_changed_at = now()

    @property
    def home_region_changed_at(self) -> datetime | None:
        return self.eta_region.home_region_changed_at if self.eta_region else None


class InstructorAdoptCount(Base):
    """학생 고민 답변 채택 수(2026-12-06 DB 협의). 강사·서비스(chulgeun|diary)마다 한 줄.

    보낸 쪽(출근해·기록해)이 같은 학생 3회 상한·선생님 추천을 적용해 센 값을 덮어쓴다(더하기 아님 → 중복·유실에 안전).
    줄이 없으면 0 으로 본다. 마크(반딧불·가로등·등대)는 합으로 읽을 때 계산하고 저장하지 않는다(app/counsel.py).
    새 표뿐이라 서버 시작 때 create_all 이 만든다(ALTER 없음).
    """
    __tablename__ = "instructor_adopt_counts"
    instructor_id: Mapped[int] = mapped_column(ForeignKey("instructors.user_id", ondelete="CASCADE"), primary_key=True)
    source: Mapped[str] = mapped_column(String(10), primary_key=True)  # 'chulgeun' | 'diary'
    adopt_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    answer_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # UTC


class InstructorField(Base):
    __tablename__ = "instructor_fields"
    id: Mapped[int] = mapped_column(primary_key=True)
    instructor_id: Mapped[int] = mapped_column(ForeignKey("instructors.user_id", ondelete="CASCADE"), index=True)
    field_id: Mapped[int | None] = mapped_column(ForeignKey("fields.id"), nullable=True, index=True)
    etc_name: Mapped[str] = mapped_column(String(40), default="")
    track: Mapped[str] = mapped_column(String(3))


class InstructorPlan(Base):
    __tablename__ = "instructor_plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    instructor_id: Mapped[int] = mapped_column(ForeignKey("instructors.user_id", ondelete="CASCADE"), index=True)
    field_key: Mapped[str] = mapped_column(String(80))  # f:<field_id> 또는 e:<track>:<이름>
    file_id: Mapped[int] = mapped_column(ForeignKey("files.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("instructor_id", "field_key"),)


class InstructorVideo(Base):
    __tablename__ = "instructor_videos"
    id: Mapped[int] = mapped_column(primary_key=True)
    instructor_id: Mapped[int] = mapped_column(ForeignKey("instructors.user_id", ondelete="CASCADE"), index=True)
    url: Mapped[str] = mapped_column(String(300))
    sort: Mapped[int] = mapped_column(Integer, default=0)


class Subscription(Base):
    __tablename__ = "subscriptions"
    id: Mapped[int] = mapped_column(primary_key=True)
    instructor_id: Mapped[int] = mapped_column(ForeignKey("instructors.user_id", ondelete="CASCADE"), index=True)
    plan: Mapped[str] = mapped_column(String(6), default="pro")
    started_at: Mapped[date] = mapped_column(Date)
    until: Mapped[date] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(20), default="admin")  # admin / payment / promotion
    payment_id: Mapped[str] = mapped_column(String(100), default="")
    memo: Mapped[str] = mapped_column(String(200), default="")
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    canceled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Posting(Base):
    __tablename__ = "postings"
    id: Mapped[int] = mapped_column(primary_key=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("teachers.user_id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(120))
    field_id: Mapped[int] = mapped_column(ForeignKey("fields.id"))
    target: Mapped[str] = mapped_column(String(100))
    hours: Mapped[int] = mapped_column(Integer)
    date: Mapped[date] = mapped_column(Date)
    region: Mapped[str] = mapped_column(String(10))
    budget: Mapped[str] = mapped_column(String(100))
    deadline: Mapped[date] = mapped_column(Date)
    headcount: Mapped[int] = mapped_column(Integer, default=1)
    desc: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(8), default="open", index=True)  # open / closed
    auto_closed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Application(Base):
    __tablename__ = "applications"
    id: Mapped[int] = mapped_column(primary_key=True)
    posting_id: Mapped[int] = mapped_column(ForeignKey("postings.id", ondelete="CASCADE"), index=True)
    instructor_id: Mapped[int] = mapped_column(ForeignKey("instructors.user_id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(120))
    plan: Mapped[str] = mapped_column(Text)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("files.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="submitted")  # submitted / selected / rejected
    consent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # 선생님 연락처 공개 동의
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    review_mail_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("posting_id", "instructor_id"),)


class Program(Base):
    __tablename__ = "programs"
    id: Mapped[int] = mapped_column(primary_key=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("teachers.user_id", ondelete="CASCADE"), index=True)
    school: Mapped[str] = mapped_column(String(100))
    manager: Mapped[str] = mapped_column(String(50))
    contact: Mapped[str] = mapped_column(String(50))
    name: Mapped[str] = mapped_column(String(120))
    type: Mapped[str] = mapped_column(String(30))
    period: Mapped[str] = mapped_column(String(60))
    target: Mapped[str] = mapped_column(String(60))
    students: Mapped[int | None] = mapped_column(Integer, nullable=True)
    instructors_needed: Mapped[int] = mapped_column(Integer, default=2)
    field_ids: Mapped[list] = mapped_column(JSON, default=list)
    budget: Mapped[str] = mapped_column(String(100), default="")
    memo: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="접수", index=True)  # 접수 / 검토중 / 확정 / 완료
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class ProgramAssignment(Base):
    __tablename__ = "program_assignments"
    id: Mapped[int] = mapped_column(primary_key=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id", ondelete="CASCADE"), index=True)
    instructor_id: Mapped[int] = mapped_column(ForeignKey("instructors.user_id", ondelete="CASCADE"))
    __table_args__ = (UniqueConstraint("program_id", "instructor_id"),)


class Review(Base):
    __tablename__ = "reviews"
    id: Mapped[int] = mapped_column(primary_key=True)
    instructor_id: Mapped[int] = mapped_column(ForeignKey("instructors.user_id", ondelete="CASCADE"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.user_id", ondelete="SET NULL"), nullable=True)
    application_id: Mapped[int | None] = mapped_column(ForeignKey("applications.id", ondelete="SET NULL"),
                                                       nullable=True, unique=True)
    field_id: Mapped[int | None] = mapped_column(ForeignKey("fields.id"), nullable=True)
    topic: Mapped[str] = mapped_column(String(120))
    hours: Mapped[int] = mapped_column(Integer)
    target: Mapped[str] = mapped_column(String(100))
    score: Mapped[int] = mapped_column(Integer)
    good: Mapped[str] = mapped_column(Text, default="")
    bad: Mapped[str] = mapped_column(Text, default="")
    comment: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list] = mapped_column(JSON, default=list)
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)  # 관리자가 숨긴 부적절 후기
    school: Mapped[str] = mapped_column(String(100), default="")  # 남긴 때의 학교(탈퇴해도 보이게)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Slot(Base):
    __tablename__ = "slots"
    id: Mapped[int] = mapped_column(primary_key=True)
    instructor_id: Mapped[int] = mapped_column(ForeignKey("instructors.user_id", ondelete="CASCADE"), index=True)
    date: Mapped[date] = mapped_column(Date)
    part: Mapped[str] = mapped_column(String(4))  # 오전 / 오후 / 종일
    memo: Mapped[str] = mapped_column(String(60), default="")


class Booking(Base):
    __tablename__ = "bookings"
    id: Mapped[int] = mapped_column(primary_key=True)
    instructor_id: Mapped[int] = mapped_column(ForeignKey("instructors.user_id", ondelete="CASCADE"), index=True)
    slot_id: Mapped[int | None] = mapped_column(ForeignKey("slots.id", ondelete="SET NULL"), nullable=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("teachers.user_id", ondelete="CASCADE"), index=True)
    date: Mapped[date] = mapped_column(Date)
    part: Mapped[str] = mapped_column(String(4))
    school: Mapped[str] = mapped_column(String(100))
    teacher_name: Mapped[str] = mapped_column(String(50))
    phone: Mapped[str] = mapped_column(String(40))
    addr: Mapped[str] = mapped_column(String(150), default="")
    target: Mapped[str] = mapped_column(String(100))
    topic: Mapped[str] = mapped_column(String(100))
    hours: Mapped[int] = mapped_column(Integer)
    memo: Mapped[str] = mapped_column(Text, default="")
    consent_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    status: Mapped[str] = mapped_column(String(8), default="신청")  # 신청 / 연락 완료 / 확정 / 불가
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Cert(Base):
    __tablename__ = "certs"
    id: Mapped[int] = mapped_column(primary_key=True)
    instructor_id: Mapped[int] = mapped_column(ForeignKey("instructors.user_id", ondelete="CASCADE"), index=True)
    field_id: Mapped[int] = mapped_column(ForeignKey("fields.id"))
    title: Mapped[str] = mapped_column(String(80))
    url: Mapped[str] = mapped_column(String(300))
    intro: Mapped[str] = mapped_column(String(100), default="")
    status: Mapped[str] = mapped_column(String(10), default="screening", index=True)
    return_why: Mapped[str] = mapped_column(String(200), default="")
    note: Mapped[str] = mapped_column(String(300), default="")  # 대표 메모
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    reviewing_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    decided_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    retry_notified: Mapped[bool] = mapped_column(Boolean, default=False)  # 보류 7일째 팝업
    retry_mailed: Mapped[bool] = mapped_column(Boolean, default=False)
    nudged_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # 추천 요청 알림 보낸 때


class CertRecommendation(Base):
    __tablename__ = "cert_recommendations"
    id: Mapped[int] = mapped_column(primary_key=True)
    cert_id: Mapped[int] = mapped_column(ForeignKey("certs.id", ondelete="CASCADE"), index=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("teachers.user_id", ondelete="CASCADE"), index=True)
    school: Mapped[str] = mapped_column(String(100), default="")  # 추천할 때의 학교(학교당 반영 인원 계산)
    score: Mapped[int] = mapped_column(Integer)
    opinion: Mapped[str] = mapped_column(Text)
    watched: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("cert_id", "teacher_id"),)


class CertSkip(Base):
    __tablename__ = "cert_skips"
    id: Mapped[int] = mapped_column(primary_key=True)
    cert_id: Mapped[int] = mapped_column(ForeignKey("certs.id", ondelete="CASCADE"), index=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("teachers.user_id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("cert_id", "teacher_id"),)


class ProfileView(Base):
    __tablename__ = "profile_views"
    id: Mapped[int] = mapped_column(primary_key=True)
    instructor_id: Mapped[int] = mapped_column(ForeignKey("instructors.user_id", ondelete="CASCADE"))
    viewer_teacher_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    viewed_on: Mapped[date] = mapped_column(Date)
    region: Mapped[str] = mapped_column(String(10), default="")
    level: Mapped[str] = mapped_column(String(30), default="")
    track: Mapped[str] = mapped_column(String(3), default="")
    source: Mapped[str] = mapped_column(String(8), default="detail")  # detail / impr(검색 노출)
    __table_args__ = (Index("ix_pv_inst_day", "instructor_id", "viewed_on", "source"),
                      UniqueConstraint("instructor_id", "viewer_teacher_id", "viewed_on", "source"))


class Article(Base):
    __tablename__ = "articles"
    id: Mapped[int] = mapped_column(primary_key=True)
    instructor_id: Mapped[int] = mapped_column(ForeignKey("instructors.user_id", ondelete="CASCADE"), index=True)
    application_id: Mapped[int | None] = mapped_column(ForeignKey("applications.id", ondelete="SET NULL"), nullable=True)
    inst_name: Mapped[str] = mapped_column(String(50))
    company: Mapped[str] = mapped_column(String(100), default="")
    school: Mapped[str] = mapped_column(String(100))
    principal: Mapped[str] = mapped_column(String(50), default="")
    region: Mapped[str] = mapped_column(String(10), default="")
    date: Mapped[date] = mapped_column(Date)
    topic: Mapped[str] = mapped_column(String(100))
    target: Mapped[str] = mapped_column(String(100))
    hours: Mapped[int] = mapped_column(Integer)
    acts: Mapped[list] = mapped_column(JSON, default=list)
    reacts: Mapped[list] = mapped_column(JSON, default=list)
    captions: Mapped[list] = mapped_column(JSON, default=list)
    photo_ids: Mapped[list] = mapped_column(JSON, default=list)
    note: Mapped[str] = mapped_column(String(200), default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    press: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(8), default="요청")  # 요청 / 게재완료
    title: Mapped[str] = mapped_column(String(200), default="")
    url: Mapped[str] = mapped_column(String(300), default="")
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class PressRelease(Base):
    __tablename__ = "press_releases"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), unique=True)
    instructor_id: Mapped[int] = mapped_column(ForeignKey("instructors.user_id", ondelete="CASCADE"), index=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("teachers.user_id", ondelete="CASCADE"), index=True)
    topic: Mapped[str] = mapped_column(String(120))
    text: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(5), default="new")  # new / read / used
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Settlement(Base):
    __tablename__ = "settlements"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(8))  # posting / program
    ref_id: Mapped[int] = mapped_column(Integer)  # application.id 또는 program.id
    amount: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="학교 입금 대기")
    invoice: Mapped[bool] = mapped_column(Boolean, default=False)
    memo: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("kind", "ref_id"),)


class Inquiry(Base):
    __tablename__ = "inquiries"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    role: Mapped[str] = mapped_column(String(12))
    who: Mapped[str] = mapped_column(String(120), default="")  # 보낸 때 이름·학교
    type: Mapped[str] = mapped_column(String(12))
    title: Mapped[str] = mapped_column(String(100))
    body: Mapped[str] = mapped_column(Text)
    reply: Mapped[str] = mapped_column(Text, default="")
    seen: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(8), default="접수")  # 접수 / 검토중 / 답변완료
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Notice(Base):
    __tablename__ = "notices"
    id: Mapped[int] = mapped_column(primary_key=True)
    target: Mapped[str] = mapped_column(String(12), default="all")  # all / teacher / instructor
    title: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(Text)
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[dict | list | int | float | str | bool | None] = mapped_column(JSON)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    admin_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[str] = mapped_column(String(80), default="")
    before: Mapped[dict | list | str | None] = mapped_column(JSON, nullable=True)
    after: Mapped[dict | list | str | None] = mapped_column(JSON, nullable=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)


class VerifyCode(Base):
    """교사 인증 6자리 코드(10분, 5번 틀리면 다시 받기)."""
    __tablename__ = "verify_codes"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(200), index=True)
    code_hash: Mapped[str] = mapped_column(String(100))
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class TeacherCodeRequest(Base):
    """교사인증코드 발급 신청(2026-12-06). 신청 → 관리자 승인(코드 메일)/반려 → 코드로 가입(used).

    코드 원문은 저장하지 않고 code_hash(email, code)만 둔다. 기간 지남은 상태가 아니라 code_expires_at 으로,
    5번 틀림(잠김)은 attempts >= 5 로 판단한다. 기존 teachers·verify_codes 표는 바꾸지 않으려고 새 표로 둔다.
    """
    __tablename__ = "teacher_code_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(200), index=True)  # email_norm(소문자)
    name: Mapped[str] = mapped_column(String(50))
    school: Mapped[str] = mapped_column(String(100))
    school_type: Mapped[str] = mapped_column(String(30))  # LEVELS[track] 값
    track: Mapped[str] = mapped_column(String(3))  # mid / voc
    region: Mapped[str] = mapped_column(String(10))
    phone: Mapped[str] = mapped_column(String(40), default="")
    memo: Mapped[str] = mapped_column(String(300), default="")
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)  # pending / approved / rejected / used
    reject_reason: Mapped[str] = mapped_column(String(300), default="")
    code_hash: Mapped[str] = mapped_column(String(100), default="")
    code_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    mailed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    decided_by: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 관리자 users.id(FK 없음, audit_logs 와 같음)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    agreed_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    __table_args__ = (Index("ix_tcr_email_status", "email", "status"),)


class RateEvent(Base):
    __tablename__ = "rate_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(120), index=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)


class MailLog(Base):
    __tablename__ = "mail_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    to: Mapped[str] = mapped_column(String(200), index=True)
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(30), default="")
    status: Mapped[str] = mapped_column(String(10), default="sent")  # sent / logged / failed / skipped
    error: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)


class ErrorLog(Base):
    """서버·화면 오류(명세서 9장 '서버 오류 알림'). 같은 오류는 한 줄로 묶어 횟수만 센다."""
    __tablename__ = "error_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    sig: Mapped[str] = mapped_column(String(64), unique=True)
    kind: Mapped[str] = mapped_column(String(8), default="server")  # server / client
    method: Mapped[str] = mapped_column(String(8), default="")
    path: Mapped[str] = mapped_column(String(200), default="")
    message: Mapped[str] = mapped_column(String(500), default="")
    trace: Mapped[str] = mapped_column(Text, default="")
    count: Mapped[int] = mapped_column(Integer, default=1)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    first_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    last_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    mailed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)


class PageViewDaily(Base):
    """접속 통계(명세서 9장). 날짜·화면·역할별 조회 수만 센다(IP·이름은 저장하지 않음)."""
    __tablename__ = "pageview_daily"
    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    path: Mapped[str] = mapped_column(String(80))
    role: Mapped[str] = mapped_column(String(12), default="guest")
    views: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (UniqueConstraint("day", "path", "role"),)


# ───────────── 에타(교사에타·강사에타 익명 게시판, 1:1 대화, 관리자 신고함) ─────────────
# 새 표만 더한다(기존 표 ALTER 없음). 서버가 켜질 때 create_all 이 만든다.
# 익명: user_id·sender_id·reporter_id·author_id 는 서버 안에서만 쓰고 이용자 응답에 내보내지 않는다.
# 탈퇴는 소프트 삭제(users.deleted)라 FK SET NULL 이 저절로 돌지 않는다 → auth.withdraw(s2)가 직접 NULL 로 바꾼다.
# 값 목록(board·category·reason 등)은 eta_rules.py(s2)에서 정한다. 아래 주석은 DB 협의 기준 값.
#
# [미사용 칸 — 2026-12-06 통합 검토 반영] routers/eta.py(s2)는 아래 칸을 읽거나 쓰지 않고 다른 값으로 뜻을 나타낸다.
# 표에는 남겨 두되(이미 만든 개발 DB 와 맞추려고, 기본값이 있어 넣을 때 문제 없음) 새 코드에서 쓰지 않는다.
#   EtaPost.hidden / EtaComment.hidden  → 관리자 숨김은 deleted=True 이고 deleted_by='admin'
#   EtaPost.cleared / EtaComment.cleared → '문제없음'은 그 대상의 EtaReport.status='kept'
#   EtaChat.closed                       → a_left·b_left 또는 상대가 탈퇴·정지(API 가 그때그때 계산)
#   EtaMessage.read_at                   → 읽음은 EtaChat.a_read_at·b_read_at
# EtaInstructorRegion(Instructor.home_region)·EtaReveal 은 routers/eta.py 가 실제로 쓴다(예전 개발판의 settings
# 'eta_rg:*'·'eta_rv:*' 방식은 쓰지 않음 — jobs.purge_eta 는 남아 있을 수 있는 eta_rv 줄도 함께 정리한다).
# 이 칸·표를 다시 쓰기로 하면 s2 와 같이 바꾼다.


class EtaInstructorRegion(Base):
    """강사에타 주 활동 지역(강사 1명에 한 줄). Instructor.home_region 으로 읽고 쓴다."""
    __tablename__ = "eta_instructor_regions"
    instructor_id: Mapped[int] = mapped_column(ForeignKey("instructors.user_id", ondelete="CASCADE"), primary_key=True)
    home_region: Mapped[str] = mapped_column(String(10), default="")  # util.REGIONS 중 하나, ''=아직 안 정함
    home_region_changed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class EtaPost(Base):
    __tablename__ = "eta_posts"
    id: Mapped[int] = mapped_column(primary_key=True)
    board: Mapped[str] = mapped_column(String(10), index=True)  # 교사에타 / 강사에타 구분 값
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    track: Mapped[str] = mapped_column(String(3), default="")  # 교사에타: Teacher.track(mid/voc), 그 밖에는 ''
    category: Mapped[str] = mapped_column(String(20), default="free")
    region: Mapped[str] = mapped_column(String(10), default="")  # 전국 또는 시·도
    title: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(Text)
    nickname: Mapped[str] = mapped_column(String(20), default="")  # anon=false 일 때만. ''=익명. 탈퇴하면 지움
    nick = synonym("nickname")  # 같은 칸의 다른 이름(예전 코드 호환용, 지금 routers/eta.py 는 nickname 을 씀)
    badge: Mapped[str] = mapped_column(String(20), default="")  # 쓴 순간의 표시(나중에 바뀌어도 그대로)
    like_count: Mapped[int] = mapped_column(Integer, default=0)
    comment_count: Mapped[int] = mapped_column(Integer, default=0)
    report_count: Mapped[int] = mapped_column(Integer, default=0)  # 중복 없는 신고한 사람 수
    blinded: Mapped[bool] = mapped_column(Boolean, default=False)
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)  # 미사용: 관리자 숨김은 deleted_by='admin'
    cleared: Mapped[bool] = mapped_column(Boolean, default=False)  # 미사용: '문제없음'은 EtaReport.status='kept'
    deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    deleted_by: Mapped[str] = mapped_column(String(6), default="")  # '' / user / admin
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    __table_args__ = (Index("ix_eta_posts_board_at", "board", "created_at"),
                      Index("ix_eta_posts_board_cat_at", "board", "category", "created_at"),
                      Index("ix_eta_posts_board_region_at", "board", "region", "created_at"))


class EtaComment(Base):
    __tablename__ = "eta_comments"
    id: Mapped[int] = mapped_column(primary_key=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("eta_posts.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    anon_no: Mapped[int] = mapped_column(Integer, default=0)  # 0=글쓴이, 1..N=이 글에서 처음 댓글 단 순서
    body: Mapped[str] = mapped_column(Text)
    badge: Mapped[str] = mapped_column(String(20), default="")
    report_count: Mapped[int] = mapped_column(Integer, default=0)
    blinded: Mapped[bool] = mapped_column(Boolean, default=False)
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)  # 미사용: 관리자 숨김은 deleted_by='admin'
    cleared: Mapped[bool] = mapped_column(Boolean, default=False)  # 미사용: '문제없음'은 EtaReport.status='kept'
    deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    deleted_by: Mapped[str] = mapped_column(String(6), default="")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    __table_args__ = (Index("ix_eta_comments_post_at", "post_id", "created_at"),)


class EtaLike(Base):
    """공감. 같은 사람이 같은 글에 두 번 못 누른다(DB 제약)."""
    __tablename__ = "eta_likes"
    id: Mapped[int] = mapped_column(primary_key=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("eta_posts.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("post_id", "user_id", name="uq_eta_like_post_user"),)


class EtaReport(Base):
    """신고. 같은 사람이 같은 대상을 두 번 못 신고한다(DB 제약).
    target_type: post / comment / message / chat(1:1 대화 전체 신고). snapshot 은 신고 순간의 신고된 글 한 개만 복사."""
    __tablename__ = "eta_reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    board: Mapped[str] = mapped_column(String(10), default="")
    target_type: Mapped[str] = mapped_column(String(8))
    target_id: Mapped[int] = mapped_column(Integer)
    post_id: Mapped[int | None] = mapped_column(ForeignKey("eta_posts.id", ondelete="SET NULL"), nullable=True)
    reporter_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reason: Mapped[str] = mapped_column(String(20), default="")
    detail: Mapped[str] = mapped_column(String(300), default="")
    snapshot: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(8), default="open", index=True)  # open / blinded / kept / deleted / done
    handled_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    handled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    memo: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    __table_args__ = (UniqueConstraint("target_type", "target_id", "reporter_id", name="uq_eta_report_target_reporter"),
                      Index("ix_eta_reports_status_at", "status", "created_at"))


class EtaChat(Base):
    """1:1 대화방. user_a < user_b 로 맞춰 저장한다. 차단·읽음·나감은 양쪽 칸으로 둔다."""
    __tablename__ = "eta_chats"
    id: Mapped[int] = mapped_column(primary_key=True)
    board: Mapped[str] = mapped_column(String(10))
    user_a: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    user_b: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    origin_post_id: Mapped[int | None] = mapped_column(ForeignKey("eta_posts.id", ondelete="SET NULL"), nullable=True)
    origin_title: Mapped[str] = mapped_column(String(120), default="")  # 시작한 글 제목(글을 지워도 남김)
    a_left: Mapped[bool] = mapped_column(Boolean, default=False)
    b_left: Mapped[bool] = mapped_column(Boolean, default=False)
    a_blocked: Mapped[bool] = mapped_column(Boolean, default=False)  # a 가 이 대화를 차단함
    b_blocked: Mapped[bool] = mapped_column(Boolean, default=False)
    a_read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    b_read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    closed: Mapped[bool] = mapped_column(Boolean, default=False)  # 미사용: 닫힘은 a_left·b_left·상대 상태로 계산
    last_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("board", "user_a", "user_b", name="uq_eta_chat_pair"),
                      Index("ix_eta_chats_a_last", "user_a", "last_at"),
                      Index("ix_eta_chats_b_last", "user_b", "last_at"))


class EtaMessage(Base):
    """1:1 대화 메시지. 1년 지나면 jobs.purge_eta_messages 가 지운다."""
    __tablename__ = "eta_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    chat_id: Mapped[int] = mapped_column(ForeignKey("eta_chats.id", ondelete="CASCADE"), index=True)
    sender_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    body: Mapped[str] = mapped_column(String(1000))
    read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # 미사용: 읽음은 EtaChat.*_read_at
    deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    __table_args__ = (Index("ix_eta_messages_chat_at", "chat_id", "created_at"),)


class EtaReveal(Base):
    """1:1 대화에서 내가 공개한 정보(되돌릴 수 없음). 공개한 순간의 이름·소개를 복사해 둔다. 탈퇴하면 지운다.
    routers/eta.py 의 '내 정보 공개'가 이 표에 쓴다(대화방마다 한 사람 한 줄).
    대화방을 지울 때 jobs.purge_eta 가 이 표와 settings 줄을 함께 직접 지운다(FK CASCADE 에만 기대지 않음)."""
    __tablename__ = "eta_reveals"
    id: Mapped[int] = mapped_column(primary_key=True)
    chat_id: Mapped[int] = mapped_column(ForeignKey("eta_chats.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    show_email: Mapped[bool] = mapped_column(Boolean, default=False)
    name: Mapped[str] = mapped_column(String(50), default="")
    info: Mapped[str] = mapped_column(String(200), default="")  # '선생님 · 학교' 또는 '강사 · 분야 3개'
    email: Mapped[str] = mapped_column(String(200), default="")  # show_email 일 때만
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("chat_id", "user_id", name="uq_eta_reveal_chat_user"),)


class EtaSanction(Base):
    """관리자의 에타 이용 정지(users 에 칸을 더하지 않으려고 따로 둠). until=NULL 이면 무기한."""
    __tablename__ = "eta_sanctions"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reason: Mapped[str] = mapped_column(String(300), default="")
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class VisitorDaily(Base):
    """하루 방문자 수 세기용. 브라우저마다 만든 무작위 값을 서버 비밀값으로 다시 섞어 저장(되돌릴 수 없음)."""
    __tablename__ = "visitor_daily"
    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    vid: Mapped[str] = mapped_column(String(32))
    role: Mapped[str] = mapped_column(String(12), default="guest")
    __table_args__ = (UniqueConstraint("day", "vid"),)
