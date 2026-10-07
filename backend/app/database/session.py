import logging
import uuid

from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from app.core.config import get_settings

log = logging.getLogger(__name__)
_s = get_settings()


def _describe(url: str) -> str:
    """Non-secret summary of the DB target for logs (the password itself is never logged)."""
    try:
        u = make_url(url)
        return (f"user={u.username!r} host={u.host!r} port={u.port} db={u.database!r} "
                f"password_len={len(u.password or '')} driver={u.drivername}")
    except Exception as e:  # malformed URL
        return f"unparseable DATABASE_URL ({type(e).__name__})"


log.warning("DB target: %s", _describe(_s.database_url))

_kwargs: dict = {"pool_pre_ping": True, "pool_size": 3, "max_overflow": 2, "pool_recycle": 240}
if _s.database_url.startswith("sqlite"):
    _kwargs = {}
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
