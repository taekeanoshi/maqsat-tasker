"""/task as a step-by-step wizard with inline buttons (variant A: any message of the author = the answer)."""
import html
import math
import uuid
from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from app.bot.handlers.common import args_of, handle_cb_errors, handle_errors, kick_delivery, try_delete
from app.bot.handlers.tasks import TASK_RE, create_task as oneline_create, short
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.timeutils import fmt_long
from app.database.models import Group, TaskDraft, User
from app.services.group_service import GroupService
from app.services.telegram_service import GCAL_BUTTON, deep_link, display_name, task_gcal_link
from app.services.wizard_service import INPUT_STEPS, WizardService, next_step

router = Router()
PAGE = 8
REPEAT_LABEL = {"NONE": "нет", "DAILY": "каждый день", "WEEKLY": "каждую неделю", "MONTHLY": "каждый месяц"}
PRIORITY_LABEL = {"LOW": "низкий", "MEDIUM": "средний", "HIGH": "высокий", "URGENT": "срочный"}
e = html.escape


def btn(text: str, data: str | None = None, url: str | None = None) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data) if url is None else InlineKeyboardButton(text=text, url=url)


CANCEL = btn("✖️ Отмена", "tw:x")


async def render(session, d: TaskDraft, me: User, page: int = 0, error: str | None = None):
    group = await session.get(Group, d.group_id) if d.group_id else None
    tz = group.timezone if group else get_settings().default_timezone
    lines = ["📝 <b>Новая задача</b>"]
    if group and d.chat_id != group.telegram_chat_id:
        lines.append(f"👥 {e(group.title or 'Группа')}")
    if d.deadline:
        lines.append(f"⏰ {e(fmt_long(d.deadline, tz))}")
    if d.assignee_id:
        lines.append(f"👤 {e(display_name(await session.get(User, d.assignee_id)))}")
    if d.title:
        lines.append(f"✍️ {e(d.title)}")
    lines.append("")
    back = [btn("↩️ Назад", "tw:bk")] if d.step != "CONFIRM" and next_step(d) == "CONFIRM" else []

    if d.step == "GROUP":
        groups = await GroupService.list_user_groups(session, d.user_id)
        lines.append("👥 <b>В какой группе создать задачу?</b>")
        rows = [[btn((g.title or "Группа")[:40], f"tw:gr:{g.id}")] for g, _ in groups[:20]] + [[CANCEL]]
    elif d.step == "DEADLINE":
        lines += ["⏰ <b>Напишите дедлайн</b> сообщением",
                  "Например: <code>18:00</code>, <code>завтра 10:00</code>, <code>пятница 15:00</code>, "
                  "<code>21 октября 11:50</code>, <code>через 2 часа</code>"]
        rows = [[btn("Завтра 18:00", "tw:dl:tom18"), btn("Послезавтра 18:00", "tw:dl:after18")], back + [CANCEL]]
    elif d.step == "ASSIGNEE":
        people = await WizardService.candidates(session, d, me)
        pages = max(1, math.ceil(len(people) / PAGE))
        page = min(max(page, 0), pages - 1)
        lines.append("👤 <b>Кто ответственный?</b>")
        if not people:
            lines.append("Бот пока не знает участников: им нужно написать что-нибудь в группе.")
        chunk = people[page * PAGE:(page + 1) * PAGE]
        buttons = [btn(("Я" if u.id == me.id else display_name(u))[:32]
                       + (" ⭐" if u.id == d.preferred_assignee_id and u.id != me.id else ""), f"tw:as:{u.id}")
                   for u in chunk]
        rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
        nav = ([btn("◀️", f"tw:ap:{page - 1}")] if page > 0 else []) + \
              ([btn("▶️", f"tw:ap:{page + 1}")] if page < pages - 1 else [])
        if nav:
            rows.append(nav)
        rows.append(back + [CANCEL])
    elif d.step == "TEXT":
        lines.append("✍️ <b>Напишите задание</b> одним сообщением")
        rows = [back + [CANCEL]]
    else:  # CONFIRM
        lines += [f"🔥 Приоритет: {PRIORITY_LABEL[d.priority]}", f"🔁 Повтор: {REPEAT_LABEL[d.repeat]}", "",
                  "Проверьте и нажмите «Создать»."]
        rows = [[btn("✅ Создать", "tw:ok")],
                [btn(f"🔁 {REPEAT_LABEL[d.repeat].capitalize()}", "tw:rp"),
                 btn(f"🔥 {PRIORITY_LABEL[d.priority].capitalize()}", "tw:pr")],
                [btn("✏️ Текст", "tw:ed:tx"), btn("👤 Кто", "tw:ed:as"), btn("⏰ Когда", "tw:ed:dl")],
                [CANCEL]]
    if error:
        lines.append(f"\n⚠️ {e(error)}")
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)


async def show(bot, session, d: TaskDraft, me: User, page: int = 0, error: str | None = None) -> None:
    text, markup = await render(session, d, me, page, error)
    if d.message_id:
        try:
            await bot.edit_message_text(text, chat_id=d.chat_id, message_id=d.message_id, reply_markup=markup,
                                        parse_mode="HTML")
            return
        except TelegramBadRequest as ex:
            if "not modified" in str(ex):
                return
    msg = await bot.send_message(d.chat_id, text, reply_markup=markup, parse_mode="HTML")
    d.message_id = msg.message_id


@router.message(Command("task"))
@handle_errors
async def task_cmd(message: Message, session, user, group, session_factory):
    args = args_of(message)
    if args and TASK_RE.match(args):  # one-line form keeps working: /task Title @user 05.10.2026 18:00
        await oneline_create(message, session, user, group)
        await session.commit()
        await kick_delivery(session_factory, message.bot)
        return
    title, preferred = args or None, None
    rm = message.reply_to_message
    if rm and rm.from_user and not rm.from_user.is_bot:  # /task as a reply: task text comes from that message
        title = title or (rm.text or rm.caption or "").strip() or None
        if group is not None:
            preferred = (await GroupService.upsert_user(session, rm.from_user.id, rm.from_user.username,
                                                        rm.from_user.first_name, rm.from_user.last_name)).id
    d, old_mid = await WizardService.start(session, message.chat.id, user, group, title=title,
                                           preferred_assignee_id=preferred, source="REPLY" if rm else "COMMAND")
    if old_mid:
        try:
            await message.bot.edit_message_text("⏹ Создание задачи отменено: начато новое.", chat_id=message.chat.id,
                                                message_id=old_mid)
        except Exception:
            pass
    await show(message.bot, session, d, user)
    await try_delete(message)


async def _has_task_input(message: Message, session=None, user=None) -> bool:
    if session is None or user is None or not message.text or message.text.startswith("/"):
        return False
    d = await WizardService.get_active(session, message.chat.id, user.id)
    return d is not None and d.step in INPUT_STEPS


@router.message(F.text, _has_task_input)
@handle_errors
async def wizard_text(message: Message, session, user):
    """Variant A: while the author's wizard waits for input, the author's next message is the answer."""
    d = await WizardService.get_active(session, message.chat.id, user.id)
    if d is None or d.step not in INPUT_STEPS:
        return
    error = None
    try:
        if d.step == "DEADLINE":
            await WizardService.set_deadline_text(session, d, message.text)
        else:
            WizardService.set_title(d, message.text)
    except AppError as ex:
        error = ex.user_message
    await try_delete(message)
    await show(message.bot, session, d, user, error=error)


def _final_text(task, rule, group: Group, assignee: User | None) -> str:
    lines = [f"✅ <b>Задача создана</b> {short(task)}", "", e(task.title), f"👤 {e(display_name(assignee))}",
             f"⏰ {e(fmt_long(task.deadline, group.timezone))}"]
    if task.priority != "MEDIUM":
        lines.append(f"🔥 Приоритет: {PRIORITY_LABEL[task.priority]}")
    if rule is not None:
        lines.append(f"🔁 Повтор: {REPEAT_LABEL[rule.frequency]}")
    return "\n".join(lines)


@router.callback_query(F.data.startswith("tw:"))
@handle_cb_errors
async def wizard_cb(cb: CallbackQuery, session, user, session_factory):
    if cb.message is None:
        await cb.answer()
        return
    d = await WizardService.get_active(session, cb.message.chat.id, user.id)
    if d is None or d.message_id != cb.message.message_id:
        await cb.answer("Эти кнопки не для вас или мастер устарел. Начните заново: /task", show_alert=True)
        return
    _, action, *rest = cb.data.split(":")
    arg = rest[0] if rest else None
    page = 0
    if action == "x":
        await WizardService.cancel(session, d)
        await cb.message.edit_text("⏹ Создание задачи отменено.")
        await cb.answer()
        return
    if action == "ok":
        task, rule = await WizardService.confirm(session, d, user)
        group = await session.get(Group, task.group_id)
        assignee = await session.get(User, task.assignee_id)
        s = get_settings()
        link = deep_link(s.bot_username, s.miniapp_short_name, task.id)
        rows = [[btn("📋 Открыть задачу", url=link)]]
        if gl := task_gcal_link(task, link):
            rows.append([btn(GCAL_BUTTON, url=gl)])
        markup = InlineKeyboardMarkup(inline_keyboard=rows)
        await cb.message.edit_text(_final_text(task, rule, group, assignee), parse_mode="HTML", reply_markup=markup)
        await session.commit()
        if cb.message.chat.id != group.telegram_chat_id:  # created from a private chat: announce in the group
            try:
                await cb.bot.send_message(group.telegram_chat_id,
                                          f"📌 Новая задача {short(task)} от {e(display_name(user))}\n\n"
                                          f"{e(task.title)}\n👤 {e(display_name(assignee))}\n"
                                          f"⏰ {e(fmt_long(task.deadline, group.timezone))}", parse_mode="HTML")
            except Exception:
                pass
        await cb.answer("Задача создана ✅")
        await kick_delivery(session_factory, cb.bot)
        return
    if action == "gr":
        await WizardService.set_group(session, d, uuid.UUID(arg), user)
    elif action == "dl":
        await WizardService.set_deadline_preset(session, d, arg)
    elif action == "as":
        await WizardService.set_assignee(session, d, uuid.UUID(arg))
    elif action == "ap":
        page = int(arg)
    elif action == "ed":
        WizardService.edit(d, arg)
    elif action == "bk":
        WizardService.back(d)
    elif action == "rp":
        WizardService.cycle_repeat(d)
    elif action == "pr":
        WizardService.cycle_priority(d)
    await show(cb.bot, session, d, user, page=page)
    await cb.answer()
