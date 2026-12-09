"""활동형 포트폴리오(포트폴리오 허브) 데이터 모델.

기존 블록형 포트폴리오(models.Portfolio/PortfolioPage/PortfolioBlock/PortfolioImage)
와는 **완전히 다른 표**다. 이름에 모두 `pf_` 를 붙여 기존 표와 부딪치지 않게 하고,
기존 표에는 칸 하나도 더하지 않는다 — 그래서 기동 시 `create_all` 이 새 표만
만들고 운영 데이터는 그대로다(운영용 SQL 은 `migrations/` 참고).

모든 표에 `owner_id` 를 둔다. 권한 검사를 활동 → 학생으로 한 번 더 따라가지
않고, 표마다 바로 `owner_id == user.id` 로 막을 수 있게 하기 위해서다(IDOR 방지).
"""

from datetime import datetime

from sqlalchemy import (
    Boolean, Column, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint,
)

from ..database import Base


class PfActivity(Base):
    """포트폴리오 활동 한 건(지시서의 Portfolio). 제목만 있어도 만들 수 있다."""

    __tablename__ = "pf_activities"

    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String(150), nullable=False, default="")
    summary = Column(String(500), default="")          # 활동 소개(한두 문장)
    description = Column(Text, default="")             # 상세 설명
    category = Column(String(30), default="etc", index=True)
    start_date = Column(Date, nullable=True, index=True)
    end_date = Column(Date, nullable=True)
    process = Column(Text, default="")                 # 활동 과정
    role = Column(String(300), default="")             # 담당 역할
    skills_json = Column(Text, default="[]")           # 사용 기술 및 역량
    outcome = Column(Text, default="")                 # 활동 결과
    achievements = Column(Text, default="")            # 성과
    links_json = Column(Text, default="[]")            # 참고 링크 [{label,url}]
    # private: 나만 / link: 공유 링크로만 / public: 공개 페이지에 노출
    visibility = Column(String(10), default="private", index=True)
    status = Column(String(10), default="draft", index=True)   # draft / published
    cover_media_id = Column(Integer, nullable=True)
    # 기록해 학년도·학기·학년. 시작일로 자동 계산하되 학생이 고칠 수 있다.
    school_year = Column(Integer, nullable=True, index=True)
    semester = Column(Integer, nullable=True)          # 1 / 2
    grade = Column(Integer, nullable=True)             # 1~3
    is_featured = Column(Boolean, default=False)       # 대표 활동
    ai_used = Column(Boolean, default=False)           # AI 문구를 반영한 적이 있는지
    # 관리자 공개 제한. 켜지면 본인 외에는 아무도 못 본다(본인 화면엔 사유 표시).
    admin_hidden = Column(Boolean, default=False, index=True)
    hidden_reason = Column(String(300), default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PfMedia(Base):
    """활동에 붙은 사진 또는 파일(지시서의 PortfolioImage / PortfolioFile).

    storage_key 는 EXIF 를 지운 원본이며 소유자만 받을 수 있다. 공개 화면은
    web_key / thumb_key(WebP) 만 쓴다. 파일은 정적 경로로 노출하지 않고 항상
    권한을 확인하는 API 가 스트리밍한다.
    """

    __tablename__ = "pf_media"

    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    activity_id = Column(Integer, ForeignKey("pf_activities.id"), nullable=True, index=True)
    kind = Column(String(10), nullable=False, default="image")     # image / file
    original_name = Column(String(200), default="")
    mime = Column(String(100), default="")
    ext = Column(String(10), default="")
    size_bytes = Column(Integer, default=0)                         # 저장된 파일 합계
    storage_key = Column(String(300), nullable=False)
    web_key = Column(String(300), default="")
    thumb_key = Column(String(300), default="")
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)
    caption = Column(String(500), default="")
    alt_text = Column(String(300), default="")
    sort_order = Column(Integer, default=0)
    # 파일(PDF 등)은 공개 페이지에 내보낼지 따로 정한다. 기관 내부 자료가 실수로
    # 나가지 않도록 기본은 꺼 둔다. 사진은 활동 공개 범위를 따른다.
    is_public = Column(Boolean, default=False)
    admin_hidden = Column(Boolean, default=False, index=True)
    checksum = Column(String(64), default="")
    created_at = Column(DateTime, default=datetime.utcnow)


class PfTag(Base):
    __tablename__ = "pf_tags"
    __table_args__ = (UniqueConstraint("activity_id", "tag", name="uq_pf_tag"),)

    id = Column(Integer, primary_key=True)
    activity_id = Column(Integer, ForeignKey("pf_activities.id"), nullable=False, index=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    tag = Column(String(30), nullable=False, index=True)


class PfReference(Base):
    """활동 ↔ 기존 기록(일지 등) 연결. 원본은 참조만 하고 절대 고치지 않는다."""

    __tablename__ = "pf_references"
    __table_args__ = (UniqueConstraint("activity_id", "ref_type", "ref_id", name="uq_pf_ref"),)

    id = Column(Integer, primary_key=True)
    activity_id = Column(Integer, ForeignKey("pf_activities.id"), nullable=False, index=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    ref_type = Column(String(20), nullable=False, default="journal")
    ref_id = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class PfProfile(Base):
    """학생 한 명의 공개 포트폴리오 페이지 설정. 개인정보는 기본 비공개."""

    __tablename__ = "pf_profiles"

    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False, unique=True)
    public_id = Column(String(32), nullable=False, unique=True, index=True)
    display_name = Column(String(60), default="")
    headline = Column(String(150), default="")       # 한 줄 소개
    bio = Column(Text, default="")                   # 자기소개
    skills_json = Column(Text, default="[]")         # 주요 역량
    links_json = Column(Text, default="[]")          # 외부 링크
    contact_email = Column(String(120), default="")
    contact_phone = Column(String(30), default="")
    show_contact = Column(Boolean, default=False)
    show_school = Column(Boolean, default=False)
    show_timeline = Column(Boolean, default=True)
    show_gallery = Column(Boolean, default=True)
    # private: 아무도 / link: 공유 링크로만 / public: 주소를 아는 누구나
    page_visibility = Column(String(10), default="private")
    allow_indexing = Column(Boolean, default=False)  # public 일 때만 의미가 있다
    avatar_media_id = Column(Integer, nullable=True)
    featured_json = Column(Text, default="[]")       # 대표 포트폴리오 id 목록(순서 유지)
    admin_hidden = Column(Boolean, default=False)
    hidden_reason = Column(String(300), default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PfShareLink(Base):
    """공유 링크. 토큰 원문은 저장하지 않는다(SHA-256 해시만)."""

    __tablename__ = "pf_share_links"

    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    scope = Column(String(10), nullable=False, default="profile")   # profile / activity
    activity_id = Column(Integer, ForeignKey("pf_activities.id"), nullable=True, index=True)
    token_hash = Column(String(64), nullable=False, unique=True, index=True)
    token_hint = Column(String(8), default="")       # 목록에서 구분용 앞 4글자
    label = Column(String(60), default="")
    expires_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    view_count = Column(Integer, default=0)
    last_viewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class PfDraft(Base):
    """임시저장·자동저장. activity_id 가 비어 있으면 아직 만들지 않은 새 글이다."""

    __tablename__ = "pf_drafts"
    __table_args__ = (UniqueConstraint("owner_id", "activity_key", name="uq_pf_draft"),)

    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    # activity_id 는 NULL 끼리 UNIQUE 가 안 걸리므로, "new" 또는 id 문자열을 열쇠로 쓴다.
    activity_key = Column(String(20), nullable=False, default="new")
    activity_id = Column(Integer, nullable=True)
    data_json = Column(Text, default="{}")
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PfHistory(Base):
    """활동 수정 이력. 수정·AI 반영·복원 직전의 모습을 그대로 남긴다."""

    __tablename__ = "pf_history"

    id = Column(Integer, primary_key=True)
    activity_id = Column(Integer, ForeignKey("pf_activities.id"), nullable=False, index=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    reason = Column(String(20), default="update")    # update / ai_apply / restore
    snapshot_json = Column(Text, default="{}")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class PfExport(Base):
    """PDF 생성 기록(통계·이력용). 파일 자체는 저장하지 않는다."""

    __tablename__ = "pf_exports"

    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    options_json = Column(Text, default="{}")
    activity_count = Column(Integer, default=0)
    page_count = Column(Integer, default=0)
    size_bytes = Column(Integer, default=0)
    status = Column(String(10), default="done")      # done / failed
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class PfAiHistory(Base):
    """AI 결과. 화면에 먼저 보여주고, 학생이 승인한 것만 원문에 반영한다."""

    __tablename__ = "pf_ai_history"

    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    activity_id = Column(Integer, ForeignKey("pf_activities.id"), nullable=True, index=True)
    media_id = Column(Integer, nullable=True)
    kind = Column(String(30), nullable=False, index=True)  # text/guide/photo/organize/review
    field = Column(String(30), default="")
    action = Column(String(30), default="")
    original = Column(Text, default="")              # 요청 시점의 사용자 원문
    output_json = Column(Text, default="{}")
    status = Column(String(12), default="queued", index=True)  # queued/pending/applied/discarded/failed
    job_id = Column(Integer, nullable=True, index=True)
    error = Column(String(300), default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    applied_at = Column(DateTime, nullable=True)


class PfReport(Base):
    """공개 페이지 신고. 신고자 IP 는 해시로만 남긴다."""

    __tablename__ = "pf_reports"

    id = Column(Integer, primary_key=True)
    target_type = Column(String(10), nullable=False)   # profile / activity / media
    target_id = Column(Integer, nullable=False)
    owner_id = Column(Integer, nullable=True, index=True)
    reason = Column(String(30), default="other")
    detail = Column(String(500), default="")
    reporter_hash = Column(String(64), default="")
    status = Column(String(12), default="open", index=True)   # open / resolved / dismissed
    handled_by = Column(Integer, nullable=True)
    handled_note = Column(String(300), default="")
    handled_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
