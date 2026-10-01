from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from app.bot.handlers import app as app_h, extras, start, tasks, wizard
from app.bot.middlewares.context import CallbackContextMiddleware, ContextMiddleware
from app.core.config import get_settings


def build_bot() -> Bot:
    return Bot(token=get_settings().bot_token, default=DefaultBotProperties())


def build_dispatcher(session_factory) -> Dispatcher:
    dp = Dispatcher()
    dp["session_factory"] = session_factory  # injected into handlers that ask for it
    dp.message.outer_middleware(ContextMiddleware(session_factory))
    dp.callback_query.outer_middleware(CallbackContextMiddleware(session_factory))
    # wizard goes before tasks: its /task handler replaces the old one (the one-line form is delegated back)
    dp.include_routers(start.router, app_h.router, wizard.router, extras.router, tasks.router)
    return dp
