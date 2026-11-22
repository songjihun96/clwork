"""강사 프로필

Revision ID: 0008
Revises: 0007
"""
import os

from alembic import op
import sqlalchemy as sa
import app.core.db

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

DT = app.core.db.UTCDateTime


def upgrade() -> None:
    op.create_table("instructor_profiles",
                    sa.Column("id", sa.Integer(), nullable=False),
                    sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("display_name", sa.String(60)),
                    sa.Column("headline", sa.String(120)),
                    sa.Column("bio", sa.Text()),
                    sa.Column("career", sa.Text()),
                    sa.Column("specialties", sa.JSON(), nullable=False),
                    sa.Column("links", sa.JSON(), nullable=False),
                    sa.Column("photo_key", sa.String(300)),
                    sa.Column("public", sa.Boolean(), nullable=False),
                    sa.Column("created_at", DT(), nullable=False),
                    sa.Column("updated_at", DT(), nullable=False),
                    sa.PrimaryKeyConstraint("id"),
                    sa.UniqueConstraint("tenant_id", "user_id", name="uq_instructor_profile_user"))
    op.create_index("ix_instructor_profiles_tenant_id", "instructor_profiles", ["tenant_id"])
    op.create_index("ix_instructor_profiles_user_id", "instructor_profiles", ["user_id"])
    bind = op.get_bind()
    if bind.dialect.name == "postgresql" and os.getenv("DB_ENFORCE_RLS", "0") in ("1", "true", "on"):
        cond = "tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::int"
        op.execute('ALTER TABLE "instructor_profiles" ENABLE ROW LEVEL SECURITY')
        op.execute('ALTER TABLE "instructor_profiles" FORCE ROW LEVEL SECURITY')
        op.execute(f"""CREATE POLICY tenant_isolation ON "instructor_profiles" USING (
            current_setting('app.bypass_rls', true) = 'on' OR {cond}
        ) WITH CHECK (current_setting('app.bypass_rls', true) = 'on' OR {cond})""")


def downgrade() -> None:
    op.drop_table("instructor_profiles")
