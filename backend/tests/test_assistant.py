"""Personal assistant: plain-text reminders, recurring reminders, lists, day plan, focus timer."""
import time as _time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import httpx
import pytest
import pytest_asyncio
from aiogram import Bot
from aiogram.methods import EditMessageText, SendMessage
from fastapi import FastAPI
from sqlalchemy import select
from app.api.setup import install_api
from app.core.config import get_settings
from app.core.errors import NotFound
from app.core.nlp import find_deadline, find_repeat, next_occurrence, parse_reminder_phrase
from app.database.models import FocusSession, PersonalItem, PersonalList, Reminder
from app.services.focus_service import FocusService, advance_focus, parse_focus_args
from app.services.personal_service import PersonalService
from app.services.plan_service import accept_plan, build_plan, save_plan
from app.services.reminder_service import ReminderService, deliver_due_reminders
from app.services.digest_service import send_due_digests
from app.services.task_service import TaskService
from tests.conftest import FakeSender
from tests.test_api import hdr
from tests.test_bot_wizard_flow import FakeTelegram, feed, make_dp, msg

TZ = ZoneInfo("Asia/Almaty")
NOW = datetime(2026, 10, 8, 15, 52, tzinfo=TZ).astimezone(timezone.utc)  # Thursday


def local(y, mo, d, h, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=TZ).astimezone(timezone.utc)


# ---------------------------------------------------------------------------------------------- parsing

@pytest.mark.parametrize("text,title,at,repeat", [
    ("напомни завтра в 10 позвонить маме", "Позвонить маме", local(2026, 10, 9, 10), "NONE"),
    ("Напомни мне через 20 минут выключить духовку", "Выключить духовку", NOW + timedelta(minutes=20), "NONE"),
    ("напомни что надо оплатить интернет в пятницу", "Надо оплатить интернет", local(2026, 10, 9, 18), "NONE"),
    ("напомни в 3 забрать посылку", "Забрать посылку", local(2026, 10, 9, 15), "NONE"),
    ("напомни завтра вечером позвонить Ере", "Позвонить Ере", local(2026, 10, 9, 19), "NONE"),
    ("напомни каждый понедельник в 10:00 отправить отчёт", "Отправить отчёт", local(2026, 10, 12, 10), "WEEKLY"),
    ("напомни 1-го числа оплатить сервисы", "Оплатить сервисы", local(2026, 11, 1, 10), "MONTHLY"),
    ("напомни по будням в 9 зарядка", "Зарядка", local(2026, 10, 9, 9), "WEEKDAYS"),
    ("напомни каждое утро пить воду", "Пить воду", local(2026, 10, 9, 9), "DAILY"),
    ("напомни каждый год 5 мая день рождения Алекса", "День рождения Алекса", local(2027, 5, 5, 10), "YEARLY"),
    ("напомни ежемесячно 15 числа платёж", "Платёж", local(2026, 10, 15, 10), "MONTHLY"),
])
def test_reminder_phrases(text, title, at, repeat):
    ph = parse_reminder_phrase(text, "Asia/Almaty", NOW)
    assert (ph.text, ph.at, ph.repeat) == (title, at, repeat)


def test_phrase_without_time_and_bare_hour_rules():
    assert parse_reminder_phrase("напомни купить хлеб", "Asia/Almaty", NOW).at is None
    assert find_deadline("в 2 этапа", "Asia/Almaty", NOW) is None              # no day named: not a time
    assert find_deadline("завтра в 10", "Asia/Almaty", NOW).at == local(2026, 10, 9, 10)  # day named: bare hour ok


def test_next_occurrence_rules():
    assert next_occurrence("WEEKDAYS", local(2026, 10, 9, 9), "Asia/Almaty") == local(2026, 10, 12, 9)  # Fri -> Mon
    assert next_occurrence("MONTHLY", local(2026, 1, 31, 10), "Asia/Almaty", 31) == local(2026, 2, 28, 10)
    assert next_occurrence("MONTHLY", local(2026, 2, 28, 10), "Asia/Almaty", 31) == local(2026, 3, 31, 10)
    assert next_occurrence("YEARLY", local(2026, 5, 5, 10), "Asia/Almaty", 5) == local(2027, 5, 5, 10)
    assert find_repeat("каждый день", "Asia/Almaty", NOW).at == local(2026, 10, 9, 10)  # 10:00 already passed today


def test_focus_args():
    assert parse_focus_args("") == (25, None)
    assert parse_focus_args("50 отчёт") == (50, "отчёт")
    assert parse_focus_args("отчёт") == (25, "отчёт")
    with pytest.raises(Exception):
        parse_focus_args("500")


# ---------------------------------------------------------------------------------------- recurring

async def test_recurring_reminder_rolls_forward(session_factory, session, world):
    first = local(2026, 10, 12, 10)  # Monday
    r = await ReminderService.create_direct(session, world["bob"].id, "Отчёт", first, "H1", now=NOW,
                                            repeat="WEEKLY", tz="Asia/Almaty")
    await session.commit()
    sender = FakeSender()
    assert await deliver_due_reminders(session_factory, sender, first - timedelta(hours=1), "Asia/Almaty") == 1
    async with session_factory() as s:
        r = await s.get(Reminder, r.id)
        assert r.status == "PENDING" and r.occurrences == 1
        assert r.event_at == local(2026, 10, 19, 10) and r.remind_at == local(2026, 10, 19, 9)
    assert "🔁 каждый понедельник в 10:00" in sender.sent[0][1]
    assert "recur=RRULE" in sender.buttons[0][0][1]


async def test_recurring_with_lead_skips_to_next_possible(session, world):
    # "every day at 16:00, one day before" created at 15:52 -> first reminder is today 16:00 for tomorrow
    r = await ReminderService.create_direct(session, world["bob"].id, "Вода", local(2026, 10, 8, 16), "D1",
                                            now=NOW, repeat="DAILY", tz="Asia/Almaty")
    assert r.remind_at > NOW and r.event_at - r.remind_at == timedelta(days=1)


# -------------------------------------------------------------------------------------- personal lists

async def test_lists_inbox_and_isolation(session, world):
    inbox = await PersonalService.inbox(session, world["alice"].id)
    assert inbox.kind == "INBOX" and (await PersonalService.inbox(session, world["alice"].id)).id == inbox.id
    shop, created = await PersonalService.get_or_create(session, world["alice"].id, "покупки")
    assert created and shop.emoji == "🛒" and shop.title == "Покупки"
    again, created = await PersonalService.get_or_create(session, world["alice"].id, "ПОКУПКИ")
    assert again.id == shop.id and not created
    a, b = await PersonalService.add(session, shop, ["молоко", "хлеб"])
    PersonalService.set_done(a, True)
    await session.flush()
    assert [i.title for i in await PersonalService.items(session, shop.id)] == ["хлеб", "молоко"]  # done sinks
    assert await PersonalService.clear_done(session, shop) == 1
    with pytest.raises(NotFound):
        await PersonalService.get_item(session, b.id, world["bob"].id)
    with pytest.raises(NotFound):
        await PersonalService.get_list(session, shop.id, world["bob"].id)


# -------------------------------------------------------------------------------------------- plan

async def test_plan_orders_by_deadline_and_avoids_fixed_points(session, world):
    morning = local(2026, 10, 8, 9)
    await TaskService.create_task(session, world["g1"].id, world["alice"], world["bob"].id, "Поздняя",
                                  local(2026, 10, 8, 18), now=morning - timedelta(days=1))
    await TaskService.create_task(session, world["g1"].id, world["alice"], world["bob"].id, "Срочная",
                                  local(2026, 10, 8, 12), now=morning - timedelta(days=1), priority="HIGH")
    await ReminderService.create_direct(session, world["bob"].id, "Созвон", local(2026, 10, 8, 9, 30), "AT",
                                        now=morning - timedelta(hours=1))
    inbox = await PersonalService.inbox(session, world["bob"].id)
    await PersonalService.add(session, inbox, ["Купить подарок"], local(2026, 10, 8, 20))
    await session.commit()
    plan = await build_plan(session, world["bob"].id, "Asia/Almaty", morning)
    titles = [b.title for b in plan.blocks]
    assert titles.index("Срочная") < titles.index("Поздняя") < titles.index("Купить подарок")
    call = next(b for b in plan.blocks if b.kind == "reminder")
    for b in plan.blocks:
        if b is not call:
            assert b.end_dt <= call.start_dt or b.start_dt >= call.end_dt  # nothing overlaps the call
    assert not any(b.late for b in plan.blocks)

    await save_plan(session, world["bob"].id, plan, "Asia/Almaty", morning)
    assert await accept_plan(session, world["bob"].id, "Asia/Almaty", morning) == 3
    assert await accept_plan(session, world["bob"].id, "Asia/Almaty", morning) == 3  # replaces, not duplicates
    plan_rems = (await session.execute(select(Reminder).where(Reminder.lead == "PLAN",
                                                              Reminder.status == "PENDING"))).scalars().all()
    assert len(plan_rems) == 3


async def test_plan_late_evening(session, world):
    plan = await build_plan(session, world["bob"].id, "Asia/Almaty", local(2026, 10, 8, 21, 50))
    assert plan.blocks == [] and "почти закончился" in plan.note


# ------------------------------------------------------------------------------------------- focus

async def test_focus_round_break_and_question(session_factory, session, world):
    f = await FocusService.start(session, world["bob"].id, 2, 25, "Отчёт", now=NOW)
    await session.commit()
    sender = FakeSender()
    assert await advance_focus(session_factory, sender, NOW + timedelta(minutes=24), "Asia/Almaty") == 0
    assert await advance_focus(session_factory, sender, NOW + timedelta(minutes=25), "Asia/Almaty") == 1
    assert "Раунд 1 готов" in sender.sent[-1][1] and "25 мин" in sender.sent[-1][1]
    assert await advance_focus(session_factory, sender, NOW + timedelta(minutes=30), "Asia/Almaty") == 1
    assert "Перерыв окончен" in sender.sent[-1][1]
    async with session_factory() as s:
        f = await s.get(FocusSession, f.id)
        assert f.status == "WAITING" and f.focused_seconds == 25 * 60
        nxt = await FocusService.start(s, world["bob"].id, 2, 25, None, now=NOW + timedelta(minutes=31))
        assert nxt.round == 2 and nxt.label == "Отчёт"
        stopped = await FocusService.stop(s, world["bob"].id, now=NOW + timedelta(minutes=41))
        assert stopped.focused_seconds == 10 * 60
        day = (local(2026, 10, 8, 0), local(2026, 10, 9, 0))
        assert await FocusService.seconds_between(s, world["bob"].id, *day) == 35 * 60


# ------------------------------------------------------------------------------------------- digest

async def test_morning_digest_lists_personal_items(session_factory, session, world):
    inbox = await PersonalService.inbox(session, world["carol"].id)
    await PersonalService.add(session, inbox, ["Сдать справку"], local(2026, 10, 9, 11))
    await session.commit()
    sender = FakeSender()
    await send_due_digests(session_factory, sender, local(2026, 10, 9, 7, 5))
    personal = [t for chat, t, _ in sender.sent if chat == 3]
    assert personal and "📥 <b>Личные дела</b>" in personal[0] and "11:00 Сдать справку" in personal[0]


# -------------------------------------------------------------------------------------------- bot

def pmsg(uid, text, update_id, reply_to=None, forward=False):
    m = {"message_id": update_id, "date": int(_time.time()), "text": text,
         "chat": {"id": uid, "type": "private", "first_name": f"U{uid}"},
         "from": {"id": uid, "is_bot": False, "first_name": f"U{uid}"}}
    if text.startswith("/"):
        m["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
    if reply_to:
        m["reply_to_message"] = reply_to
    if forward:
        m["forward_origin"] = {"type": "hidden_user", "sender_user_name": "Кто-то", "date": int(_time.time())}
    return {"update_id": update_id, "message": m}


def pcb(uid, data, message_id, update_id, reply_to_text=None):
    message = {"message_id": message_id, "date": int(_time.time()), "text": "bot",
               "chat": {"id": uid, "type": "private", "first_name": f"U{uid}"},
               "from": {"id": 999, "is_bot": True, "first_name": "Bot"}}
    if reply_to_text:
        message["reply_to_message"] = {"message_id": message_id - 1, "date": int(_time.time()), "text": reply_to_text,
                                       "chat": {"id": uid, "type": "private", "first_name": f"U{uid}"},
                                       "from": {"id": uid, "is_bot": False, "first_name": f"U{uid}"}}
    return {"update_id": update_id, "callback_query": {
        "id": str(update_id), "chat_instance": "x", "data": data,
        "from": {"id": uid, "is_bot": False, "first_name": f"U{uid}"}, "message": message}}


def _buttons(call):
    return [b for row in (call.reply_markup.inline_keyboard if call.reply_markup else []) for b in row]


@pytest_asyncio.fixture
async def bot_env(session_factory, world):
    tg = FakeTelegram()
    return tg, Bot("123456:TEST_TOKEN", session=tg), make_dp(session_factory)


async def test_plain_text_reminder_in_private(session_factory, bot_env):
    tg, bot, dp = bot_env
    await feed(dp, bot, pmsg(2, "напомни завтра в 10 позвонить маме", 1))
    reply = [c for c in tg.calls if isinstance(c, SendMessage)][-1]
    assert "Напомню" in reply.text and "Позвонить маме" in reply.text
    async with session_factory() as s:
        r = (await s.execute(select(Reminder))).scalar_one()
    tomorrow = (datetime.now(TZ) + timedelta(days=1)).date()
    assert r.text == "Позвонить маме" and r.event_at == datetime.combine(tomorrow, datetime.min.time().replace(hour=10),
                                                                          TZ).astimezone(timezone.utc)
    cancel = next(b for b in _buttons(reply) if b.callback_data and b.callback_data.startswith("rq:x:"))
    await feed(dp, bot, pcb(3, cancel.callback_data, tg._mid, 2))  # another user cannot cancel it
    async with session_factory() as s:
        assert (await s.get(Reminder, r.id)).status == "PENDING"
    await feed(dp, bot, pcb(2, cancel.callback_data, tg._mid, 3))
    async with session_factory() as s:
        assert (await s.get(Reminder, r.id)).status == "CANCELLED"


async def test_reminder_phrase_without_time_asks_when(bot_env):
    tg, bot, dp = bot_env
    await feed(dp, bot, pmsg(2, "напомни купить хлеб", 1))
    assert "Когда?" in tg.texts(SendMessage)[-1] and "Купить хлеб" in tg.texts(SendMessage)[-1]
    await feed(dp, bot, pmsg(2, "завтра в 9 утра", 2))
    assert "Когда прислать" in tg.texts(EditMessageText)[-1]


async def test_plain_text_offers_choices_and_adds_to_inbox(session_factory, bot_env):
    tg, bot, dp = bot_env
    await feed(dp, bot, pmsg(2, "Сдать справку в деканат завтра в 11", 1, forward=True))
    q = [c for c in tg.calls if isinstance(c, SendMessage)][-1]
    assert q.text == "Что сделать с этим?"
    datas = [b.callback_data for b in _buttons(q)]
    assert "as:r" in datas and "as:i" in datas
    await feed(dp, bot, pcb(2, "as:i", tg._mid, 2, reply_to_text="Сдать справку в деканат завтра в 11"))
    async with session_factory() as s:
        item = (await s.execute(select(PersonalItem))).scalar_one()
    assert item.title == "Сдать справку в деканат" and item.due_at is not None
    assert "Входящие" in tg.texts(EditMessageText)[-1]


async def test_list_reply_adds_items_and_tap_toggles(session_factory, bot_env):
    tg, bot, dp = bot_env
    await feed(dp, bot, pmsg(2, "/list покупки", 1))
    list_mid = tg._mid
    assert "🛒 Покупки" in tg.texts(SendMessage)[-1]
    bot_msg = {"message_id": list_mid, "date": int(_time.time()), "text": "list",
               "chat": {"id": 2, "type": "private", "first_name": "U2"},
               "from": {"id": 999, "is_bot": True, "first_name": "Bot"}}
    await feed(dp, bot, pmsg(2, "молоко\nхлеб\n- яйца", 2, reply_to=bot_msg))
    async with session_factory() as s:
        items = (await s.execute(select(PersonalItem).order_by(PersonalItem.position))).scalars().all()
    assert [i.title for i in items] == ["молоко", "хлеб", "яйца"]
    edit = [c for c in tg.calls if isinstance(c, EditMessageText)][-1]
    assert edit.message_id == list_mid and "0/3" in edit.text
    await feed(dp, bot, pcb(2, f"pl:t:{items[0].id}", list_mid, 3))
    async with session_factory() as s:
        assert (await s.get(PersonalItem, items[0].id)).done is True
    assert "1/3" in tg.texts(EditMessageText)[-1]


async def test_plan_and_focus_commands(session_factory, bot_env):
    tg, bot, dp = bot_env
    await feed(dp, bot, pmsg(2, "/add подготовить слайды", 1))
    await feed(dp, bot, pmsg(2, "/plan", 2))
    assert "План на" in tg.texts(SendMessage)[-1]
    await feed(dp, bot, pmsg(2, "/focus 30 слайды", 3))
    assert "Фокус 30 мин" in tg.texts(SendMessage)[-1] and "слайды" in tg.texts(SendMessage)[-1]
    await feed(dp, bot, pcb(2, "fc:stop", tg._mid, 4))
    assert "Фокус завершён" in tg.texts(EditMessageText)[-1]
    async with session_factory() as s:
        assert (await s.execute(select(FocusSession))).scalar_one().status == "DONE"


async def test_group_messages_do_not_trigger_assistant(session_factory, bot_env):
    tg, bot, dp = bot_env
    await feed(dp, bot, msg(1, "напомни завтра в 10 позвонить маме", 1))
    await feed(dp, bot, msg(1, "/plan", 2))
    async with session_factory() as s:
        assert (await s.execute(select(Reminder))).scalars().all() == []
    assert "личная функция" in tg.texts(SendMessage)[-1]


# -------------------------------------------------------------------------------------------- API

@pytest_asyncio.fixture
async def client(session_factory, world):
    app = FastAPI()
    app.state.session_factory, app.state.sender, app.state.settings = session_factory, FakeSender(), get_settings()
    install_api(app)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                                 base_url="http://t") as c:
        yield c, world


async def test_personal_api(client):
    c, w = client
    lists = (await c.get("/api/v1/personal/lists", headers=hdr(1))).json()
    assert [l["kind"] for l in lists] == ["INBOX"]
    inbox = lists[0]["id"]
    r = await c.post("/api/v1/personal/lists", json={"title": "Поездка"}, headers=hdr(1))
    trip = r.json()["id"]
    item = (await c.post(f"/api/v1/personal/lists/{trip}/items", json={"title": "Паспорт"}, headers=hdr(1))).json()
    assert (await c.patch(f"/api/v1/personal/items/{item['id']}", json={"done": True}, headers=hdr(1))).json()["done"]
    assert (await c.patch(f"/api/v1/personal/items/{item['id']}", json={"done": False}, headers=hdr(2))).status_code == 404
    assert (await c.post(f"/api/v1/personal/lists/{trip}/items", json={"title": "x"}, headers=hdr(2))).status_code == 404
    assert (await c.delete(f"/api/v1/personal/lists/{inbox}", headers=hdr(1))).status_code == 400
    assert (await c.delete(f"/api/v1/personal/lists/{trip}", headers=hdr(1))).status_code == 204
    assert (await c.get("/api/v1/personal/lists", headers=hdr(2))).json()[0]["items"] == []  # bob sees only his own

    plan = (await c.get("/api/v1/personal/plan", headers=hdr(1))).json()
    assert "blocks" in plan
    f = (await c.post("/api/v1/personal/focus/start", json={"minutes": 25, "label": "Код"}, headers=hdr(1))).json()
    assert f["active"] and f["status"] == "RUNNING"
    assert (await c.post("/api/v1/personal/focus/stop", headers=hdr(1))).json()["active"] is False


async def test_reminders_api_repeat(client):
    c, _ = client
    ev = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    r = await c.post("/api/v1/reminders", json={"text": "Зарядка", "event_at": ev, "repeat": "WEEKDAYS"},
                     headers=hdr(1))
    assert r.status_code == 201 and r.json()["repeat"] == "WEEKDAYS" and r.json()["repeat_label"].startswith("по будням")


async def test_weekdays_never_start_on_weekend(session, world):
    sat = local(2026, 10, 10, 9)
    r = await ReminderService.create_direct(session, world["bob"].id, "Зарядка", sat, "AT", now=NOW,
                                            repeat="WEEKDAYS", tz="Asia/Almaty")
    assert r.event_at == local(2026, 10, 12, 9)
