"""사이트 꾸미기: 페이지·게시 기록

Revision ID: 0007
Revises: 0006
"""
import os

from alembic import op
import sqlalchemy as sa
import app.core.db

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

DT = app.core.db.UTCDateTime
TABLES = ("site_pages", "site_page_versions")


def _common():
    return [sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_at", DT(), nullable=False),
            sa.Column("updated_at", DT(), nullable=False),
            sa.PrimaryKeyConstraint("id")]


def upgrade() -> None:
    op.create_table("site_pages",
                    sa.Column("slug", sa.String(60), nullable=False),
                    sa.Column("title", sa.String(100), nullable=False),
                    sa.Column("in_menu", sa.Boolean(), nullable=False),
                    sa.Column("sort", sa.Integer(), nullable=False),
                    sa.Column("draft", sa.JSON(), nullable=False),
                    sa.Column("published", sa.JSON()),
                    sa.Column("published_at", DT()),
                    sa.Column("updated_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
                    *_common(),
                    sa.UniqueConstraint("tenant_id", "slug", name="uq_site_page_slug"))
    op.create_table("site_page_versions",
                    sa.Column("page_id", sa.Integer(), sa.ForeignKey("site_pages.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("data", sa.JSON(), nullable=False),
                    sa.Column("note", sa.String(200)),
                    sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
                    *_common())
    op.create_index("ix_site_pages_tenant_id", "site_pages", ["tenant_id"])
    op.create_index("ix_site_page_versions_tenant_id", "site_page_versions", ["tenant_id"])
    op.create_index("ix_site_page_versions_page_id", "site_page_versions", ["page_id"])
    bind = op.get_bind()
    if bind.dialect.name == "postgresql" and os.getenv("DB_ENFORCE_RLS", "0") in ("1", "true", "on"):
        cond = "tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::int"
        for t in TABLES:
            op.execute(f'ALTER TABLE "{t}" ENABLE ROW LEVEL SECURITY')
            op.execute(f'ALTER TABLE "{t}" FORCE ROW LEVEL SECURITY')
            op.execute(f"""CREATE POLICY tenant_isolation ON "{t}" USING (
                current_setting('app.bypass_rls', true) = 'on' OR {cond}
            ) WITH CHECK (current_setting('app.bypass_rls', true) = 'on' OR {cond})""")


def downgrade() -> None:
    op.drop_table("site_page_versions")
    op.drop_table("site_pages")
