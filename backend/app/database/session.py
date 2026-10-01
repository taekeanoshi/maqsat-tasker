from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from app.core.config import get_settings

_s = get_settings()
_kwargs: dict = {"pool_pre_ping": True}
if _s.db_null_pool:
    _kwargs = {"poolclass": NullPool}  # serverless: no connections kept between invocations
# statement_cache_size=0 is required for Supabase transaction pooler (pgbouncer)
engine = create_async_engine(
    _s.database_url,
    connect_args={"statement_cache_size": 0} if "asyncpg" in _s.database_url else {},
    **_kwargs,
)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_session():
    async with SessionLocal() as session:
        yield session
