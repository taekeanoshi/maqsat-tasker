import logging
from fastapi import BackgroundTasks, Depends, Header, Request
from app.core.errors import InvalidInitData
from app.core.security import validate_init_data
from app.database.models import User
from app.scheduler.deadline_scheduler import run_once
from app.services.group_service import GroupService

log = logging.getLogger(__name__)


async def get_session(request: Request):
    async with request.app.state.session_factory() as session:
        yield session


async def current_user(request: Request, session=Depends(get_session),
                       authorization: str | None = Header(default=None)) -> User:
    """Auth: `Authorization: tma <initData>`. The identity comes ONLY from the signature-verified initData;
    nothing the client sends as telegram_id is trusted."""
    if not authorization or not authorization.lower().startswith("tma "):
        raise InvalidInitData()
    s = request.app.state.settings
    tg = validate_init_data(authorization[4:].strip(), s.bot_token, s.initdata_max_age_seconds)
    return await GroupService.upsert_user(session, int(tg["id"]), tg.get("username"),
                                          tg.get("first_name"), tg.get("last_name"))


async def _deliver(state) -> None:
    try:
        await run_once(state.session_factory, state.sender, state.settings.bot_username,
                       state.settings.miniapp_short_name)
    except Exception:
        log.exception("immediate notification delivery failed (scheduler will retry)")


def kick_delivery(request: Request, background: BackgroundTasks) -> None:
    """Send fresh notifications right after the response instead of waiting for the next scheduler tick."""
    background.add_task(_deliver, request.app.state)
