"""기관이 직접 받는 결제: 판매자 정보·무통장입금·기관별 토스 키

Revision ID: 0006
Revises: 0005
"""
import os

from alembic import op
import sqlalchemy as sa
import app.core.db

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

DT = app.core.db.UTCDateTime
T = "tenant_payment_configs"


def upgrade() -> None:
    op.create_table(T,
                    sa.Column("id", sa.Integer(), nullable=False),
                    sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("seller", sa.JSON(), nullable=False),
                    sa.Column("bank_enabled", sa.Boolean(), nullable=False),
                    sa.Column("bank_name", sa.String(40)),
                    sa.Column("bank_account", sa.String(40)),
                    sa.Column("bank_holder", sa.String(60)),
                    sa.Column("deposit_days", sa.Integer(), nullable=False),
                    sa.Column("toss_enabled", sa.Boolean(), nullable=False),
                    sa.Column("toss_client_key", sa.String(200)),
                    sa.Column("toss_secret_enc", sa.Text()),
                    sa.Column("created_at", DT(), nullable=False),
                    sa.Column("updated_at", DT(), nullable=False),
                    sa.PrimaryKeyConstraint("id"),
                    sa.UniqueConstraint("tenant_id", name="uq_tenant_payment_config"))
    op.create_index(f"ix_{T}_tenant_id", T, ["tenant_id"])
    with op.batch_alter_table("payment_orders", schema=None) as b:
        b.add_column(sa.Column("depositor_name", sa.String(60), nullable=True))
        b.add_column(sa.Column("deposit_due_at", DT(), nullable=True))
        b.add_column(sa.Column("bank_info", sa.JSON(), nullable=True))
    bind = op.get_bind()
    if bind.dialect.name == "postgresql" and os.getenv("DB_ENFORCE_RLS", "0") in ("1", "true", "on"):
        cond = "tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::int"
        op.execute(f'ALTER TABLE "{T}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{T}" FORCE ROW LEVEL SECURITY')
        op.execute(f"""CREATE POLICY tenant_isolation ON "{T}" USING (
            current_setting('app.bypass_rls', true) = 'on' OR {cond}
        ) WITH CHECK (current_setting('app.bypass_rls', true) = 'on' OR {cond})""")


def downgrade() -> None:
    with op.batch_alter_table("payment_orders", schema=None) as b:
        b.drop_column("bank_info")
        b.drop_column("deposit_due_at")
        b.drop_column("depositor_name")
    op.drop_table(T)
