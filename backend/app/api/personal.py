"""Mini App API for the personal assistant: lists and items, day plan, focus timer. Everything is per user."""
from uuid import UUID
from fastapi import APIRouter, Depends, Request, Response
from app.api.auth import current_user, get_session
from app.api.common import normalize_deadline
from app.core.config import get_settings
from app.core.timeutils import get_zone, utcnow
from app.database.models import User
from app.schemas.features import (FocusOut, FocusStart, PersonalItemCreate, PersonalItemOut, PersonalItemPatch,
                                  PersonalListCreate, PersonalListOut, PlanBlockOut, PlanOut)
from app.services.digest_service import _local_day_bounds
from app.services.focus_service import FocusService, started_text
from app.services.personal_service import PersonalService
from app.services.plan_service import Plan, accept_plan, build_plan, save_plan

router = APIRouter(prefix="/personal", tags=["personal"])


def _tz() -> str:
    return get_settings().default_timezone


async def _list_out(session, lst) -> PersonalListOut:
    items = await PersonalService.items(session, lst.id)
    return PersonalListOut(id=lst.id, title=lst.title, kind=lst.kind, emoji=lst.emoji,
                           items=[PersonalItemOut.model_validate(i) for i in items])


@router.get("/lists", response_model=list[PersonalListOut])
async def get_lists(user: User = Depends(current_user), session=Depends(get_session)):
    out = [await _list_out(session, lst) for lst in await PersonalService.lists(session, user.id)]
    await session.commit()  # the inbox may have just been created
    return out


@router.post("/lists", response_model=PersonalListOut, status_code=201)
async def create_list(body: PersonalListCreate, user: User = Depends(current_user), session=Depends(get_session)):
    lst, _ = await PersonalService.get_or_create(session, user.id, body.title)
    out = await _list_out(session, lst)
    await session.commit()
    return out


@router.delete("/lists/{list_id}", status_code=204)
async def delete_list(list_id: UUID, user: User = Depends(current_user), session=Depends(get_session)):
    await PersonalService.delete_list(session, await PersonalService.get_list(session, list_id, user.id))
    await session.commit()
    return Response(status_code=204)


@router.post("/lists/{list_id}/items", response_model=PersonalItemOut, status_code=201)
async def add_item(list_id: UUID, body: PersonalItemCreate, user: User = Depends(current_user),
                   session=Depends(get_session)):
    lst = await PersonalService.get_list(session, list_id, user.id)
    due = normalize_deadline(body.due_at, _tz()) if body.due_at else None
    item = (await PersonalService.add(session, lst, [body.title], due))[0]
    await session.commit()
    return item


@router.post("/lists/{list_id}/clear-done", status_code=204)
async def clear_done(list_id: UUID, user: User = Depends(current_user), session=Depends(get_session)):
    await PersonalService.clear_done(session, await PersonalService.get_list(session, list_id, user.id))
    await session.commit()
    return Response(status_code=204)


@router.patch("/items/{item_id}", response_model=PersonalItemOut)
async def patch_item(item_id: UUID, body: PersonalItemPatch, user: User = Depends(current_user),
                     session=Depends(get_session)):
    item = await PersonalService.get_item(session, item_id, user.id)
    if body.title is not None:
        item.title = " ".join(body.title.split())
    if body.done is not None:
        PersonalService.set_done(item, body.done)
    if body.clear_due:
        item.due_at = None
    elif body.due_at is not None:
        item.due_at = normalize_deadline(body.due_at, _tz())
    await session.commit()
    return item


@router.delete("/items/{item_id}", status_code=204)
async def delete_item(item_id: UUID, user: User = Depends(current_user), session=Depends(get_session)):
    await session.delete(await PersonalService.get_item(session, item_id, user.id))
    await session.commit()
    return Response(status_code=204)


def _plan_out(plan: Plan, accepted: bool = False) -> PlanOut:
    from datetime import datetime
    return PlanOut(blocks=[PlanBlockOut(start=b.start_dt, end=b.end_dt, title=b.title, kind=b.kind,
                                        due=datetime.fromisoformat(b.due) if b.due else None, late=b.late)
                           for b in plan.blocks], skipped=plan.skipped, note=plan.note, accepted=accepted)


@router.get("/plan", response_model=PlanOut)
async def get_plan(user: User = Depends(current_user), session=Depends(get_session)):
    plan = await build_plan(session, user.id, _tz())
    row = await save_plan(session, user.id, plan, _tz())
    await session.commit()
    return _plan_out(plan, row.accepted)


@router.post("/plan/accept", response_model=PlanOut)
async def post_plan_accept(user: User = Depends(current_user), session=Depends(get_session)):
    plan = await build_plan(session, user.id, _tz())
    await save_plan(session, user.id, plan, _tz())
    await accept_plan(session, user.id, _tz())
    await session.commit()
    return _plan_out(plan, True)


async def _focus_out(session, user_id) -> FocusOut:
    now = utcnow()
    start, end = _local_day_bounds(now.astimezone(get_zone(_tz())).date(), _tz())
    total = await FocusService.seconds_between(session, user_id, start, end, now=now)
    f = await FocusService.active(session, user_id)
    if f is None:
        return FocusOut(active=False, today_seconds=total)
    return FocusOut(active=True, status=f.status, minutes=f.minutes, ends_at=f.ends_at, label=f.label, round=f.round,
                    today_seconds=total)


@router.get("/focus", response_model=FocusOut)
async def get_focus(user: User = Depends(current_user), session=Depends(get_session)):
    return await _focus_out(session, user.id)


@router.post("/focus/start", response_model=FocusOut)
async def start_focus(body: FocusStart, request: Request, user: User = Depends(current_user),
                      session=Depends(get_session)):
    f = await FocusService.start(session, user.id, user.telegram_id, body.minutes, (body.label or "").strip() or None)
    await session.commit()
    sender = getattr(request.app.state, "sender", None)
    if sender is not None:  # the timer lives in the chat: confirm there too
        try:
            await sender.send(user.telegram_id, started_text(f, _tz()), html=True, buttons=[("⏹ Стоп", "fc:stop")])
        except Exception:
            pass
    return await _focus_out(session, user.id)


@router.post("/focus/stop", response_model=FocusOut)
async def stop_focus(user: User = Depends(current_user), session=Depends(get_session)):
    await FocusService.stop(session, user.id)
    await session.commit()
    return await _focus_out(session, user.id)
