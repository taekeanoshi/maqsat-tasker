from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from app.core.config import get_settings

_s = get_settings()
# statement_cache_size=0 is required for Supabase transaction pooler (pgbouncer)
engine = create_async_engine(
    _s.database_url,
    pool_pre_ping=True,
    connect_args={"statement_cache_size": 0} if "asyncpg" in _s.database_url else {},
)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_session():
    async with SessionLocal() as session:
        yield session
