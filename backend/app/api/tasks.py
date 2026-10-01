from uuid import UUID
from fastapi import APIRouter, BackgroundTasks, Depends, Request
from app.api.auth import current_user, get_session, kick_delivery
from app.api.common import normalize_deadline, tasks_out
from app.database.models import Group, User
from app.schemas.task import AssignIn, DeadlineIn, TaskOut, TaskPatch
from app.services.permission_service import PermissionService
from app.services.task_service import TaskService

router = APIRouter(tags=["tasks"])


async def _out(session, task, user) -> TaskOut:
    _, member = await PermissionService.load_task(session, task.id, user)
    return (await tasks_out(session, [task], user, member))[0]


@router.get("/tasks/{task_id}", response_model=TaskOut)
async def get_task(task_id: UUID, user: User = Depends(current_user), session=Depends(get_session)):
    return await _out(session, await TaskService.get_task(session, task_id, user), user)


@router.patch("/tasks/{task_id}", response_model=TaskOut)
async def patch_task(task_id: UUID, body: TaskPatch, user: User = Depends(current_user), session=Depends(get_session)):
    task = await TaskService.update_fields(session, task_id, user, **body.model_dump(exclude_unset=True))
    await session.commit()
    return await _out(session, task, user)


@router.post("/tasks/{task_id}/complete", response_model=TaskOut)
async def complete(task_id: UUID, user: User = Depends(current_user), session=Depends(get_session)):
    task = await TaskService.complete(session, task_id, user)
    await session.commit()
    return await _out(session, task, user)


@router.post("/tasks/{task_id}/cancel", response_model=TaskOut)
async def cancel(task_id: UUID, user: User = Depends(current_user), session=Depends(get_session)):
    task = await TaskService.cancel(session, task_id, user)
    await session.commit()
    return await _out(session, task, user)


@router.post("/tasks/{task_id}/assign", response_model=TaskOut)
async def assign(task_id: UUID, body: AssignIn, request: Request, background: BackgroundTasks,
                 user: User = Depends(current_user), session=Depends(get_session)):
    task = await TaskService.assign(session, task_id, user, body.assignee_id)
    await session.commit()
    kick_delivery(request, background)
    return await _out(session, task, user)


@router.post("/tasks/{task_id}/deadline", response_model=TaskOut)
async def deadline(task_id: UUID, body: DeadlineIn, user: User = Depends(current_user), session=Depends(get_session)):
    current = await TaskService.get_task(session, task_id, user)
    group = await session.get(Group, current.group_id)
    task = await TaskService.set_deadline(session, task_id, user, normalize_deadline(body.deadline, group.timezone))
    await session.commit()
    return await _out(session, task, user)
