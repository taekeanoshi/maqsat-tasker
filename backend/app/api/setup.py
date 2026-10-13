import logging
from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse
from app.api import auth, dashboard, features, groups, health, personal, tasks, users
from app.core import errors as E
from app.services import alerts
from app.services.access import GroupNotFound

log = logging.getLogger(__name__)
STATUS = {E.TaskNotFound: 404, E.NotFound: 404, GroupNotFound: 404, E.Forbidden: 403, E.NotMember: 403,
          E.InvalidInitData: 401, E.ExpiredInitData: 401, E.TaskAlreadyDone: 409, E.TaskCancelled: 409}


def install_api(app: FastAPI) -> None:
    api = APIRouter(prefix="/api/v1")
    for r in (users.router, groups.router, tasks.router, dashboard.router, features.router, personal.router, health.router):
        api.include_router(r)
    app.include_router(api)

    @app.exception_handler(E.AppError)
    async def app_error(_: Request, exc: E.AppError):
        return JSONResponse({"detail": exc.user_message, "code": type(exc).__name__},
                            status_code=STATUS.get(type(exc), 400))

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):  # never leak stack traces to clients
        log.exception("unhandled error")
        sender = getattr(request.app.state, "sender", None)
        await alerts.notify_admin(getattr(sender, "bot", None), f"api:{request.url.path}", exc)
        return JSONResponse({"detail": "Внутренняя ошибка сервера.", "code": "InternalError"}, status_code=500)
