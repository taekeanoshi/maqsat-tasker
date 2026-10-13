import hmac
import logging
import time
from contextlib import asynccontextmanager
from urllib.parse import urlparse
from aiogram.types import Update
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.api.setup import install_api
from app.bot.setup import build_bot, build_dispatcher
from app.core.config import get_settings
from app.database.session import SessionLocal
from app.scheduler.deadline_scheduler import run_once
from app.services import alerts
from app.services.clear_service import JournalMiddleware
from app.services.monitoring_service import db_ping
from app.services.telegram_service import TelegramSender

logging.basicConfig(level=logging.INFO)
settings = get_settings()  # exits with a clear configuration error if BOT_TOKEN is missing
bot = build_bot()
dp = build_dispatcher(SessionLocal)
bot.session.middleware(JournalMiddleware(SessionLocal))  # journal of group messages for /clear
sender = TelegramSender(bot)


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await bot.session.close()


app = FastAPI(title="Maqsat Tasker API", version="0.4.0", lifespan=lifespan)
app.state.session_factory, app.state.sender, app.state.settings = SessionLocal, sender, settings

if settings.mini_app_url:
    u = urlparse(settings.mini_app_url)
    app.add_middleware(CORSMiddleware, allow_origins=[f"{u.scheme}://{u.netloc}"],
                       allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type"])
install_api(app)


def _check(secret_expected: str, provided: str | None):
    if not secret_expected or not provided or not hmac.compare_digest(secret_expected, provided):
        raise HTTPException(status_code=403, detail="forbidden")


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/health/db")
async def health_db():
    """For external monitors (e.g. cron-job.org with failure e-mails): 200 = database reachable."""
    try:
        async with SessionLocal() as s:
            return await db_ping(s)
    except Exception as e:
        await alerts.notify_admin(bot, "health/db", e)
        return JSONResponse({"status": "error", "code": type(e).__name__}, status_code=503)


@app.post("/telegram/webhook")
async def telegram_webhook(request: Request, x_telegram_bot_api_secret_token: str | None = Header(default=None)):
    _check(settings.webhook_secret, x_telegram_bot_api_secret_token)
    update = Update.model_validate(await request.json(), context={"bot": bot})
    started = time.perf_counter()
    try:
        await dp.feed_update(bot, update)
        logging.getLogger("timing").info("update %s handled in %d ms", update.update_id,
                                         (time.perf_counter() - started) * 1000)
    except Exception as e:
        await alerts.notify_admin(bot, "webhook", e)
        raise
    return {"ok": True}


@app.api_route("/internal/cron/tick", methods=["GET", "POST"])
async def cron_tick(x_cron_secret: str | None = Header(default=None), authorization: str | None = Header(default=None)):
    """Scheduler tick for serverless hosts. Call every minute from Vercel Cron (sends `Authorization: Bearer
    <CRON_SECRET>`) or any external cron with header `X-Cron-Secret: <CRON_SECRET>`."""
    bearer = authorization[7:] if authorization and authorization.startswith("Bearer ") else None
    _check(settings.cron_secret, x_cron_secret or bearer)
    started = time.perf_counter()
    try:
        result = await run_once(SessionLocal, sender, settings.bot_username, settings.miniapp_short_name,
                                default_tz=settings.default_timezone)
        result["ms"] = round((time.perf_counter() - started) * 1000)
        return result
    except Exception as e:
        await alerts.notify_admin(bot, "cron", e)
        raise
