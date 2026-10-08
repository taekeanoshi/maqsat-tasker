from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message
from app.bot.handlers.common import app_button, handle_errors
from app.services.group_service import GroupService

router = Router()

HELP = (
    "📋 Maqsat Tasker — команды\n\n"
    "👤 ЛИЧНЫЙ АССИСТЕНТ (в личке с ботом)\n"
    "Просто напишите: «напомни завтра в 10 позвонить маме» — напоминание готово.\n"
    "Любой другой текст или пересланное сообщение — бот спросит: напомнить, во «Входящие» или в список.\n"
    "/remind — напоминание по шагам (можно «каждый понедельник в 10:00», «1-го числа»)\n"
    "/reminders — мои напоминания\n"
    "/add текст — во «Входящие» (можно с датой: «/add справка завтра в 11»)\n"
    "/inbox — «Входящие», /list покупки — список с галочками, /lists — все списки\n"
    "/plan — расписание на сегодня, /focus 25 — фокус-таймер\n"
    "/today — мой день\n\n"
    "👥 КОМАНДА (в группе)\n"
    "/task — создать задачу по шагам. Ответом на сообщение — текст возьмётся из него\n"
    "/task Название @username ДД.ММ.ГГГГ ЧЧ:ММ — одной строкой\n"
    "/tasks — задачи группы, /mytasks — мои задачи\n"
    "/done, /cancel, /deadline, /assign, /taskinfo <номер>\n"
    "/sub <номер> [текст] — чек-лист задачи\n"
    "/repeats — повторяющиеся задачи, /stats — статистика\n"
    "/digest on|off — сводки, /timezone <Зона> — часовой пояс (админы)\n"
    "/id — ваш Telegram ID, /app — открыть приложение"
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
        "👋 Maqsat Tasker подключён — теперь я ваш личный ассистент.\n\n"
        "Просто пишите мне как человеку:\n"
        "• «напомни завтра в 10 позвонить маме»\n"
        "• «напомни каждый понедельник в 9 отправить отчёт»\n"
        "• любой текст или пересланное сообщение — предложу напомнить, добавить во «Входящие» или в список\n\n"
        "Ещё: /plan — план дня, /focus — фокус-таймер, /list покупки — список с галочками, /today — мой день.\n\n"
        "Из групп буду присылать новые задачи, дедлайны и утреннюю сводку. "
        "🌙 С 22:30 до 07:00 не беспокою: автоматические уведомления придут утром, ваши напоминания — точно в срок.",
        reply_markup=app_button("📋 Открыть мои задачи", True))


@router.message(Command("help"))
@handle_errors
async def help_(message: Message):
    await message.answer(HELP)
