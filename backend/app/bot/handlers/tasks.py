import re
from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message
from app.bot.handlers.common import STATUS, app_button, args_of, handle_errors
from app.core.errors import AppError, Forbidden, InvalidInput, UserNotRegistered
from app.core.timeutils import fmt_long, fmt_short, get_zone, parse_local_deadline
from app.database.models import Group, GroupMember, Task, User
from app.services.group_service import GroupService
from app.services.permission_service import PermissionService
from app.services.task_service import ACTIVE, TaskService
from app.services.telegram_service import display_name

router = Router()
TASK_RE = re.compile(r"^(?P<title>.+?)\s+(?:@(?P<user>\w+)\s+)?(?P<dt>\d{2}\.\d{2}\.\d{4}\s+\d{2}:\d{2})$", re.S)
GROUP_ONLY = "Эта команда работает в группе, где подключён бот."


def short(task: Task) -> str:
    return "#" + str(task.id).replace("-", "")[:8]


async def users_map(session, tasks: list[Task]) -> dict:
    ids = {t.assignee_id for t in tasks if t.assignee_id}
    if not ids:
        return {}
    from sqlalchemy import select
    return {u.id: u for u in (await session.execute(select(User).where(User.id.in_(ids)))).scalars()}


def line(t: Task, tz: str, who: User | None) -> str:
    return (f"{short(t)} {t.title}\n👤 {display_name(who)}\n⏰ {fmt_short(t.deadline, tz)}\n{STATUS[t.status]}")


@router.message(Command("task"))
@handle_errors
async def create_task(message: Message, session, user, group: Group | None):
    if group is None:
        await message.answer(GROUP_ONLY)
        return
    m = TASK_RE.match(args_of(message))
    if not m:
        await message.answer("Формат: /task Название [@username] ДД.ММ.ГГГГ ЧЧ:ММ\n"
                             "Или ответьте этой командой на сообщение исполнителя.")
        return
    deadline = parse_local_deadline(m["dt"], group.timezone)
    rm = message.reply_to_message
    if rm and rm.from_user and not rm.from_user.is_bot:
        assignee = await GroupService.upsert_user(session, rm.from_user.id, rm.from_user.username,
                                                  rm.from_user.first_name, rm.from_user.last_name)
    elif m["user"]:
        assignee = await GroupService.find_member_by_username(session, group.id, m["user"])
        if assignee is None:
            raise UserNotRegistered()
    else:
        raise InvalidInput("Укажите исполнителя: @username или ответьте на его сообщение.")
    task = await TaskService.create_task(session, group.id, user, assignee.id, m["title"].strip(), deadline)
    await message.answer(f"✅ Задача {short(task)} создана\n\n{task.title}\n👤 {display_name(assignee)}\n"
                         f"⏰ {fmt_long(task.deadline, group.timezone)}")


@router.message(Command("tasks"))
@handle_errors
async def tasks_cmd(message: Message, session, user, group: Group | None):
    if group is None:
        await message.answer(GROUP_ONLY)
        return
    tasks = await TaskService.list_group_tasks(session, group.id, ACTIVE)
    if not tasks:
        await message.answer("📋 Активных задач нет.", reply_markup=app_button("📋 Открыть все задачи", False))
        return
    um = await users_map(session, tasks)
    body = "\n\n".join(line(t, group.timezone, um.get(t.assignee_id)) for t in tasks[:20])
    await message.answer("📋 Задачи команды\n\n" + body, reply_markup=app_button("📋 Открыть все задачи", False))


@router.message(Command("mytasks"))
@handle_errors
async def mytasks(message: Message, session, user, group: Group | None):
    tasks = await TaskService.list_user_tasks(session, user, group.id if group else None)
    tz = group.timezone if group else "Asia/Almaty"
    over = [t for t in tasks if t.status == "OVERDUE"]
    act = [t for t in tasks if t.status in ("TODO", "IN_PROGRESS")]
    done = [t for t in tasks if t.status == "DONE"][-5:]

    def sec(title, items):
        return f"{title}\n" + "\n".join(f"{short(t)} {t.title} — {fmt_short(t.deadline, tz)}" for t in items) if items else ""

    text = "\n\n".join(x for x in (sec("🔴 Просрочено", over), sec("🟡 Активные", act), sec("🟢 Выполненные", done)) if x)
    await message.answer(text or "У вас нет задач.", reply_markup=app_button("Открыть в приложении", message.chat.type == "private"))


@router.message(Command("done"))
@handle_errors
async def done(message: Message, session, user):
    arg = args_of(message)
    if not arg:
        raise InvalidInput("Формат: /done <номер задачи>")
    task = await TaskService.complete(session, await TaskService.resolve_ref(session, arg.split()[0], user), user)
    await message.answer(f"🟢 Задача {short(task)} выполнена: {task.title}")


@router.message(Command("cancel"))
@handle_errors
async def cancel(message: Message, session, user):
    arg = args_of(message)
    if not arg:
        raise InvalidInput("Формат: /cancel <номер задачи>")
    task = await TaskService.cancel(session, await TaskService.resolve_ref(session, arg.split()[0], user), user)
    await message.answer(f"⚫ Задача {short(task)} отменена: {task.title}")


@router.message(Command("deadline"))
@handle_errors
async def deadline(message: Message, session, user):
    parts = args_of(message).split(maxsplit=1)
    if len(parts) != 2:
        raise InvalidInput("Формат: /deadline <номер> ДД.ММ.ГГГГ ЧЧ:ММ")
    task_id = await TaskService.resolve_ref(session, parts[0], user)
    task = await TaskService.get_task(session, task_id, user)
    group = await session.get(Group, task.group_id)
    task = await TaskService.set_deadline(session, task_id, user, parse_local_deadline(parts[1], group.timezone))
    await message.answer(f"📅 Новый дедлайн для {short(task)}: {fmt_long(task.deadline, group.timezone)}")


@router.message(Command("assign"))
@handle_errors
async def assign(message: Message, session, user, group: Group | None):
    if group is None:
        await message.answer(GROUP_ONLY)
        return
    rm = message.reply_to_message
    arg = args_of(message)
    if not arg or not (rm and rm.from_user and not rm.from_user.is_bot):
        raise InvalidInput("Формат: ответьте на сообщение нового исполнителя командой /assign <номер>")
    new = await GroupService.upsert_user(session, rm.from_user.id, rm.from_user.username,
                                         rm.from_user.first_name, rm.from_user.last_name)
    task = await TaskService.assign(session, await TaskService.resolve_ref(session, arg.split()[0], user),
                                    user, new.id)
    await message.answer(f"👤 Задача {short(task)} назначена: {display_name(new)}")


@router.message(Command("taskinfo"))
@handle_errors
async def taskinfo(message: Message, session, user):
    arg = args_of(message)
    if not arg:
        raise InvalidInput("Формат: /taskinfo <номер задачи>")
    task = await TaskService.get_task(session, await TaskService.resolve_ref(session, arg.split()[0], user), user)
    group = await session.get(Group, task.group_id)
    creator, assignee = await session.get(User, task.creator_id), await session.get(User, task.assignee_id) if task.assignee_id else None
    await message.answer(
        f"{short(task)} {task.title}\n\n{task.description or ''}\n{STATUS[task.status]} • {task.priority}\n"
        f"👤 Исполнитель: {display_name(assignee)}\n✍️ Создал: {display_name(creator)}\n"
        f"⏰ {fmt_long(task.deadline, group.timezone)}",
        reply_markup=app_button("📋 Открыть задачу", message.chat.type == "private", f"task_{task.id}"))


@router.message(Command("timezone"))
@handle_errors
async def timezone(message: Message, session, user, group: Group | None, member: GroupMember | None):
    if group is None:
        await message.answer(GROUP_ONLY)
        return
    arg = args_of(message)
    if not arg:
        await message.answer(f"Часовой пояс группы: {group.timezone}\nИзменить: /timezone Asia/Almaty")
        return
    PermissionService.ensure_group_admin(member)
    get_zone(arg)  # validates
    group.timezone = arg
    await message.answer(f"🕐 Часовой пояс группы: {arg}")
