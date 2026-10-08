from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from app.api.auth import current_user, get_session
from app.core.errors import TaskNotFound
from app.database.models import RecurringTask, User
from app.schemas.features import ReminderCreate, ReminderOut, RemindersOut, AnalyticsOut, MemberStatOut, RecurringOut, SubtaskCreate, SubtaskOut, SubtaskPatch
from app.schemas.task import UserOut
from app.services.access import load_group
from app.services.analytics_service import group_analytics
from app.services.permission_service import MANAGER_ROLES
from app.services.recurring_service import RecurringService
from app.services.reminder_service import ReminderService, repeat_label
from app.core.timeutils import get_zone, utcnow
from app.api.common import normalize_deadline
from app.core.config import get_settings
from datetime import timedelta
from app.services.subtask_service import SubtaskService

router = APIRouter(tags=["features"])


@router.get("/tasks/{task_id}/subtasks", response_model=list[SubtaskOut])
async def list_subtasks(task_id: UUID, user: User = Depends(current_user), session=Depends(get_session)):
    _, subs = await SubtaskService.list(session, task_id, user)
    return subs


@router.post("/tasks/{task_id}/subtasks", response_model=SubtaskOut, status_code=201)
async def add_subtask(task_id: UUID, body: SubtaskCreate, user: User = Depends(current_user),
                      session=Depends(get_session)):
    sub = await SubtaskService.add(session, task_id, user, body.title)
    await session.commit()
    return sub


@router.patch("/tasks/{task_id}/subtasks/{subtask_id}", response_model=SubtaskOut)
async def patch_subtask(task_id: UUID, subtask_id: UUID, body: SubtaskPatch, user: User = Depends(current_user),
                        session=Depends(get_session)):
    sub = await SubtaskService.update(session, task_id, subtask_id, user, done=body.done, title=body.title)
    await session.commit()
    return sub


@router.delete("/tasks/{task_id}/subtasks/{subtask_id}", status_code=204)
async def delete_subtask(task_id: UUID, subtask_id: UUID, user: User = Depends(current_user),
                         session=Depends(get_session)):
    await SubtaskService.delete(session, task_id, subtask_id, user)
    await session.commit()
    return Response(status_code=204)


@router.get("/groups/{group_id}/analytics", response_model=AnalyticsOut)
async def analytics(group_id: UUID, days: Annotated[int, Query(ge=1, le=365)] = 30,
                    user: User = Depends(current_user), session=Depends(get_session)):
    g, _ = await load_group(session, group_id, user)
    data = await group_analytics(session, g.id, days)
    members = [MemberStatOut(**{**m, "user": UserOut.model_validate(m["user"])}) for m in data["members"]]
    return AnalyticsOut(days=data["days"], summary=data["summary"], members=members)


@router.get("/groups/{group_id}/recurring", response_model=list[RecurringOut])
async def list_recurring(group_id: UUID, user: User = Depends(current_user), session=Depends(get_session)):
    g, member = await load_group(session, group_id, user)
    rules = await RecurringService.list_for_group(session, g.id)
    ids = {r.assignee_id for r in rules} | {r.creator_id for r in rules}
    users = {u.id: u for u in (await session.execute(select(User).where(User.id.in_(ids)))).scalars()} if ids else {}

    def uo(uid):
        return UserOut.model_validate(users[uid]) if uid in users else None
    return [RecurringOut(id=r.id, title=r.title, frequency=r.frequency, priority=r.priority,
                         next_deadline_at=r.next_deadline_at, assignee=uo(r.assignee_id), creator=uo(r.creator_id),
                         can_stop=r.creator_id == user.id or member.role in MANAGER_ROLES) for r in rules]


@router.delete("/groups/{group_id}/recurring/{rule_id}", status_code=204)
async def stop_recurring(group_id: UUID, rule_id: UUID, user: User = Depends(current_user),
                         session=Depends(get_session)):
    g, _ = await load_group(session, group_id, user)
    rule = await session.get(RecurringTask, rule_id)
    if rule is None or rule.group_id != g.id:
        raise TaskNotFound("Правило не найдено.")
    await RecurringService.stop(session, rule_id, user)
    await session.commit()
    return Response(status_code=204)


def _reminder_out(r) -> ReminderOut:
    tz = r.tz or get_settings().default_timezone
    return ReminderOut(id=r.id, text=r.text, event_at=r.event_at, remind_at=r.remind_at, lead=r.lead,
                       status=r.status, repeat=r.repeat or "NONE",
                       repeat_label=repeat_label(r.repeat or "NONE", r.event_at, tz, r.anchor_day))


@router.get("/reminders", response_model=RemindersOut)
async def list_reminders(user: User = Depends(current_user), session=Depends(get_session)):
    active = [r for r in await ReminderService.list_active(session, user.id) if r.lead != "PLAN"]
    recent = await ReminderService.list_recent(session, user.id, utcnow() - timedelta(days=7))
    return RemindersOut(active=[_reminder_out(r) for r in active], recent=[_reminder_out(r) for r in recent],
                        dm_enabled=user.notifications_enabled)


@router.post("/reminders", response_model=ReminderOut, status_code=201)
async def create_reminder(body: ReminderCreate, user: User = Depends(current_user), session=Depends(get_session)):
    tz = get_settings().default_timezone
    remind_at = normalize_deadline(body.remind_at, tz) if body.remind_at else None
    r = await ReminderService.create_direct(session, user.id, body.text, normalize_deadline(body.event_at, tz),
                                            body.lead, remind_at, repeat=body.repeat,
                                            anchor_day=normalize_deadline(body.event_at, tz).astimezone(
                                                get_zone(tz)).day if body.repeat in ("MONTHLY", "YEARLY") else None,
                                            tz=tz)
    await session.commit()
    return _reminder_out(r)


@router.delete("/reminders/{reminder_id}", status_code=204)
async def cancel_reminder(reminder_id: UUID, user: User = Depends(current_user), session=Depends(get_session)):
    await ReminderService.cancel(session, reminder_id, user.id)
    await session.commit()
    return Response(status_code=204)
