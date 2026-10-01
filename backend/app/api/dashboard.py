from uuid import UUID
from fastapi import APIRouter, Depends
from app.api.auth import current_user, get_session
from app.api.common import tasks_out
from app.api.groups import _group_out
from app.core.timeutils import utcnow
from app.database.models import User
from app.schemas.task import DashboardOut, StatsOut
from app.services.access import load_group
from app.services.task_query import search_tasks
from app.services.task_service import TaskService

router = APIRouter(tags=["dashboard"])


@router.get("/groups/{group_id}/stats", response_model=StatsOut)
async def stats(group_id: UUID, user: User = Depends(current_user), session=Depends(get_session)):
    g, _ = await load_group(session, group_id, user)
    return await TaskService.group_stats(session, g.id)


@router.get("/groups/{group_id}/dashboard", response_model=DashboardOut)
async def dashboard(group_id: UUID, user: User = Depends(current_user), session=Depends(get_session)):
    g, m = await load_group(session, group_id, user)
    upcoming = await search_tasks(session, g.id, ["TODO", "IN_PROGRESS"], due_from=utcnow(), limit=5)
    return DashboardOut(group=_group_out(g, m), stats=await TaskService.group_stats(session, g.id),
                        upcoming=await tasks_out(session, upcoming, user, m))
