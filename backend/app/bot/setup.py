from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from app.bot.handlers import app as app_h, start, tasks
from app.bot.middlewares.context import ContextMiddleware
from app.core.config import get_settings


def build_bot() -> Bot:
    return Bot(token=get_settings().bot_token, default=DefaultBotProperties())


def build_dispatcher(session_factory) -> Dispatcher:
    dp = Dispatcher()
    dp.message.outer_middleware(ContextMiddleware(session_factory))
    dp.include_routers(start.router, app_h.router, tasks.router)
    return dp
