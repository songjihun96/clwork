"""여러 기관 계정 잇기(users.account_group)

Revision ID: 0004
Revises: 0003
"""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users", schema=None) as b:
        b.add_column(sa.Column("account_group", sa.String(length=32), nullable=True))
        b.create_index(b.f("ix_users_account_group"), ["account_group"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("users", schema=None) as b:
        b.drop_index(b.f("ix_users_account_group"))
        b.drop_column("account_group")
