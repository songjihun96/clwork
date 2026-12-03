"""데이터베이스 연결과 기관(테넌트) 데이터 격리.

**격리는 코드 곳곳의 WHERE 절에 맡기지 않는다.**
한 곳이라도 `tenant_id == ...` 를 빠뜨리면 다른 기관 데이터가 새기 때문이다.
그래서 요청이 들어오면 `tenant_scope` 를 정하고, 그 뒤의 모든 ORM 조회에
SQLAlchemy 가 자동으로 기관 조건을 붙이게 한다(`_apply_tenant_filter`).
새로 저장하는 행에도 기관 번호를 강제로 넣고, 다른 기관 번호가 들어 있으면
저장을 거부한다(`_guard_tenant_on_flush`).

PostgreSQL 이고 DB_ENFORCE_RLS=1 이면 DB 쪽 행 수준 보안(RLS)도 켠다.
트랜잭션마다 `app.tenant_id` 를 설정해 두면, ORM 을 거치지 않은 쿼리도
DB 가 걸러 준다(migrations 의 rls 리비전 참고).
"""

import contextvars
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Integer, create_engine, event, text
from sqlalchemy.orm import (DeclarativeBase, Mapped, Session, declared_attr,
                            mapped_column, sessionmaker, with_loader_criteria)
from sqlalchemy.types import TypeDecorator

from . import config


# ── 시간: DB 에는 UTC 로 저장하고 꺼낼 때 시간대를 붙인다 ──────────
def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """SQLite 는 시간대를 버린다. 넣을 때 UTC 로 맞추고 꺼낼 때 UTC 를 붙인다."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc)


# ── 엔진 ────────────────────────────────────────────────────
def _make_engine(url: str):
    if url:
        if url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql://", 1)
        return create_engine(url, pool_pre_ping=True, pool_size=10, max_overflow=20, pool_recycle=1800)
    db_file = config.BACKEND_DIR / ("test.db" if config.IS_TEST else "lms.db")
    # 요청 스레드가 연결을 기다리지 않게 풀을 넉넉히 둔다(기본 15개로는 동시 요청에서 줄을 선다).
    eng = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False, "timeout": 30},
                        pool_size=30, max_overflow=30)

    @event.listens_for(eng, "connect")
    def _sqlite_pragmas(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()

    return eng


engine = _make_engine(config.DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
IS_POSTGRES = engine.dialect.name == "postgresql"


class Base(DeclarativeBase):
    type_annotation_map = {datetime: UTCDateTime}


class IdMixin:
    id: Mapped[int] = mapped_column(Integer, primary_key=True)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False)


class TenantMixin:
    """기관에 속한 데이터. 이 믹스인을 쓰는 모델은 자동으로 격리된다."""

    @declared_attr
    def tenant_id(cls) -> Mapped[int]:
        return mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)


# ── 기관 범위 ───────────────────────────────────────────────
@dataclass(frozen=True)
class TenantScope:
    tenant_id: Optional[int]  # None 이면 플랫폼 전체(최고관리자·시스템 작업)
    platform: bool = False

    @property
    def is_unrestricted(self) -> bool:
        return self.platform and self.tenant_id is None


_scope: contextvars.ContextVar[Optional[TenantScope]] = contextvars.ContextVar("tenant_scope", default=None)


def set_scope(scope: Optional[TenantScope]):
    return _scope.set(scope)


def reset_scope(token) -> None:
    _scope.reset(token)


def current_scope() -> Optional[TenantScope]:
    return _scope.get()


class tenant_scope:
    """with tenant_scope(TenantScope(3)): ... — 워커·스크립트에서 범위를 정할 때."""

    def __init__(self, scope: TenantScope):
        self.scope = scope
        self._token = None

    def __enter__(self):
        self._token = _scope.set(self.scope)
        return self.scope

    def __exit__(self, *exc):
        _scope.reset(self._token)


def _scope_for_session(session: Session) -> Optional[TenantScope]:
    # 세션에 명시적으로 묶인 범위가 있으면 그것이 우선(워커가 기관별로 처리할 때).
    return session.info.get("tenant_scope") or _scope.get()


@event.listens_for(Session, "do_orm_execute")
def _apply_tenant_filter(state):
    if state.execution_options.get("skip_tenant_filter"):
        return
    if not (state.is_select or state.is_update or state.is_delete):
        return
    scope = _scope_for_session(state.session)
    if scope is None or scope.is_unrestricted:
        return
    tid = scope.tenant_id
    if tid is None:
        # 기관이 정해지지 않은 요청(예: 기관 도메인이 아닌 곳의 익명 요청)은
        # 기관 데이터를 하나도 볼 수 없다.
        tid = -1
    state.statement = state.statement.options(
        with_loader_criteria(TenantMixin, lambda cls: cls.tenant_id == tid, include_aliases=True)
    )


class TenantViolation(Exception):
    pass


@event.listens_for(Session, "before_flush")
def _guard_tenant_on_flush(session: Session, flush_context, instances):
    scope = _scope_for_session(session)
    if scope is None or scope.is_unrestricted:
        for obj in session.new:
            if (isinstance(obj, TenantMixin) and obj.tenant_id is None
                    and not getattr(obj, "__tenant_nullable__", False)):
                raise TenantViolation(f"{type(obj).__name__} 에 기관 번호가 없습니다.")
        return
    for obj in list(session.new) + list(session.dirty):
        if not isinstance(obj, TenantMixin):
            continue
        if obj.tenant_id is None:
            if getattr(obj, "__tenant_nullable__", False) and obj not in session.new:
                continue  # 플랫폼 관리자 계정 자체(기관 없음)를 고치는 경우
            obj.tenant_id = scope.tenant_id
        elif obj.tenant_id != scope.tenant_id:
            raise TenantViolation("다른 기관의 데이터를 저장할 수 없습니다.")
    for obj in session.deleted:
        if isinstance(obj, TenantMixin) and obj.tenant_id is not None and obj.tenant_id != scope.tenant_id:
            raise TenantViolation("다른 기관의 데이터를 삭제할 수 없습니다.")


@event.listens_for(Session, "after_begin")
def _set_pg_tenant(session: Session, transaction, connection):
    if not (IS_POSTGRES and config.DB_ENFORCE_RLS):
        return
    scope = _scope_for_session(session)
    if scope is None or scope.is_unrestricted:
        connection.execute(text("SELECT set_config('app.bypass_rls', 'on', true)"))
    else:
        connection.execute(text("SELECT set_config('app.tenant_id', :t, true)"),
                           {"t": str(scope.tenant_id if scope.tenant_id is not None else -1)})


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def unscoped(stmt):
    """기관 필터를 일부러 끄는 조회. 로그인·도메인 찾기처럼 기관을 아직 모를 때만."""
    return stmt.execution_options(skip_tenant_filter=True)
