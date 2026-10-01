import html
import uuid
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from app.bot.handlers.common import GROUP_ONLY, app_button, args_of, handle_cb_errors, handle_errors
from app.bot.handlers.tasks import short
from app.core.errors import InvalidInput
from app.core.timeutils import fmt_long
from app.database.models import Group, User
from app.services.analytics_service import group_analytics
from app.services.permission_service import PermissionService
from app.services.recurring_service import RecurringService
from app.services.subtask_service import SubtaskService
from app.services.task_service import TaskService
from app.services.telegram_service import display_name

router = Router()
e = html.escape
FREQ = {"DAILY": "каждый день", "WEEKLY": "каждую неделю", "MONTHLY": "каждый месяц"}


def fmt_hours(h: float) -> str:
    return f"{round(h)} ч" if h < 48 else f"{round(h / 24, 1)} дн"


@router.message(Command("id"))
@handle_errors
async def my_id(message: Message):
    await message.answer(f"Ваш Telegram ID: <code>{message.from_user.id}</code>\n"
                         f"ID этого чата: <code>{message.chat.id}</code>", parse_mode="HTML")


@router.message(Command("digest"))
@handle_errors
async def digest(message: Message, session, user, group, member):
    arg = args_of(message).lower()
    if group is None:
        if arg in ("on", "off"):
            user.digest_dm = arg == "on"
        await message.answer(
            f"Личные сводки: {'включены ✅' if user.digest_dm else 'выключены'}.\n"
            "Утром — если на сегодня есть ваши задачи, в пятницу вечером — итоги недели.\n"
            "Изменить: /digest on или /digest off")
        return
    if arg in ("on", "off"):
        PermissionService.ensure_group_admin(member)
        group.digest_enabled = arg == "on"
    await message.answer(
        f"Сводка группы {'включена ✅' if group.digest_enabled else 'выключена'}.\n"
        "Утром в 07:00 — задачи на день и утреннее дуа (сообщение удаляется в 12:00).\n"
        "В пятницу в 18:00 — итоги недели (удаляется через час).\n"
        "Включить или выключить (админы): /digest on или /digest off")


async def _render_repeats(session, group: Group):
    rules = await RecurringService.list_for_group(session, group.id)
    if not rules:
        return ("🔁 Повторяющихся задач нет.\nСоздайте задачу через /task и на последнем шаге нажмите «Повтор».",
                None)
    lines, rows = ["🔁 <b>Повторяющиеся задачи</b>"], []
    for i, r in enumerate(rules[:20], 1):
        who = display_name(await session.get(User, r.assignee_id)) if r.assignee_id else "—"
        lines.append(f"{i}. {e(r.title)} — {FREQ[r.frequency]}\n    👤 {e(who)} · следующая: "
                     f"{e(fmt_long(r.next_deadline_at, group.timezone))}")
        rows.append([InlineKeyboardButton(text=f"⏹ Остановить №{i}", callback_data=f"rp:stop:{r.id}")])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(Command("repeats"))
@handle_errors
async def repeats(message: Message, session, user, group):
    if group is None:
        await message.answer(GROUP_ONLY)
        return
    text, markup = await _render_repeats(session, group)
    await message.answer(text, reply_markup=markup, parse_mode="HTML")


@router.callback_query(F.data.startswith("rp:stop:"))
@handle_cb_errors
async def stop_repeat(cb: CallbackQuery, session, user):
    rule = await RecurringService.stop(session, uuid.UUID(cb.data.split(":")[2]), user)
    text, markup = await _render_repeats(session, await session.get(Group, rule.group_id))
    await cb.message.edit_text(text, reply_markup=markup, parse_mode="HTML")
    await cb.answer("Остановлено")


@router.message(Command("sub"))
@handle_errors
async def sub(message: Message, session, user):
    parts = args_of(message).split(maxsplit=1)
    if not parts:
        raise InvalidInput("Формат: /sub #номер — показать чек-лист, /sub #номер Текст — добавить пункт")
    task_id = await TaskService.resolve_ref(session, parts[0], user)
    if len(parts) == 2:
        await SubtaskService.add(session, task_id, user, parts[1])
    task, subs = await SubtaskService.list(session, task_id, user)
    done = sum(1 for s in subs if s.done)
    lines = [f"☑️ <b>{e(task.title)}</b> {short(task)} — {done}/{len(subs)}"]
    lines += [f"{'✅' if s.done else '⬜️'} {e(s.title)}" for s in subs] or ["Пунктов пока нет."]
    await message.answer("\n".join(lines), parse_mode="HTML",
                         reply_markup=app_button("📋 Отметить в приложении", False, f"task_{task.id}"))


@router.message(Command("stats"))
@handle_errors
async def stats(message: Message, session, user, group):
    if group is None:
        await message.answer(GROUP_ONLY)
        return
    a = await group_analytics(session, group.id, 30)
    s = a["summary"]
    lines = ["📈 <b>Статистика за 30 дней</b>", f"✅ Закрыто: {s['done']} · 🆕 Создано: {s['created']}",
             f"🟡 Активных: {s['active']} · 🔴 Просрочено: {s['overdue']}"]
    if s["avg_hours"] is not None:
        lines.append(f"⏱ Средний срок выполнения: {fmt_hours(s['avg_hours'])}")
    if s["on_time_pct"] is not None:
        lines.append(f"🎯 Вовремя: {s['on_time_pct']}%")
    lines += ["", "<b>Нагрузка</b>"]
    for m in a["members"][:10]:
        flag = " ⚠️ перегружен" if m["overloaded"] else ""
        lines.append(f"• {e(display_name(m['user']))}: в работе {m['active']}, просрочено {m['overdue']}, "
                     f"закрыто {m['done']}{flag}")
    await message.answer("\n".join(lines), parse_mode="HTML",
                         reply_markup=app_button("📈 Подробнее в приложении", False, "stats"))
