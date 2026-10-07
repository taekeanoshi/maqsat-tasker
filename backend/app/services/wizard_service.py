"""/task button wizard: deadline -> assignee -> text -> confirm. State is stored per (chat, author)."""
from datetime import datetime, timedelta
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.errors import DeadlineInPast, InvalidInput, NotMember, UserNotRegistered
from app.core.nlp import parse_deadline_input
from app.core.timeutils import get_zone, utcnow
from app.database.models import Group, GroupMember, ReminderDraft, Task, TaskDraft, User
from app.services.group_service import GroupService
from app.services.permission_service import PermissionService
from app.services.recurring_service import RecurringService
from app.services.task_service import TaskService

TTL = timedelta(minutes=15)
INPUT_STEPS = ("DEADLINE", "TEXT")
REPEATS = ("NONE", "DAILY", "WEEKLY", "MONTHLY")
PRIORITIES = ("LOW", "MEDIUM", "HIGH", "URGENT")
EDIT_STEPS = {"dl": "DEADLINE", "as": "ASSIGNEE", "tx": "TEXT"}
PRESETS = {"tom18": (1, 18), "after18": (2, 18)}  # quick buttons: tomorrow 18:00, day after tomorrow 18:00


def next_step(d: TaskDraft) -> str:
    if d.group_id is None:
        return "GROUP"
    if d.deadline is None:
        return "DEADLINE"
    if d.assignee_id is None:
        return "ASSIGNEE"
    if not d.title:
        return "TEXT"
    return "CONFIRM"


class WizardService:
    @staticmethod
    def touch(d: TaskDraft, now: datetime | None = None) -> None:
        d.expires_at = (now or utcnow()) + TTL

    @staticmethod
    async def get_active(session: AsyncSession, chat_id: int, user_id, now: datetime | None = None) -> TaskDraft | None:
        """Only the author's own draft in this chat; other people's messages/clicks never match."""
        d = (await session.execute(select(TaskDraft).where(TaskDraft.chat_id == chat_id,
                                                           TaskDraft.user_id == user_id))).scalar_one_or_none()
        if d is not None and d.expires_at <= (now or utcnow()):
            await session.delete(d)
            await session.flush()
            return None
        return d

    @classmethod
    async def start(cls, session: AsyncSession, chat_id: int, user: User, group: Group | None = None,
                    title: str | None = None, preferred_assignee_id=None, source: str = "COMMAND",
                    now: datetime | None = None) -> tuple[TaskDraft, int | None]:
        """Starts (or restarts) the author's wizard. Returns the draft and the message id of a replaced one."""
        now = now or utcnow()
        old = (await session.execute(select(TaskDraft).where(TaskDraft.chat_id == chat_id,
                                                             TaskDraft.user_id == user.id))).scalar_one_or_none()
        old_mid = old.message_id if old else None
        if old is not None:
            await session.delete(old)
        # one wizard at a time: a pending /remind in this chat is dropped
        await session.execute(delete(ReminderDraft).where(ReminderDraft.chat_id == chat_id,
                                                          ReminderDraft.user_id == user.id))
        await session.flush()
        group_id = group.id if group else None
        if group_id is None:
            groups = await GroupService.list_user_groups(session, user.id)
            if not groups:
                raise NotMember("Сначала добавьте бота в группу и напишите там любое сообщение.")
            if len(groups) == 1:
                group_id = groups[0][0].id
        else:
            await PermissionService.get_membership(session, group_id, user.id)
        d = TaskDraft(chat_id=chat_id, user_id=user.id, group_id=group_id, source=source, repeat="NONE",
                      priority="MEDIUM", title=(title or "").strip()[:255] or None,
                      preferred_assignee_id=preferred_assignee_id)
        d.step = next_step(d)
        cls.touch(d, now)
        session.add(d)
        await session.flush()
        return d, old_mid

    @classmethod
    async def set_group(cls, session, d: TaskDraft, group_id, user: User) -> None:
        await PermissionService.get_membership(session, group_id, user.id)
        d.group_id = group_id
        d.assignee_id = None
        d.step = next_step(d)
        cls.touch(d)

    @staticmethod
    async def group_tz(session, d: TaskDraft) -> str:
        g = await session.get(Group, d.group_id)
        return g.timezone if g else "Asia/Almaty"

    @classmethod
    async def set_deadline_text(cls, session, d: TaskDraft, text: str, now: datetime | None = None) -> None:
        now = now or utcnow()
        at = parse_deadline_input(text, await cls.group_tz(session, d), now)
        cls._apply_deadline(d, at, now)

    @classmethod
    async def set_deadline_preset(cls, session, d: TaskDraft, code: str, now: datetime | None = None) -> None:
        if code not in PRESETS:
            raise InvalidInput("Неизвестный вариант времени.")
        now = now or utcnow()
        tz = get_zone(await cls.group_tz(session, d))
        days, hour = PRESETS[code]
        local = (now.astimezone(tz) + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)
        cls._apply_deadline(d, local.astimezone(now.tzinfo), now)

    @classmethod
    def _apply_deadline(cls, d: TaskDraft, at: datetime, now: datetime) -> None:
        if at <= now:
            raise DeadlineInPast()
        d.deadline = at
        d.step = next_step(d)
        cls.touch(d, now)

    @classmethod
    async def set_assignee(cls, session, d: TaskDraft, assignee_id) -> None:
        ok = (await session.execute(select(GroupMember.id).where(GroupMember.group_id == d.group_id,
                                                                 GroupMember.user_id == assignee_id))).first()
        if not ok:
            raise UserNotRegistered()
        d.assignee_id = assignee_id
        d.step = next_step(d)
        cls.touch(d)

    @classmethod
    def set_title(cls, d: TaskDraft, text: str) -> None:
        title = (text or "").strip()
        if not title:
            raise InvalidInput("Название задачи не может быть пустым.")
        d.title = title[:255]
        d.step = next_step(d)
        cls.touch(d)

    @classmethod
    def edit(cls, d: TaskDraft, what: str) -> None:
        if what not in EDIT_STEPS:
            raise InvalidInput("Неизвестное поле.")
        d.step = EDIT_STEPS[what]
        cls.touch(d)

    @classmethod
    def back(cls, d: TaskDraft) -> None:
        d.step = next_step(d)
        cls.touch(d)

    @classmethod
    def cycle_repeat(cls, d: TaskDraft) -> None:
        d.repeat = REPEATS[(REPEATS.index(d.repeat) + 1) % len(REPEATS)]
        cls.touch(d)

    @classmethod
    def cycle_priority(cls, d: TaskDraft) -> None:
        d.priority = PRIORITIES[(PRIORITIES.index(d.priority) + 1) % len(PRIORITIES)]
        cls.touch(d)

    @staticmethod
    async def cancel(session, d: TaskDraft) -> None:
        await session.delete(d)
        await session.flush()

    @staticmethod
    async def candidates(session, d: TaskDraft, me: User) -> list[User]:
        """Group members for the assignee buttons: me first, then the suggested person, then by name."""
        members = [u for u, _ in await GroupService.list_members(session, d.group_id)]

        def key(u: User):
            return (u.id != me.id, u.id != d.preferred_assignee_id,
                    ((u.first_name or "") + (u.last_name or "") + (u.username or "")).lower())
        return sorted(members, key=key)

    @staticmethod
    async def confirm(session, d: TaskDraft, user: User, now: datetime | None = None):
        if next_step(d) != "CONFIRM":
            raise InvalidInput("Заполните все шаги.")
        task: Task = await TaskService.create_task(session, d.group_id, user, d.assignee_id, d.title, d.deadline,
                                                   d.priority, now=now)
        rule = None
        if d.repeat != "NONE":
            group = await session.get(Group, d.group_id)
            rule = await RecurringService.create_from_task(session, task, d.repeat, group.timezone)
        await session.delete(d)
        await session.flush()
        return task, rule

    @staticmethod
    async def purge_expired(session, now: datetime | None = None) -> None:
        await session.execute(delete(TaskDraft).where(TaskDraft.expires_at <= (now or utcnow())))
