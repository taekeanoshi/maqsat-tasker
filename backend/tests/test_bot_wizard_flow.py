"""End-to-end: real aiogram dispatcher + middlewares + handlers, Telegram API replaced by a fake session."""
import time
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import (AnswerCallbackQuery, DeleteMessage, EditMessageText, GetChatMember, SendMessage)
from aiogram.types import Chat, ChatMemberMember, Message, Update, User as TgUser
from sqlalchemy import select
from app.bot.setup import build_dispatcher
from app.database.models import Task, TaskDraft

GROUP = -100


class FakeTelegram(BaseSession):
    def __init__(self):
        super().__init__()
        self.calls, self._mid = [], 500

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        if isinstance(method, (SendMessage, EditMessageText)):
            self._mid += 1
            chat_id = method.chat_id
            return Message(message_id=method.message_id if isinstance(method, EditMessageText) else self._mid,
                           date=int(time.time()), chat=Chat(id=chat_id, type="supergroup" if chat_id < 0 else "private"),
                           text=method.text)
        if isinstance(method, GetChatMember):
            return ChatMemberMember(user=TgUser(id=method.user_id, is_bot=False, first_name="U"))
        return True  # DeleteMessage, AnswerCallbackQuery, ...

    async def stream_content(self, *a, **kw):  # pragma: no cover
        yield b""

    async def close(self):
        pass

    def texts(self, kind):
        return [c.text for c in self.calls if isinstance(c, kind)]


def msg(uid, text, update_id, reply_to=None):
    m = {"message_id": update_id, "date": int(time.time()), "text": text,
         "chat": {"id": GROUP, "type": "supergroup", "title": "G1"},
         "from": {"id": uid, "is_bot": False, "first_name": f"U{uid}"}}
    if text.startswith("/"):
        m["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
    if reply_to:
        m["reply_to_message"] = reply_to
    return {"update_id": update_id, "message": m}


def cb(uid, data, message_id, update_id):
    return {"update_id": update_id, "callback_query": {
        "id": str(update_id), "chat_instance": "x", "data": data,
        "from": {"id": uid, "is_bot": False, "first_name": f"U{uid}"},
        "message": {"message_id": message_id, "date": int(time.time()), "text": "wizard",
                    "chat": {"id": GROUP, "type": "supergroup", "title": "G1"}}}}


def make_dp(session_factory):
    """aiogram routers are module singletons; detach them so every test gets a fresh dispatcher."""
    from app.bot.handlers import ai, app as app_h, assistant, clear, extras, health, reminders, report, start, tasks, wizard
    for r in (start.router, app_h.router, clear.router, report.router, reminders.router, wizard.router, extras.router, tasks.router,
              health.router, ai.router, assistant.router):
        r._parent_router = None
    return build_dispatcher(session_factory)


async def feed(dp, bot, raw):
    await dp.feed_update(bot, Update.model_validate(raw, context={"bot": bot}))


async def test_wizard_end_to_end(session_factory, world):
    tg = FakeTelegram()
    bot = Bot("123456:TEST_TOKEN", session=tg)
    dp = make_dp(session_factory)

    await feed(dp, bot, msg(1, "/task", 1))
    assert "Напишите дедлайн" in tg.texts(SendMessage)[-1]
    wizard_mid = tg._mid
    assert any(isinstance(c, DeleteMessage) for c in tg.calls)       # the /task command is removed

    await feed(dp, bot, msg(2, "завтра 18:00", 2))                 # bob's message is NOT taken
    assert len(tg.texts(EditMessageText)) == 0
    await feed(dp, bot, msg(1, "завтра 18:00", 3))                 # alice's is
    assert "Кто ответственный" in tg.texts(EditMessageText)[-1]

    await feed(dp, bot, cb(1, f"tw:as:{world['bob'].id}", wizard_mid, 4))
    assert "Напишите задание" in tg.texts(EditMessageText)[-1]
    await feed(dp, bot, msg(1, "Сделать отчёт", 5))
    assert "Проверьте" in tg.texts(EditMessageText)[-1]

    await feed(dp, bot, cb(2, "tw:ok", wizard_mid, 6))             # bob presses alice's button
    alert = [c for c in tg.calls if isinstance(c, AnswerCallbackQuery)][-1]
    assert alert.show_alert and "не для вас" in alert.text

    await feed(dp, bot, cb(1, "tw:ok", wizard_mid, 7))
    assert "Задача создана" in tg.texts(EditMessageText)[-1]
    async with session_factory() as s:
        task = (await s.execute(select(Task))).scalar_one()
        assert task.title == "Сделать отчёт" and task.assignee_id == world["bob"].id
        assert (await s.execute(select(TaskDraft))).scalars().all() == []
    assert any(c.chat_id == 2 and "Вам назначена задача" in c.text for c in tg.calls if isinstance(c, SendMessage))


async def test_task_as_reply_takes_text_from_message(session_factory, world):
    tg = FakeTelegram()
    bot = Bot("123456:TEST_TOKEN", session=tg)
    dp = make_dp(session_factory)
    original = {"message_id": 50, "date": int(time.time()), "text": "Надо обновить лендинг",
                "chat": {"id": GROUP, "type": "supergroup", "title": "G1"},
                "from": {"id": 2, "is_bot": False, "first_name": "Bob"}}
    await feed(dp, bot, msg(1, "/task", 10, reply_to=original))
    first = tg.texts(SendMessage)[-1]
    assert "Надо обновить лендинг" in first and "Напишите дедлайн" in first
    await feed(dp, bot, cb(1, "tw:dl:tom18", tg._mid, 11))
    edit = [c for c in tg.calls if isinstance(c, EditMessageText)][-1]
    buttons = [b for row in edit.reply_markup.inline_keyboard for b in row]
    starred = [b for b in buttons if "⭐" in b.text]  # the author of the original message is suggested
    assert len(starred) == 1 and starred[0].callback_data == f"tw:as:{world['bob'].id}"
    assert buttons[0].text == "Я"


async def test_one_line_form_still_works(session_factory, world):
    tg = FakeTelegram()
    bot = Bot("123456:TEST_TOKEN", session=tg)
    dp = make_dp(session_factory)
    await feed(dp, bot, msg(1, "/task Подготовить отчёт @bob 05.10.2030 18:00", 20))
    assert any("создана" in t for t in tg.texts(SendMessage))
