from datetime import datetime
from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from sqlalchemy import select
from app.api.auth import current_user, get_session, kick_delivery
from app.api.common import normalize_deadline, tasks_out
from app.database.models import Task, User
from app.schemas.task import GroupOut, MemberOut, Priority, Status, TaskCreate, TaskOut, UserOut
from app.services.access import load_group
from app.services.group_service import GroupService
from app.services.task_query import search_tasks
from app.services.task_service import TaskService

router = APIRouter(tags=["groups"])


def _group_out(g, m) -> GroupOut:
    return GroupOut(id=g.id, title=g.title, timezone=g.timezone, role=m.role)


@router.get("/groups", response_model=list[GroupOut])
async def list_groups(user: User = Depends(current_user), session=Depends(get_session)):
    return [_group_out(g, m) for g, m in await GroupService.list_user_groups(session, user.id)]


@router.get("/groups/{group_id}", response_model=GroupOut)
async def get_group(group_id: UUID, user: User = Depends(current_user), session=Depends(get_session)):
    g, m = await load_group(session, group_id, user)
    return _group_out(g, m)


@router.get("/groups/{group_id}/members", response_model=list[MemberOut])
async def members(group_id: UUID, user: User = Depends(current_user), session=Depends(get_session)):
    g, _ = await load_group(session, group_id, user)
    tasks = (await session.execute(select(Task).where(Task.group_id == g.id))).scalars().all()
    out = []
    for u, m in await GroupService.list_members(session, g.id):
        mine = [t for t in tasks if t.assignee_id == u.id]
        out.append(MemberOut(user=UserOut.model_validate(u), role=m.role,
                             active=sum(t.status in ("TODO", "IN_PROGRESS") for t in mine),
                             overdue=sum(t.status == "OVERDUE" for t in mine)))
    return out


@router.get("/groups/{group_id}/tasks", response_model=list[TaskOut])
async def list_tasks(group_id: UUID, user: User = Depends(current_user), session=Depends(get_session),
                     status: Annotated[list[Status] | None, Query()] = None, assignee_id: UUID | None = None,
                     priority: Priority | None = None, q: Annotated[str | None, Query(max_length=100)] = None,
                     due_from: datetime | None = None, due_to: datetime | None = None,
                     limit: Annotated[int, Query(ge=1, le=200)] = 100, offset: Annotated[int, Query(ge=0)] = 0):
    g, m = await load_group(session, group_id, user)
    tasks = await search_tasks(session, g.id, status, assignee_id, priority, q, due_from, due_to, limit, offset)
    return await tasks_out(session, tasks, user, m)


@router.post("/groups/{group_id}/tasks", response_model=TaskOut, status_code=201)
async def create_task(group_id: UUID, body: TaskCreate, request: Request, background: BackgroundTasks,
                      user: User = Depends(current_user), session=Depends(get_session)):
    g, m = await load_group(session, group_id, user)
    task = await TaskService.create_task(session, g.id, user, body.assignee_id, body.title,
                                         normalize_deadline(body.deadline, g.timezone), body.priority,
                                         body.description)
    await session.commit()
    kick_delivery(request, background)
    return (await tasks_out(session, [task], user, m))[0]
