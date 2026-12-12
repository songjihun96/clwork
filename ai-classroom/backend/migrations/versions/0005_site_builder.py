"""chat site builder

채팅으로 사이트 만들기: 프로젝트 작업본 파일(student_projects.site_files)과 프로젝트에 묶인 AI 대화(ai_conversations.project_id).

Revision ID: 5b1d2e7c9a10
Revises: ab8748777a24
Create Date: 2026-11-29 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '5b1d2e7c9a10'
down_revision: Union[str, Sequence[str], None] = 'ab8748777a24'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('student_projects', schema=None) as batch_op:
        batch_op.add_column(sa.Column('site_files', sa.JSON(), nullable=True))

    with op.batch_alter_table('ai_conversations', schema=None) as batch_op:
        batch_op.add_column(sa.Column('project_id', sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f('ix_ai_conversations_project_id'), ['project_id'], unique=False)
        batch_op.create_foreign_key('fk_ai_conversations_project_id', 'student_projects', ['project_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    with op.batch_alter_table('ai_conversations', schema=None) as batch_op:
        batch_op.drop_constraint('fk_ai_conversations_project_id', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_ai_conversations_project_id'))
        batch_op.drop_column('project_id')

    with op.batch_alter_table('student_projects', schema=None) as batch_op:
        batch_op.drop_column('site_files')
