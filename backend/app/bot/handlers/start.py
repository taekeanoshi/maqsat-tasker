from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message
from app.bot.handlers.common import app_button, handle_errors
from app.services.group_service import GroupService

router = Router()

HELP = (
    "📋 Maqsat Tasker — команды:\n\n"
    "/task — создать задачу по шагам (кнопки). Ответом на сообщение — текст возьмётся из него\n"
    "/task Название @username ДД.ММ.ГГГГ ЧЧ:ММ — создать одной строкой\n"
    "/remind — напоминание себе в личку (когда → что → когда прислать)\n"
    "/reminders — мои напоминания\n"
    "/today — что на сегодня\n"
    "/tasks — активные задачи группы\n"
    "/mytasks — мои задачи\n"
    "/done <номер> — выполнить\n"
    "/cancel <номер> — отменить\n"
    "/deadline <номер> ДД.ММ.ГГГГ ЧЧ:ММ — изменить дедлайн\n"
    "/assign <номер> — переназначить (ответом на сообщение нового исполнителя)\n"
    "/taskinfo <номер> — подробности\n"
    "/sub <номер> [текст] — чек-лист задачи / добавить пункт\n"
    "/repeats — повторяющиеся задачи\n"
    "/stats — статистика и нагрузка\n"
    "/digest on|off — сводки (в группе — админы, в личке — для себя)\n"
    "/timezone <Зона> — часовой пояс группы (админы)\n"
    "/id — ваш Telegram ID\n"
    "/app — открыть Mini App"
)


@router.message(Command("start"))
@handle_errors
async def start(message: Message, session, user):
    if message.chat.type != "private":
        await message.answer("Напишите мне в личные сообщения /start, чтобы получать уведомления.")
        return
    await GroupService.upsert_user(session, message.from_user.id, message.from_user.username,
                                   message.from_user.first_name, message.from_user.last_name,
                                   enable_notifications=True)
    await message.answer(
        "👋 Maqsat Tasker подключён.\n\nТеперь вы будете получать личные уведомления о:\n"
        "• новых задачах;\n• приближающихся дедлайнах;\n• просроченных задачах;\n"
        "• утренней сводке, если на день есть ваши задачи или напоминания;\n"
        "• ваших напоминаниях (/remind).\n\n"
        "🌙 С 22:30 до 07:00 бот не беспокоит: автоматические уведомления придут утром, "
        "а ваши напоминания — точно в срок.",
        reply_markup=app_button("📋 Открыть мои задачи", True))


@router.message(Command("help"))
@handle_errors
async def help_(message: Message):
    await message.answer(HELP)
