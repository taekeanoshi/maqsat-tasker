"""Claude in the chat: /ai <запрос> or "@bot <запрос>" in a group -> answer and files; /aibudget; /videos."""
import logging
from datetime import timedelta
from aiogram import F, Router
from aiogram.filters import BaseFilter, Command
from aiogram.types import BufferedInputFile, Message
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from app.bot.handlers.common import args_of, handle_errors
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.timeutils import get_zone, utcnow
from app.database.models import AiRequest
from app.services import agent_service, ai_service, synthesia_service
from app.services.permission_service import PermissionService

router = Router()
log = logging.getLogger(__name__)
HELP = ("🤖 Напишите, что нужно, например:\n"
        "• /ai отчёт команды за неделю в Excel\n"
        "• /ai что сделал @имя за последние 3 дня\n"
        "• /ai какие задачи просрочены и у кого\n"
        "• /ai статус видео в Synthesia, таблицей\n"
        "В группе можно и так: @{bot} сводка отчётов за месяц в Word")
TG_LIMIT = 4000


class MentionsBot(BaseFilter):
    """Group text that mentions the bot: returns the request without the mention."""

    async def __call__(self, message: Message) -> bool | dict:
        text = message.text or ""
        tag = "@" + get_settings().bot_username.lower()
        if message.chat.type not in ("group", "supergroup") or text.startswith("/") or tag not in text.lower():
            return False
        i = text.lower().index(tag)
        return {"ai_request": (text[:i] + text[i + len(tag):]).strip(" ,:")}


async def _claim(session, message: Message, user) -> str | None:
    """Records the request (once per message, so Telegram retries do not pay twice). Returns an error text.
    Committed at once: a retry of the same update must already see it."""
    limit = get_settings().ai_daily_requests_per_user
    n = (await session.execute(select(func.count()).select_from(AiRequest).where(
        AiRequest.user_id == user.id, AiRequest.created_at >= utcnow() - timedelta(days=1)))).scalar_one()
    if n >= limit:
        return f"На сегодня лимит {limit} запросов к ИИ исчерпан. Завтра можно снова."
    try:
        async with session.begin_nested():
            session.add(AiRequest(chat_id=message.chat.id, message_id=message.message_id, user_id=user.id))
    except IntegrityError:
        return ""  # the same message again (webhook retry): stay silent
    await session.commit()
    return None


def _chunks(text: str) -> list[str]:
    out = []
    while text:
        cut = text.rfind("\n", 0, TG_LIMIT) if len(text) > TG_LIMIT else len(text)
        cut = cut if cut > 0 else TG_LIMIT
        out.append(text[:cut])
        text = text[cut:].lstrip("\n")
    return out


async def run_request(message: Message, session, session_factory, user, group, request: str) -> None:
    if not request.strip():
        await message.reply(HELP.format(bot=get_settings().bot_username))
        return
    if not ai_service.enabled():
        raise ai_service.AINotConfigured()
    err = await _claim(session, message, user)
    if err is not None:
        if err:
            await message.reply(err)
        return
    wait = await message.reply("⏳ Готовлю…")
    try:
        await message.bot.send_chat_action(message.chat.id, "typing")
    except Exception:
        pass
    tz = group.timezone if group is not None else get_settings().default_timezone
    try:
        ans = await agent_service.answer(session_factory, session, user, group, tz, request)
    except AppError as e:
        await wait.edit_text(e.user_message)
        return
    parts = _chunks(ans.text)
    await wait.edit_text(parts[0])
    for p in parts[1:]:
        await message.answer(p)
    for f in ans.files:
        await message.reply_document(BufferedInputFile(f.data, filename=f.filename))


@router.message(Command("ai"))
@handle_errors
async def ai_cmd(message: Message, session, session_factory, user, group):
    await run_request(message, session, session_factory, user, group, args_of(message))


@router.message(F.text, MentionsBot())
@handle_errors
async def ai_mention(message: Message, session, session_factory, user, group, ai_request: str):
    await run_request(message, session, session_factory, user, group, ai_request)


@router.message(Command("aibudget"))
@handle_errors
async def aibudget_cmd(message: Message, session_factory):
    if not ai_service.enabled():
        raise ai_service.AINotConfigured()
    await message.answer(await ai_service.budget_text(session_factory))


@router.message(Command("videos"))
@handle_errors
async def videos_cmd(message: Message, session, group, member):
    arg = args_of(message).lower()
    if arg in ("on", "off"):
        if group is None:
            await message.answer("Уведомления о готовых видео включаются в группе: /videos on")
            return
        PermissionService.ensure_group_admin(member)
        await synthesia_service.set_watch(session, group.id, arg == "on")
        await message.answer("🎬 Буду писать сюда, когда видео в Synthesia готово (проверка раз в 5 минут)."
                             if arg == "on" else "🎬 Уведомления о видео Synthesia выключены.")
        return
    tz = get_zone(group.timezone if group is not None else get_settings().default_timezone)
    videos = await synthesia_service.list_videos(15)
    await message.answer(synthesia_service.videos_text(videos, tz), parse_mode="HTML",
                         disable_web_page_preview=True)
