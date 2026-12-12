"""PHASE 10: 서비스별 AI 정책(services.ai_policy)

Revision ID: 20261201_0004
Revises: 20261201_0003
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '20261201_0004'
down_revision = '20261201_0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('services', sa.Column('ai_policy', postgresql.JSONB(astext_type=sa.Text()),
                                        server_default=sa.text("'{}'::jsonb"), nullable=False))


def downgrade() -> None:
    op.drop_column('services', 'ai_policy')
