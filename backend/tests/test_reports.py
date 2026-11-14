from datetime import datetime, timezone
from aiogram import Bot
from aiogram.methods import DeleteMessage, EditMessageText, SendMessage
from sqlalchemy import select
from app.database.models import Report, ReportSession, ReportSubscriber
from app.services import report_service as rs
from app.services.digest_service import build_group_morning
from tests.conftest import FakeSender
from tests.test_bot_wizard_flow import FakeTelegram, cb, feed, make_dp, msg


def bot_of(tg):
    return Bot("123456:TEST_TOKEN", session=tg)


async def test_report_dialog_and_parallel_users(session_factory, world):
    tg = FakeTelegram()
    bot, dp = bot_of(tg), make_dp(session_factory)
    await feed(dp, bot, msg(1, "/report", 1))
    await feed(dp, bot, msg(2, "/report", 2))                 # bob starts while alice is mid-dialog
    await feed(dp, bot, msg(2, "Сделал отчёт Б", 3))
    await feed(dp, bot, msg(1, "Сделала А", 4))
    await feed(dp, bot, msg(1, "Завтра А", 5))
    await feed(dp, bot, msg(2, "Завтра Б", 6))
    async with session_factory() as s:
        reps = {r.user_id: r for r in (await s.execute(select(Report))).scalars()}
        subs = (await s.execute(select(ReportSubscriber))).scalars().all()
        left = (await s.execute(select(ReportSession))).scalars().all()
    a, b = reps[world["alice"].id], reps[world["bob"].id]
    assert (a.done_text, a.plan_text) == ("Сделала А", "Завтра А")
    assert (b.done_text, b.plan_text) == ("Сделал отчёт Б", "Завтра Б")
    assert len(subs) == 2 and not left
    posted = tg.texts(SendMessage)
    assert any("Сделала А" in t and "Завтра А" in t for t in posted)
    assert any(isinstance(c, DeleteMessage) for c in tg.calls)


async def test_plain_text_without_dialog_ignored(session_factory, world):
    tg = FakeTelegram()
    await feed(make_dp(session_factory), bot_of(tg), msg(1, "просто текст", 1))
    async with session_factory() as s:
        assert not (await s.execute(select(Report))).scalars().all()


async def test_reports_table_pages(session_factory, world, session):
    from datetime import date, timedelta
    for i in range(7):
        await rs.save_report(session, world["g1"].id, world["alice"].id, date(2026, 11, 1) + timedelta(days=i),
                             f"сделано {i}", f"план {i}")
    await session.commit()
    tg = FakeTelegram()
    bot, dp = bot_of(tg), make_dp(session_factory)
    await feed(dp, bot, msg(1, "/reports me", 1))
    first = tg.texts(SendMessage)[-1]
    assert "стр. 1/2" in first and "сделано 6" in first and "сделано 1" not in first
    await feed(dp, bot, cb(2, f"rp:1:{world['alice'].id.hex}", 501, 2))
    assert "стр. 2/2" in tg.texts(EditMessageText)[-1]


async def test_reminders_only_missing_and_once(session_factory, world, session):
    await rs.subscribe(session, world["g1"].id, world["alice"].id)
    await rs.subscribe(session, world["g1"].id, world["bob"].id)
    await rs.save_report(session, world["g1"].id, world["alice"].id, rs.local_report_date(
        datetime(2026, 11, 11, 15, 5, tzinfo=timezone.utc), "Asia/Almaty"), "x", "y")
    await session.commit()
    sender = FakeSender()
    now = datetime(2026, 11, 11, 16, 5, tzinfo=timezone.utc)   # 21:05 Almaty, Wednesday
    assert await rs.send_report_reminders(session_factory, sender, now) == 1
    assert "@bob" in sender.sent[0][1] and "@alice" not in sender.sent[0][1]
    assert await rs.send_report_reminders(session_factory, sender, now) == 0   # same slot is not repeated
    sat = datetime(2026, 11, 14, 16, 5, tzinfo=timezone.utc)
    assert await rs.send_report_reminders(session_factory, FakeSender(), sat) == 0   # weekends are quiet


async def test_morning_digest_lists_plans_not_tasks(session_factory, world, session):
    from datetime import date
    await rs.save_report(session, world["g1"].id, world["alice"].id, date(2026, 11, 10), "a", "Сделать API")
    await session.commit()
    plans = await rs.morning_plans(session, world["g1"].id, date(2026, 11, 11))
    text = build_group_morning(world["g1"], [], [], {}, date(2026, 11, 11), plans)
    assert "Что планировали" in text and "Сделать API" in text


async def test_weekly_summary_fallback_without_ai(session_factory, world, session):
    from datetime import date
    await rs.save_report(session, world["g1"].id, world["alice"].id, date(2026, 11, 9), "Запустил бота", "дальше")
    await session.commit()
    sender = FakeSender()
    fri = datetime(2026, 11, 13, 17, 5, tzinfo=timezone.utc)   # 22:05 Almaty
    assert await rs.send_weekly_reports(session_factory, sender, fri) == 1
    assert "Запустил бота" in sender.sent[0][1]
    assert await rs.send_weekly_reports(session_factory, sender, fri) == 0


async def test_sheet_push(monkeypatch):
    import httpx
    from datetime import date
    from app.core.config import get_settings
    from app.services import sheets_service
    s = get_settings()
    monkeypatch.setattr(s, "sheets_webhook_url", "https://script.example/exec")
    monkeypatch.setattr(s, "sheets_webhook_token", "t0k")
    seen = []

    def handler(req):
        seen.append(req.content.decode())
        return httpx.Response(200, text="ok")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
        assert await sheets_service.push_report(date(2026, 11, 12), "@bob", "Сделал X", c)
    assert "12.11.2026" in seen[0] and "Сделал X" in seen[0]
    monkeypatch.setattr(s, "sheets_webhook_url", "")
    assert not await sheets_service.push_report(date(2026, 11, 12), "@bob", "Y")


async def test_done_rows_oldest_first(session_factory, world, session):
    from datetime import date
    await rs.save_report(session, world["g1"].id, world["alice"].id, date(2026, 11, 10), "позже", "p")
    await rs.save_report(session, world["g1"].id, world["bob"].id, date(2026, 11, 9), "раньше", "p")
    await rs.save_report(session, world["g1"].id, world["bob"].id, date(2026, 11, 11), None, None, "SKIP")
    await session.commit()
    rows = await rs.done_rows(session, world["g1"].id, 60)
    assert [r[2] for r in rows] == ["раньше", "позже"] and await rs.count_done(session, world["g1"].id) == 2
