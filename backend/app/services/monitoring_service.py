"""Database monitoring: liveness check and daily size check against the Supabase Free limit."""
from datetime import datetime
from sqlalchemy import text
from app.core.config import get_settings
from app.services import alerts
from app.services.digest_service import claim


async def db_ping(session) -> dict:
    await session.execute(text("select 1"))
    size_mb = None
    if session.bind.dialect.name == "postgresql":
        size = (await session.execute(text("select pg_database_size(current_database())"))).scalar_one()
        size_mb = round(size / 1024 / 1024, 1)
    return {"status": "ok", "size_mb": size_mb}


async def daily_size_check(session_factory, bot, now: datetime) -> dict | None:
    """Once a day: alert the admin when the database grows past DB_SIZE_ALERT_MB."""
    if not await claim(session_factory, 0, "DBCHECK", now.date()):
        return None
    async with session_factory() as s:
        info = await db_ping(s)
    limit = get_settings().db_size_alert_mb
    if info["size_mb"] is not None and info["size_mb"] >= limit:
        await alerts.notify_admin(bot, "db-size", text=f"База занимает {info['size_mb']} МБ (порог {limit} МБ из 500 МБ "
                                                        f"бесплатного плана Supabase).")
    return info
