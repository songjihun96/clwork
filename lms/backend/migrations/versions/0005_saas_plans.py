"""연회비 요금제·부가 기능·운영자 결제(강사 셀프 가입)

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa
import app.core.db

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

DT = app.core.db.UTCDateTime


def _stamps():
    return [sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("created_at", DT(), nullable=False),
            sa.Column("updated_at", DT(), nullable=False),
            sa.PrimaryKeyConstraint("id")]


def upgrade() -> None:
    op.create_table("platform_plans",
                    sa.Column("key", sa.String(40), nullable=False, unique=True),
                    sa.Column("name", sa.String(100), nullable=False),
                    sa.Column("description", sa.Text()),
                    sa.Column("annual_price", sa.Integer(), nullable=False),
                    sa.Column("max_users", sa.Integer()),
                    sa.Column("storage_mb", sa.Integer(), nullable=False),
                    sa.Column("trial_days", sa.Integer(), nullable=False),
                    sa.Column("trial_max_users", sa.Integer()),
                    sa.Column("trial_storage_mb", sa.Integer()),
                    sa.Column("features", sa.JSON(), nullable=False),
                    sa.Column("active", sa.Boolean(), nullable=False),
                    sa.Column("sort", sa.Integer(), nullable=False),
                    *_stamps())
    op.create_table("platform_addons",
                    sa.Column("key", sa.String(40), nullable=False, unique=True),
                    sa.Column("name", sa.String(100), nullable=False),
                    sa.Column("description", sa.Text()),
                    sa.Column("kind", sa.String(20), nullable=False),
                    sa.Column("annual_price", sa.Integer(), nullable=False),
                    sa.Column("storage_mb", sa.Integer(), nullable=False),
                    sa.Column("feature", sa.String(40)),
                    sa.Column("max_quantity", sa.Integer(), nullable=False),
                    sa.Column("active", sa.Boolean(), nullable=False),
                    sa.Column("sort", sa.Integer(), nullable=False),
                    *_stamps())
    op.create_table("platform_orders",
                    sa.Column("order_no", sa.String(64), nullable=False, unique=True),
                    sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
                    sa.Column("kind", sa.String(20), nullable=False),
                    sa.Column("plan_id", sa.Integer(), sa.ForeignKey("platform_plans.id", ondelete="SET NULL")),
                    sa.Column("addon_id", sa.Integer(), sa.ForeignKey("platform_addons.id", ondelete="SET NULL")),
                    sa.Column("quantity", sa.Integer(), nullable=False),
                    sa.Column("title", sa.String(200), nullable=False),
                    sa.Column("lines", sa.JSON(), nullable=False),
                    sa.Column("meta", sa.JSON(), nullable=False),
                    sa.Column("period_start", DT()),
                    sa.Column("period_end", DT()),
                    sa.Column("amount", sa.Integer(), nullable=False),
                    sa.Column("status", sa.String(20), nullable=False),
                    sa.Column("provider", sa.String(20), nullable=False),
                    sa.Column("payment_key", sa.String(200), unique=True),
                    sa.Column("method", sa.String(40)),
                    sa.Column("paid_at", DT()),
                    sa.Column("receipt_url", sa.String(500)),
                    sa.Column("failure_reason", sa.String(300)),
                    sa.Column("note", sa.String(300)),
                    *_stamps())
    op.create_index("ix_platform_orders_tenant_id", "platform_orders", ["tenant_id"])
    op.create_index("ix_platform_orders_status", "platform_orders", ["status"])
    op.create_table("tenant_addons",
                    sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("addon_id", sa.Integer(), sa.ForeignKey("platform_addons.id", ondelete="RESTRICT"), nullable=False),
                    sa.Column("quantity", sa.Integer(), nullable=False),
                    sa.Column("starts_at", DT(), nullable=False),
                    sa.Column("ends_at", DT(), nullable=False),
                    sa.Column("order_id", sa.Integer(), sa.ForeignKey("platform_orders.id", ondelete="SET NULL")),
                    sa.Column("canceled_at", DT()),
                    *_stamps())
    op.create_index("ix_tenant_addons_tenant_id", "tenant_addons", ["tenant_id"])
    op.create_index("ix_tenant_addons_ends_at", "tenant_addons", ["ends_at"])
    with op.batch_alter_table("tenants", schema=None) as b:
        b.add_column(sa.Column("plan_id", sa.Integer(), nullable=True))
        b.add_column(sa.Column("billing_mode", sa.String(10), nullable=True))
        b.create_foreign_key("fk_tenants_plan_id", "platform_plans", ["plan_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    with op.batch_alter_table("tenants", schema=None) as b:
        b.drop_constraint("fk_tenants_plan_id", type_="foreignkey")
        b.drop_column("billing_mode")
        b.drop_column("plan_id")
    op.drop_table("tenant_addons")
    op.drop_table("platform_orders")
    op.drop_table("platform_addons")
    op.drop_table("platform_plans")
