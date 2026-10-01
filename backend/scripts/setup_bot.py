"""Configure @maksatasker_bot from your machine, using BOT_TOKEN from .env (never paste the token anywhere else).

    python scripts/setup_bot.py webhook   # production: Telegram -> BACKEND_URL/telegram/webhook
    python scripts/setup_bot.py polling   # local / Docker worker: remove webhook, use run_polling.py
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aiogram import Bot  # noqa: E402
from aiogram.types import BotCommand, BotCommandScopeAllGroupChats, BotCommandScopeAllPrivateChats, MenuButtonWebApp, WebAppInfo  # noqa: E402
from app.core.config import get_settings  # noqa: E402

GROUP = [("task", "Создать задачу (по шагам)"), ("tasks", "Задачи команды"), ("mytasks", "Мои задачи"),
         ("done", "Отметить выполненной"), ("cancel", "Отменить задачу"), ("deadline", "Изменить дедлайн"),
         ("assign", "Переназначить (ответом)"), ("taskinfo", "Подробности задачи"), ("sub", "Чек-лист задачи"),
         ("repeats", "Повторяющиеся задачи"), ("stats", "Статистика и нагрузка"), ("digest", "Сводки группы"),
         ("timezone", "Часовой пояс группы"), ("app", "Открыть приложение"), ("help", "Справка")]
PRIVATE = [("start", "Подключить уведомления"), ("task", "Создать задачу"), ("mytasks", "Мои задачи"),
           ("digest", "Личные сводки"), ("id", "Мой Telegram ID"), ("app", "Открыть приложение"),
           ("help", "Справка")]


async def main(mode: str) -> None:
    s = get_settings()
    bot = Bot(s.bot_token)
    try:
        await bot.set_my_commands([BotCommand(command=c, description=d) for c, d in GROUP],
                                  scope=BotCommandScopeAllGroupChats())
        await bot.set_my_commands([BotCommand(command=c, description=d) for c, d in PRIVATE],
                                  scope=BotCommandScopeAllPrivateChats())
        if s.mini_app_url:
            await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="Задачи", web_app=WebAppInfo(url=s.mini_app_url)))
        if mode == "webhook":
            if not (s.backend_url and s.webhook_secret):
                sys.exit("BACKEND_URL and WEBHOOK_SECRET must be set for webhook mode")
            await bot.set_webhook(f"{s.backend_url.rstrip('/')}/telegram/webhook", secret_token=s.webhook_secret,
                                  allowed_updates=["message", "callback_query"], drop_pending_updates=False)
            print("Webhook set:", (await bot.get_webhook_info()).url)
        else:
            await bot.delete_webhook()
            print("Webhook removed; run `python run_polling.py`.")
        print("Commands and menu button configured.")
    finally:
        await bot.session.close()


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("webhook", "polling"):
        sys.exit(__doc__)
    asyncio.run(main(sys.argv[1]))
