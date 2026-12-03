"""Alembic(비동기). DB 주소는 GUARDIAN_DATABASE_URL, 또는 -x db_url=... 로 덮어쓴다(시험용)."""
import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.models import Base

config = context.config
if config.config_file_name is not None and not config.attributes.get("skip_logging"):
    fileConfig(config.config_file_name)
target_metadata = Base.metadata


def _url() -> str:
    x = context.get_x_argument(as_dictionary=True).get("db_url")
    if x:
        return x
    from app.config import get_settings
    return get_settings().database_url


def run_offline() -> None:
    context.configure(url=_url(), target_metadata=target_metadata, literal_binds=True, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


def _do(conn) -> None:
    context.configure(connection=conn, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def run_online() -> None:
    eng = create_async_engine(_url(), poolclass=NullPool)
    async with eng.connect() as conn:
        await conn.run_sync(_do)
    await eng.dispose()


if context.is_offline_mode():
    run_offline()
else:
    asyncio.run(run_online())
