import hmac
import logging
from contextlib import asynccontextmanager
from urllib.parse import urlparse
from aiogram.types import Update
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from app.api.setup import install_api
from app.bot.setup import build_bot, build_dispatcher
from app.core.config import get_settings
from app.database.session import SessionLocal
from app.scheduler.deadline_scheduler import run_once
from app.services.telegram_service import TelegramSender

logging.basicConfig(level=logging.INFO)
settings = get_settings()  # exits with a clear configuration error if BOT_TOKEN is missing
bot = build_bot()
dp = build_dispatcher(SessionLocal)
sender = TelegramSender(bot)


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await bot.session.close()


app = FastAPI(title="Maqsat Tasker API", version="0.2.0", lifespan=lifespan)
app.state.session_factory, app.state.sender, app.state.settings = SessionLocal, sender, settings

if settings.mini_app_url:
    u = urlparse(settings.mini_app_url)
    app.add_middleware(CORSMiddleware, allow_origins=[f"{u.scheme}://{u.netloc}"],
                       allow_methods=["GET", "POST", "PATCH"], allow_headers=["Authorization", "Content-Type"])
install_api(app)


def _check(secret_expected: str, provided: str | None):
    if not secret_expected or not provided or not hmac.compare_digest(secret_expected, provided):
        raise HTTPException(status_code=403, detail="forbidden")


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/telegram/webhook")
async def telegram_webhook(request: Request, x_telegram_bot_api_secret_token: str | None = Header(default=None)):
    _check(settings.webhook_secret, x_telegram_bot_api_secret_token)
    update = Update.model_validate(await request.json(), context={"bot": bot})
    await dp.feed_update(bot, update)
    return {"ok": True}


@app.post("/internal/cron/tick")
async def cron_tick(x_cron_secret: str | None = Header(default=None)):
    """Called every minute by an external cron (Vercel Cron / cron-job.org) in serverless setups."""
    _check(settings.cron_secret, x_cron_secret)
    return await run_once(SessionLocal, sender, settings.bot_username, settings.miniapp_short_name)
