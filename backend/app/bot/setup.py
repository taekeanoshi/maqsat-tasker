from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from app.bot.handlers import ai, app as app_h, assistant, clear, extras, health, reminders, report, start, tasks, wizard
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
    # reminders before wizard: its text handler only fires while the author's /remind waits for input
    # ai (/ai, @bot mentions) after the dialog-driven routers: their text handlers win while a dialog is open
    # assistant goes last: its plain-text handler takes private messages nobody else wanted
    dp.include_routers(start.router, app_h.router, clear.router, report.router, reminders.router, wizard.router, extras.router, tasks.router,
                       health.router, ai.router, assistant.router)
    return dp
