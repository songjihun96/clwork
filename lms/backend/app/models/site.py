"""기관(강사) 사이트 꾸미기: 블록으로 만든 공개 페이지와 게시 기록."""

from datetime import datetime
from typing import Optional

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..core.db import Base, IdMixin, TenantMixin, TimestampMixin


class SitePage(IdMixin, TenantMixin, TimestampMixin, Base):
    """slug 'home' 은 첫 화면. draft 는 편집 중, published 는 방문자에게 보이는 것."""

    __tablename__ = "site_pages"
    slug: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(100))
    in_menu: Mapped[bool] = mapped_column(Boolean, default=True)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    draft: Mapped[dict] = mapped_column(JSON, default=dict)
    published: Mapped[Optional[dict]] = mapped_column(JSON(none_as_null=True))  # 내리면 진짜 NULL
    published_at: Mapped[Optional[datetime]]
    updated_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    __table_args__ = (UniqueConstraint("tenant_id", "slug", name="uq_site_page_slug"),)


class SitePageVersion(IdMixin, TenantMixin, TimestampMixin, Base):
    """게시할 때마다 남는 판. 예전 판으로 되돌릴 수 있다(페이지마다 최근 30개)."""

    __tablename__ = "site_page_versions"
    page_id: Mapped[int] = mapped_column(ForeignKey("site_pages.id", ondelete="CASCADE"), index=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    note: Mapped[Optional[str]] = mapped_column(String(200))
    created_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
