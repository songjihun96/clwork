"""PHASE 3 오류 수집: 수집 이벤트 칸, 5단계 심각도(level→severity 옮김), 인스턴스·상태·헬스체크·시간별 횟수 표

Revision ID: 20261201_0002
Revises: 0001
Create Date: 2026-12-01 21:09:26.059084
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '20261201_0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('health_checks',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('service_id', sa.UUID(), nullable=False),
    sa.Column('environment_id', sa.UUID(), nullable=True),
    sa.Column('checked_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('source', sa.String(length=8), nullable=False),
    sa.Column('name', sa.String(length=64), nullable=False),
    sa.Column('ok', sa.Boolean(), nullable=False),
    sa.Column('status_code', sa.Integer(), nullable=True),
    sa.Column('latency_ms', sa.Integer(), nullable=True),
    sa.Column('detail', sa.String(length=300), nullable=False),
    sa.CheckConstraint("source IN ('sdk','probe')", name='ck_hc_source'),
    sa.ForeignKeyConstraint(['environment_id'], ['service_environments.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['service_id'], ['services.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_health_checks_service_time', 'health_checks', ['service_id', 'checked_at'], unique=False)
    op.create_table('service_instances',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('service_id', sa.UUID(), nullable=False),
    sa.Column('environment_id', sa.UUID(), nullable=True),
    sa.Column('instance_key', sa.String(length=64), nullable=False),
    sa.Column('host_label', sa.String(length=64), nullable=False),
    sa.Column('sdk', sa.String(length=64), nullable=False),
    sa.Column('release', sa.String(length=64), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_report_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_status', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['environment_id'], ['service_environments.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['service_id'], ['services.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('service_id', 'instance_key')
    )
    op.create_index('ix_service_instances_last', 'service_instances', ['service_id', 'last_report_at'], unique=False)
    op.create_table('error_counts',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('service_id', sa.UUID(), nullable=False),
    sa.Column('group_id', sa.UUID(), nullable=False),
    sa.Column('bucket', sa.DateTime(timezone=True), nullable=False),
    sa.Column('count', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['group_id'], ['error_groups.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['service_id'], ['services.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('group_id', 'bucket')
    )
    op.create_index('ix_error_counts_service_bucket', 'error_counts', ['service_id', 'bucket'], unique=False)
    op.create_table('metric_samples',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('service_id', sa.UUID(), nullable=False),
    sa.Column('instance_id', sa.UUID(), nullable=True),
    sa.Column('recorded_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('requests', sa.Integer(), nullable=False),
    sa.Column('errors_5xx', sa.Integer(), nullable=False),
    sa.Column('errors_4xx', sa.Integer(), nullable=False),
    sa.Column('p50_ms', sa.Integer(), nullable=True),
    sa.Column('p95_ms', sa.Integer(), nullable=True),
    sa.Column('max_ms', sa.Integer(), nullable=True),
    sa.Column('cpu_percent', sa.Float(), nullable=True),
    sa.Column('mem_percent', sa.Float(), nullable=True),
    sa.Column('disk_percent', sa.Float(), nullable=True),
    sa.Column('proc_rss_mb', sa.Float(), nullable=True),
    sa.Column('db_ok', sa.Boolean(), nullable=True),
    sa.Column('db_latency_ms', sa.Integer(), nullable=True),
    sa.Column('extra', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.ForeignKeyConstraint(['instance_id'], ['service_instances.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['service_id'], ['services.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_metric_samples_service_time', 'metric_samples', ['service_id', 'recorded_at'], unique=False)
    op.add_column('error_events', sa.Column('event_id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False))
    op.add_column('error_events', sa.Column('instance_id', sa.UUID(), nullable=True))
    op.add_column('error_events', sa.Column('source', sa.String(length=16), server_default='backend', nullable=False))
    op.add_column('error_events', sa.Column('kind', sa.String(length=32), server_default='exception', nullable=False))
    op.add_column('error_events', sa.Column('error_type', sa.String(length=120), server_default='', nullable=False))
    op.add_column('error_events', sa.Column('fingerprint', sa.String(length=64), server_default='', nullable=False))
    op.add_column('error_events', sa.Column('location', sa.String(length=300), server_default='', nullable=False))
    op.add_column('error_events', sa.Column('received_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False))
    op.add_column('error_events', sa.Column('severity', sa.String(length=16), server_default='medium', nullable=False))
    op.execute("UPDATE error_events SET severity = CASE level WHEN 'critical' THEN 'critical' WHEN 'warning' THEN 'low' ELSE 'medium' END")
    op.add_column('error_events', sa.Column('occurrence_count', sa.Integer(), server_default='1', nullable=False))
    op.add_column('error_events', sa.Column('request_method', sa.String(length=10), server_default='', nullable=False))
    op.add_column('error_events', sa.Column('http_status', sa.Integer(), nullable=True))
    op.add_column('error_events', sa.Column('processing_ms', sa.Integer(), nullable=True))
    op.add_column('error_events', sa.Column('browser', sa.String(length=64), server_default='', nullable=False))
    op.add_column('error_events', sa.Column('os', sa.String(length=64), server_default='', nullable=False))
    op.add_column('error_events', sa.Column('pii_suspect', sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column('error_events', sa.Column('ai_eligible', sa.Boolean(), server_default=sa.false(), nullable=False))
    op.create_unique_constraint('uq_error_events_event_id', 'error_events', ['event_id'])
    op.create_foreign_key('fk_error_events_instance', 'error_events', 'service_instances', ['instance_id'], ['id'], ondelete='SET NULL')
    op.drop_constraint('ck_ee_level', 'error_events', type_='check')
    op.drop_column('error_events', 'level')
    op.create_check_constraint('ck_ee_severity', 'error_events', "severity IN ('critical','high','medium','low','info')")
    op.add_column('error_groups', sa.Column('severity', sa.String(length=16), server_default='medium', nullable=False))
    op.execute("UPDATE error_groups SET severity = CASE level WHEN 'critical' THEN 'critical' WHEN 'warning' THEN 'low' ELSE 'medium' END")
    op.add_column('error_groups', sa.Column('severity_source', sa.String(length=8), server_default='rule', nullable=False))
    op.add_column('error_groups', sa.Column('severity_reason', sa.String(length=200), server_default='', nullable=False))
    op.add_column('error_groups', sa.Column('status_changed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('error_groups', sa.Column('status_changed_by_id', sa.UUID(), nullable=True))
    op.add_column('error_groups', sa.Column('stored_count', sa.Integer(), server_default='0', nullable=False))
    op.add_column('error_groups', sa.Column('last_release', sa.String(length=64), server_default='', nullable=False))
    op.add_column('error_groups', sa.Column('last_notified_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('error_groups', sa.Column('kind', sa.String(length=32), server_default='exception', nullable=False))
    op.create_index('ix_error_groups_severity', 'error_groups', ['severity'], unique=False)
    op.create_foreign_key('fk_error_groups_status_by', 'error_groups', 'users', ['status_changed_by_id'], ['id'], ondelete='SET NULL')
    op.drop_constraint('ck_eg_level', 'error_groups', type_='check')
    op.drop_column('error_groups', 'level')
    op.create_check_constraint('ck_eg_severity', 'error_groups', "severity IN ('critical','high','medium','low','info')")
    op.create_check_constraint('ck_eg_sev_source', 'error_groups', "severity_source IN ('rule','admin')")
    op.drop_constraint('ck_cred_kind', 'service_credentials', type_='check')
    op.create_check_constraint('ck_cred_kind', 'service_credentials', "kind IN ('ops_room_token','api_token','webhook_secret','ingest_key','other')")



def downgrade() -> None:
    op.execute("DELETE FROM service_credentials WHERE kind = 'ingest_key'")
    op.drop_constraint('ck_cred_kind', 'service_credentials', type_='check')
    op.create_check_constraint('ck_cred_kind', 'service_credentials', "kind IN ('ops_room_token','api_token','webhook_secret','other')")
    op.drop_constraint('ck_eg_sev_source', 'error_groups', type_='check')
    op.drop_constraint('ck_eg_severity', 'error_groups', type_='check')
    op.add_column('error_groups', sa.Column('level', sa.VARCHAR(length=16), server_default='error', nullable=False))
    op.execute("UPDATE error_groups SET level = CASE WHEN severity = 'critical' THEN 'critical' WHEN severity IN ('low','info') THEN 'warning' ELSE 'error' END")
    op.create_check_constraint('ck_eg_level', 'error_groups', "level IN ('critical','error','warning')")
    op.drop_constraint('fk_error_groups_status_by', 'error_groups', type_='foreignkey')
    op.drop_index('ix_error_groups_severity', table_name='error_groups')
    for c in ('kind', 'last_notified_at', 'last_release', 'stored_count', 'status_changed_by_id', 'status_changed_at',
              'severity_reason', 'severity_source', 'severity'):
        op.drop_column('error_groups', c)
    op.drop_constraint('ck_ee_severity', 'error_events', type_='check')
    op.add_column('error_events', sa.Column('level', sa.VARCHAR(length=16), server_default='error', nullable=False))
    op.execute("UPDATE error_events SET level = CASE WHEN severity = 'critical' THEN 'critical' WHEN severity IN ('low','info') THEN 'warning' ELSE 'error' END")
    op.create_check_constraint('ck_ee_level', 'error_events', "level IN ('critical','error','warning')")
    op.drop_constraint('fk_error_events_instance', 'error_events', type_='foreignkey')
    op.drop_constraint('uq_error_events_event_id', 'error_events', type_='unique')
    for c in ('ai_eligible', 'pii_suspect', 'os', 'browser', 'processing_ms', 'http_status', 'request_method',
              'occurrence_count', 'severity', 'received_at', 'location', 'fingerprint', 'error_type', 'kind', 'source',
              'instance_id', 'event_id'):
        op.drop_column('error_events', c)
    op.drop_index('ix_metric_samples_service_time', table_name='metric_samples')
    op.drop_table('metric_samples')
    op.drop_index('ix_error_counts_service_bucket', table_name='error_counts')
    op.drop_table('error_counts')
    op.drop_index('ix_service_instances_last', table_name='service_instances')
    op.drop_table('service_instances')
    op.drop_index('ix_health_checks_service_time', table_name='health_checks')
    op.drop_table('health_checks')
