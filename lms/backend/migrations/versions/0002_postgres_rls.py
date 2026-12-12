"""PostgreSQL 행 수준 보안(RLS) — 기관 데이터 격리를 DB 에서도 한 번 더 막는다.

앱은 이미 ORM 단계에서 모든 조회에 기관 조건을 붙인다. 이 리비전은 그것이 뚫렸을 때(직접 쓴 SQL 등)를
대비한 보조 장치다. PostgreSQL 이고 DB_ENFORCE_RLS=1 일 때만 적용된다. SQLite 에서는 아무것도 하지 않는다.

정책: tenant_id = current_setting('app.tenant_id')  또는  app.bypass_rls = 'on'(플랫폼 작업)
앱은 트랜잭션마다 이 값을 설정한다(app/core/db.py _set_pg_tenant).

주의: 이 리비전은 PostgreSQL 실서버에서 시험하지 않았다(개발 환경에 PostgreSQL 없음). 적용 전 스테이징에서 확인할 것.
"""

import os

from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _tables(bind):
    insp = sa.inspect(bind)
    out = []
    for t in insp.get_table_names():
        cols = {c["name"]: c for c in insp.get_columns(t)}
        if "tenant_id" in cols and t not in ("tenant_domains", "tenant_contracts"):
            out.append((t, cols["tenant_id"]["nullable"]))
    return out


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql" or os.getenv("DB_ENFORCE_RLS", "0") not in ("1", "true", "on"):
        return
    for t, nullable in _tables(bind):
        cond = "tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::int"
        if nullable:
            cond = f"({cond} OR tenant_id IS NULL)"
        op.execute(f'ALTER TABLE "{t}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{t}" FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS tenant_isolation ON "{t}"')
        op.execute(f"""CREATE POLICY tenant_isolation ON "{t}" USING (
            current_setting('app.bypass_rls', true) = 'on' OR {cond}
        ) WITH CHECK (
            current_setting('app.bypass_rls', true) = 'on' OR {cond}
        )""")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    for t, _ in _tables(bind):
        op.execute(f'DROP POLICY IF EXISTS tenant_isolation ON "{t}"')
        op.execute(f'ALTER TABLE "{t}" NO FORCE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{t}" DISABLE ROW LEVEL SECURITY')
