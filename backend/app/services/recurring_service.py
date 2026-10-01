import calendar
import logging
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.errors import AppError, TaskNotFound
from app.core.timeutils import get_zone
from app.database.models import Group, RecurringTask, Task, User
from app.services.permission_service import MANAGER_ROLES, PermissionService

log = logging.getLogger(__name__)
FREQUENCIES = ("DAILY", "WEEKLY", "MONTHLY")
LEAD = timedelta(hours=24)  # a new occurrence appears 24h before its deadline


def next_after(deadline: datetime, frequency: str, month_day: int | None, tz_name: str) -> datetime:
    """Next deadline after `deadline`, keeping the local wall-clock time of the group's timezone."""
    tz = get_zone(tz_name)
    local = deadline.astimezone(tz)
    if frequency == "DAILY":
        day = local.date() + timedelta(days=1)
    elif frequency == "WEEKLY":
        day = local.date() + timedelta(days=7)
    elif frequency == "MONTHLY":
        y, m = (local.year + 1, 1) if local.month == 12 else (local.year, local.month + 1)
        dom = min(month_day or local.day, calendar.monthrange(y, m)[1])  # 31 -> last day of short months
        day = local.date().replace(year=y, month=m, day=dom)
    else:
        raise ValueError(frequency)
    return datetime.combine(day, local.time(), tz).astimezone(timezone.utc)


class RecurringService:
    @staticmethod
    async def create_from_task(session: AsyncSession, task: Task, frequency: str, tz_name: str) -> RecurringTask:
        if frequency not in FREQUENCIES:
            raise ValueError(frequency)
        rule = RecurringTask(group_id=task.group_id, creator_id=task.creator_id, assignee_id=task.assignee_id,
                             title=task.title, description=task.description, priority=task.priority,
                             frequency=frequency, month_day=task.deadline.astimezone(get_zone(tz_name)).day,
                             lead_hours=24, next_deadline_at=next_after(task.deadline, frequency, None, tz_name),
                             active=True, last_created_at=task.created_at)
        session.add(rule)
        await session.flush()
        return rule

    @staticmethod
    async def spawn_due(session: AsyncSession, now: datetime) -> int:
        from app.services.task_service import TaskService  # local import: avoid import cycle
        rules = (await session.execute(
            select(RecurringTask).where(RecurringTask.active.is_(True), RecurringTask.next_deadline_at <= now + LEAD)
            .order_by(RecurringTask.next_deadline_at).limit(100).with_for_update(skip_locked=True))).scalars().all()
        created = 0
        for rule in rules:
            group = await session.get(Group, rule.group_id)
            deadline = rule.next_deadline_at
            while deadline <= now:  # missed while the service was down: skip to the next future occurrence
                deadline = next_after(deadline, rule.frequency, rule.month_day, group.timezone)
            if deadline - LEAD > now:
                rule.next_deadline_at = deadline
                continue
            creator = await session.get(User, rule.creator_id)
            try:
                await TaskService.create_task(session, rule.group_id, creator, rule.assignee_id, rule.title, deadline,
                                              rule.priority, rule.description, now=now)
            except AppError as e:  # creator/assignee left the group: stop the rule instead of failing forever
                log.info("recurring rule %s disabled: %s", rule.id, e.user_message)
                rule.active = False
                continue
            rule.last_created_at = now
            rule.next_deadline_at = next_after(deadline, rule.frequency, rule.month_day, group.timezone)
            created += 1
        await session.flush()
        return created

    @staticmethod
    async def list_for_group(session: AsyncSession, group_id) -> list[RecurringTask]:
        return list((await session.execute(select(RecurringTask).where(
            RecurringTask.group_id == group_id, RecurringTask.active.is_(True))
            .order_by(RecurringTask.next_deadline_at))).scalars())

    @staticmethod
    async def stop(session: AsyncSession, rule_id, user: User) -> RecurringTask:
        rule = await session.get(RecurringTask, rule_id)
        if rule is None or not rule.active:
            raise TaskNotFound("Правило не найдено.")
        try:
            member = await PermissionService.get_membership(session, rule.group_id, user.id)
        except AppError:
            raise TaskNotFound("Правило не найдено.")  # IDOR: same answer as 'not found'
        if rule.creator_id != user.id and member.role not in MANAGER_ROLES:
            from app.core.errors import Forbidden
            raise Forbidden()
        rule.active = False
        await session.flush()
        return rule
