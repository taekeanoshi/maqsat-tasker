import uuid

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from app.core.config import get_settings

_s = get_settings()
_kwargs: dict = {"pool_pre_ping": True}
if _s.db_null_pool:
    _kwargs = {"poolclass": NullPool}  # serverless: no connections kept between invocations

_connect_args: dict = {}
if "asyncpg" in _s.database_url:
    # Supabase Transaction pooler (pgbouncer/Supavisor, port 6543) does not support prepared statements:
    # disable asyncpg's statement cache and give every prepared statement a unique name.
    _connect_args = {
        "statement_cache_size": 0,
        "prepared_statement_cache_size": 0,
        "prepared_statement_name_func": lambda: f"__asyncpg_{uuid.uuid4()}__",
    }

engine = create_async_engine(_s.database_url, connect_args=_connect_args, **_kwargs)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_session():
    async with SessionLocal() as session:
        yield session
