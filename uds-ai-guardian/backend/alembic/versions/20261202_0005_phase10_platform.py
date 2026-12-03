"""PHASE 9 후반·10: 서비스별 수집 설정, AI 429 상태, 작업 중단(interrupted), 서비스 시험 환경 점검 기록

Revision ID: 20261202_0005
Revises: 20261201_0004
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '20261202_0005'
down_revision = '20261201_0004'
branch_labels = None
depends_on = None

FIX_OLD = ("queued", "generating", "generated", "needs_special_review", "testing", "tests_failed", "tests_passed",
           "awaiting_approval", "approved", "rejected", "rework_requested", "review_requested", "deploying", "deployed",
           "rolled_back", "deploy_failed", "failed", "blocked", "cancelled")
AIR_OLD = ("succeeded", "failed", "refused", "skipped_budget", "skipped_disabled", "blocked_no_key")


def _in(vals) -> str:
    return ",".join(f"'{v}'" for v in vals)


def upgrade() -> None:
    op.add_column('services', sa.Column('collect_policy', postgresql.JSONB(astext_type=sa.Text()),
                                        server_default=sa.text("'{}'::jsonb"), nullable=False))
    op.drop_constraint('ck_air_status', 'ai_runs', type_='check')
    op.create_check_constraint('ck_air_status', 'ai_runs', f"status IN ({_in(AIR_OLD + ('rate_limited',))})")
    op.drop_constraint('ck_fix_status', 'fix_jobs', type_='check')
    op.create_check_constraint('ck_fix_status', 'fix_jobs', f"status IN ({_in(FIX_OLD + ('interrupted',))})")
    op.add_column('test_runs', sa.Column('service_id', sa.Uuid(), nullable=True))
    op.create_foreign_key('fk_test_runs_service', 'test_runs', 'services', ['service_id'], ['id'], ondelete='CASCADE')
    op.create_index('ix_test_runs_service', 'test_runs', ['service_id', 'created_at'])
    op.alter_column('test_runs', 'fix_job_id', existing_type=sa.Uuid(), nullable=True)
    op.drop_constraint('ck_tr_stage', 'test_runs', type_='check')
    op.create_check_constraint('ck_tr_stage', 'test_runs', "stage IN ('baseline','after','service')")


def downgrade() -> None:
    op.execute("DELETE FROM test_runs WHERE stage = 'service' OR fix_job_id IS NULL")
    op.drop_constraint('ck_tr_stage', 'test_runs', type_='check')
    op.create_check_constraint('ck_tr_stage', 'test_runs', "stage IN ('baseline','after')")
    op.alter_column('test_runs', 'fix_job_id', existing_type=sa.Uuid(), nullable=False)
    op.drop_index('ix_test_runs_service', table_name='test_runs')
    op.drop_constraint('fk_test_runs_service', 'test_runs', type_='foreignkey')
    op.drop_column('test_runs', 'service_id')
    op.execute("UPDATE fix_jobs SET status = 'failed' WHERE status = 'interrupted'")
    op.drop_constraint('ck_fix_status', 'fix_jobs', type_='check')
    op.create_check_constraint('ck_fix_status', 'fix_jobs', f"status IN ({_in(FIX_OLD)})")
    op.execute("UPDATE ai_runs SET status = 'failed' WHERE status = 'rate_limited'")
    op.drop_constraint('ck_air_status', 'ai_runs', type_='check')
    op.create_check_constraint('ck_air_status', 'ai_runs', f"status IN ({_in(AIR_OLD)})")
    op.drop_column('services', 'collect_policy')
