"""강사 프로필(기관 안에서 공개되는 강사 소개)."""

from typing import Optional

from sqlalchemy import JSON, Boolean, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..core.db import Base, IdMixin, TenantMixin, TimestampMixin


class InstructorProfile(IdMixin, TenantMixin, TimestampMixin, Base):
    """강사 한 명의 소개. 공개(public)일 때만 학습자에게 보인다."""

    __tablename__ = "instructor_profiles"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    display_name: Mapped[Optional[str]] = mapped_column(String(60))   # 비우면 계정 이름
    headline: Mapped[Optional[str]] = mapped_column(String(120))      # 한 줄 소개
    bio: Mapped[Optional[str]] = mapped_column(Text)                  # 소개(간단한 서식)
    career: Mapped[Optional[str]] = mapped_column(Text)               # 경력(한 줄에 하나)
    specialties: Mapped[list] = mapped_column(JSON, default=list)     # 분야 태그
    links: Mapped[dict] = mapped_column(JSON, default=dict)           # website·youtube·instagram·blog
    photo_key: Mapped[Optional[str]] = mapped_column(String(300))
    public: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (UniqueConstraint("tenant_id", "user_id", name="uq_instructor_profile_user"),)
