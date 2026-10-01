"""Long-polling + in-process scheduler (local dev or an always-on host: Docker/VPS/Railway)."""
import asyncio
from app.bot.setup import build_bot, build_dispatcher
from app.core.config import get_settings
from app.database.session import SessionLocal
from app.scheduler.deadline_scheduler import run_forever
from app.services.telegram_service import TelegramSender


async def main():
    s = get_settings()
    bot, dp = build_bot(), build_dispatcher(SessionLocal)
    task = asyncio.create_task(run_forever(SessionLocal, TelegramSender(bot), s.bot_username, s.miniapp_short_name))
    try:
        await dp.start_polling(bot)
    finally:
        task.cancel()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
