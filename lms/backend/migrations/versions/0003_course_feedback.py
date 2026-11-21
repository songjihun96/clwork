"""강의 공개 댓글·기록지

Revision ID: 0003
Revises: 0002
"""
import os

from alembic import op
import sqlalchemy as sa
import app.core.db

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TABLES = ("course_comments", "course_reflections")


def _common():
    return [
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("created_at", app.core.db.UTCDateTime(), nullable=False),
        sa.Column("updated_at", app.core.db.UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(["course_id"], ["courses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    ]


def upgrade() -> None:
    op.create_table("course_comments",
                    sa.Column("course_id", sa.Integer(), nullable=False),
                    sa.Column("user_id", sa.Integer(), nullable=False),
                    sa.Column("body", sa.Text(), nullable=False),
                    sa.Column("hidden", sa.Boolean(), nullable=False),
                    *_common())
    op.create_table("course_reflections",
                    sa.Column("course_id", sa.Integer(), nullable=False),
                    sa.Column("user_id", sa.Integer(), nullable=False),
                    sa.Column("impressions", sa.Text(), nullable=True),
                    sa.Column("action_plan", sa.Text(), nullable=True),
                    *_common(),
                    sa.UniqueConstraint("course_id", "user_id", name="uq_reflection_once"))
    for t in TABLES:
        with op.batch_alter_table(t, schema=None) as b:
            b.create_index(b.f(f"ix_{t}_course_id"), ["course_id"], unique=False)
            b.create_index(b.f(f"ix_{t}_tenant_id"), ["tenant_id"], unique=False)
    # 0002 의 행 수준 보안을 쓰는 서버라면 새 표에도 같은 정책을 건다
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
    for t in TABLES:
        op.drop_table(t)
