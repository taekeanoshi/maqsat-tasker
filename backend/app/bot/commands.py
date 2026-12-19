"""Bot command menus. Synced to Telegram automatically by the cron tick whenever VERSION changes."""
import logging
from datetime import date, timedelta
from aiogram.types import BotCommand, BotCommandScopeAllGroupChats, BotCommandScopeAllPrivateChats

log = logging.getLogger(__name__)
VERSION = 7  # bump after changing the lists below

GROUP = [("task", "Создать задачу (по шагам)"), ("remind", "Напоминание себе"), ("today", "Что на сегодня"),
         ("tasks", "Задачи команды"), ("mytasks", "Мои задачи"), ("done", "Отметить выполненной"),
         ("cancel", "Отменить задачу"), ("deadline", "Изменить дедлайн"), ("assign", "Переназначить (ответом)"),
         ("taskinfo", "Подробности задачи"), ("sub", "Чек-лист задачи"), ("reminders", "Мои напоминания"),
         ("repeats", "Повторяющиеся задачи"), ("stats", "Статистика и нагрузка"), ("digest", "Сводки группы"),
         ("ai", "Спросить ИИ: отчёт, файл, сводка"), ("report", "Сдать отчёт за день"), ("reports", "Последние отчёты"),
         ("videos", "Видео в Synthesia"), ("aibudget", "Бюджет ИИ за месяц"),
         ("clear", "Очистить сообщения бота (админы)"), ("timezone", "Часовой пояс группы"), ("app", "Открыть приложение"), ("help", "Справка")]
PRIVATE = [("ai", "Спросить ИИ: отчёт, файл, сводка"), ("today", "Мой день"), ("plan", "План дня"), ("remind", "Новое напоминание"),
           ("reminders", "Мои напоминания"), ("add", "Добавить во «Входящие»"), ("inbox", "Входящие"),
           ("list", "Список (покупки, сборы…)"), ("lists", "Все списки"), ("focus", "Фокус-таймер"), ("water", "Вода"), ("food", "Еда и калории"),
           ("task", "Создать задачу"), ("mytasks", "Мои задачи"), ("digest", "Личные сводки"),
           ("app", "Открыть приложение"), ("start", "Подключить уведомления"), ("help", "Справка")]


async def apply(bot) -> None:
    await bot.set_my_commands([BotCommand(command=c, description=d) for c, d in GROUP],
                              scope=BotCommandScopeAllGroupChats())
    await bot.set_my_commands([BotCommand(command=c, description=d) for c, d in PRIVATE],
                              scope=BotCommandScopeAllPrivateChats())


async def sync_if_needed(session_factory, bot) -> bool:
    """Once per VERSION (idempotent through digest_log), so new commands appear without manual setup."""
    if bot is None:
        return False
    from app.services.digest_service import claim, unclaim
    marker = date(2000, 1, 1) + timedelta(days=VERSION)
    if not await claim(session_factory, 0, "SETUP", marker):
        return False
    try:
        await apply(bot)
        return True
    except Exception as e:
        log.warning("bot commands sync failed: %s", e)
        await unclaim(session_factory, 0, "SETUP", marker)
        return False
