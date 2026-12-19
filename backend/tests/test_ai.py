import io
import json
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace as NS
import httpx
import pytest
from app.core.config import get_settings
from app.core.timeutils import utcnow
from app.database.models import Report, SynthesiaWatch, Task
from app.services import agent_service, ai_service, file_service, synthesia_service
from tests.conftest import FakeSender


@pytest.fixture
def anthropic_env(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setenv("AI_BUDGET_SOFT_USD", "1")
    monkeypatch.setenv("AI_BUDGET_HARD_USD", "2")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def usage(i=0, o=0, cr=0, cw=0):
    return NS(input_tokens=i, output_tokens=o, cache_read_input_tokens=cr, cache_creation_input_tokens=cw)


def test_price_per_model():
    assert ai_service.price_of("claude-sonnet-5-5", usage(1_000_000, 100_000)) == pytest.approx(3.0)
    assert ai_service.price_of("claude-haiku-5-5", usage(1_000_000, 1_000_000)) == pytest.approx(0.6)
    assert ai_service.price_of("some-new-model", usage(1_000_000)) == pytest.approx(5.0)  # unknown: priced high


async def test_budget_switches_to_fast_then_stops(session_factory, anthropic_env):
    assert await ai_service.pick_model(session_factory) == "claude-sonnet-5-5"
    assert await ai_service.pick_model(session_factory, "fast") == "claude-haiku-5-5"
    await ai_service.record(session_factory, "claude-sonnet-5-5", usage(500_000, 0))  # $1.00 -> soft limit
    assert await ai_service.pick_model(session_factory) == "claude-haiku-5-5"
    await ai_service.record(session_factory, "claude-sonnet-5-5", usage(500_000, 0))  # $2.00 -> hard limit
    with pytest.raises(ai_service.AIBudgetExhausted):
        await ai_service.pick_model(session_factory)
    sp = await ai_service.get_spend(session_factory)
    assert sp.calls == 2 and sp.usd == pytest.approx(2.0)
    # a new month starts from zero
    nxt = utcnow() + timedelta(days=32)
    assert (await ai_service.get_spend(session_factory, nxt)).usd == 0


async def test_not_configured(session_factory, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    get_settings.cache_clear()
    with pytest.raises(ai_service.AINotConfigured):
        await ai_service.pick_model(session_factory)
    assert await ai_service.simple_text(session_factory, "s", "p") is None
    get_settings.cache_clear()


def test_files_build():
    x = file_service.build("xlsx", "Отчёт: неделя?", "Неделя", ["Дата", "Кто"], [["01.12", "Алия"], ["02.12", 5]])
    assert x.filename == "Отчёт неделя.xlsx" and x.data[:2] == b"PK"
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(x.data)).active
    assert ws["A1"].value == "Дата" and ws["B3"].value == 5
    d = file_service.build("docx", "итоги", "Итоги", text="# Заголовок\n- пункт\nтекст", columns=["a"], rows=[["1"]])
    assert d.filename == "итоги.docx" and d.data[:2] == b"PK"
    c = file_service.build("csv", "t.csv", columns=["a", "b"], rows=[["1", "2"]])
    assert c.filename == "t.csv" and c.data.decode("utf-8-sig").splitlines() == ["a,b", "1,2"]
    with pytest.raises(ValueError):
        file_service.build("exe", "x")


def _resp(content, stop="end_turn"):
    return NS(content=content, stop_reason=stop, usage=usage(100, 50), model="claude-sonnet-5-5")


async def test_agent_reads_reports_and_makes_file(session_factory, session, world, monkeypatch, anthropic_env):
    g1, alice, bob, carol, g2 = world["g1"], world["alice"], world["bob"], world["carol"], world["g2"]
    today = date.today()
    session.add_all([Report(group_id=g1.id, user_id=bob.id, for_date=today, done_text="смонтировал лекцию 3",
                            plan_text="лекция 4"),
                     Report(group_id=g2.id, user_id=carol.id, for_date=today, done_text="секрет другой группы")])
    await session.commit()
    calls = []

    async def fake_create(sf, **kw):
        calls.append(kw)
        if len(calls) == 1:
            return _resp([NS(type="tool_use", id="t1", name="get_reports",
                             input={"date_from": "", "date_to": "", "person": ""})], "tool_use"), "claude-sonnet-5-5"
        if len(calls) == 2:
            data = json.loads(kw["messages"][-1]["content"][0]["content"])
            assert [r["done"] for r in data["reports"]] == ["смонтировал лекцию 3"]  # only this group's data
            return _resp([NS(type="tool_use", id="t2", name="create_file", input={
                "format": "xlsx", "filename": "отчёт", "title": "Неделя", "columns": ["Кто", "Сделал"],
                "rows": [["Bob", "смонтировал лекцию 3"]], "text": ""})], "tool_use"), "claude-sonnet-5-5"
        return _resp([NS(type="text", text="Готово: отчёт.xlsx")]), "claude-sonnet-5-5"

    monkeypatch.setattr(ai_service, "create", fake_create)
    ans = await agent_service.answer(session_factory, session, alice, g1, "Asia/Almaty", "отчёт за неделю в Excel")
    assert ans.text == "Готово: отчёт.xlsx" and [f.filename for f in ans.files] == ["отчёт.xlsx"]
    assert len(calls) == 3 and "отчёт за неделю" in calls[0]["messages"][0]["content"]


async def test_agent_tasks_filter_by_person(session_factory, session, world, anthropic_env):
    g1, alice, bob = world["g1"], world["alice"], world["bob"]
    soon = datetime.now(timezone.utc) + timedelta(days=1)
    session.add_all([Task(group_id=g1.id, creator_id=alice.id, assignee_id=bob.id, title="Лекция 5", deadline=soon),
                     Task(group_id=g1.id, creator_id=alice.id, assignee_id=alice.id, title="Обложка", status="DONE")])
    await session.commit()
    ctx = agent_service.Context(session, alice, g1, "Asia/Almaty")
    r = await ctx.get_tasks("active", "@bob", "", "")
    assert [t["title"] for t in r["tasks"]] == ["Лекция 5"]
    assert (await ctx.get_tasks("done", "", "", ""))["count"] == 1
    text, err = await ctx.run_tool("get_tasks", {"status": "all"})  # missing arguments -> error result, no crash
    assert err and "bad arguments" in text


async def test_agent_refusal(session_factory, session, world, monkeypatch, anthropic_env):
    async def fake_create(sf, **kw):
        return _resp([], "refusal"), "claude-sonnet-5-5"
    monkeypatch.setattr(ai_service, "create", fake_create)
    ans = await agent_service.answer(session_factory, session, world["alice"], world["g1"], "Asia/Almaty", "x")
    assert "Не могу" in ans.text


def test_synthesia_parse():
    v = synthesia_service.parse_video({"id": "abc", "title": "Лекция 1", "status": "complete",
                                       "createdAt": 1766100000, "duration": "0:05:12"})
    assert v.status_ru.startswith("✅") and v.duration == "0:05:12" and v.created_at.year == 2025
    assert synthesia_service.parse_video({"id": 1}).title == "Без названия"


async def test_synthesia_list_sends_key(monkeypatch):
    monkeypatch.setenv("SYNTHESIA_API_KEY", "syn-key")
    get_settings.cache_clear()
    seen = {}

    def handler(req: httpx.Request):
        seen["auth"], seen["url"] = req.headers.get("authorization"), str(req.url)
        return httpx.Response(200, json={"videos": [{"id": "v1", "title": "A", "status": "in_progress"}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
        vids = await synthesia_service.list_videos(5, client=c)
    assert seen["auth"] == "syn-key" and "limit=5" in seen["url"] and vids[0].status == "in_progress"
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(401))) as c:
        with pytest.raises(synthesia_service.SynthesiaFailed):
            await synthesia_service.list_videos(client=c)
    get_settings.cache_clear()


async def test_synthesia_finished_announced_once(session_factory, session, world, monkeypatch):
    monkeypatch.setenv("SYNTHESIA_API_KEY", "k")
    get_settings.cache_clear()
    g1 = world["g1"]
    since = datetime(2026, 12, 1, tzinfo=timezone.utc)
    session.add(SynthesiaWatch(group_id=g1.id, active=True, since=since))
    await session.commit()
    vids = [synthesia_service.parse_video(d) for d in (
        {"id": "new", "title": "Лекция 7", "status": "complete", "createdAt": int(since.timestamp()) + 60},
        {"id": "old", "title": "Старое", "status": "complete", "createdAt": int(since.timestamp()) - 60},
        {"id": "wip", "title": "Рендер", "status": "in_progress", "createdAt": int(since.timestamp()) + 60})]

    async def fake_list(limit=20, client=None):
        return vids
    monkeypatch.setattr(synthesia_service, "list_videos", fake_list)
    sender = FakeSender()
    tick = datetime(2026, 12, 19, 10, 5, tzinfo=timezone.utc)
    assert await synthesia_service.check_finished(session_factory, sender, tick) == 1
    assert "Лекция 7" in sender.sent[0][1] and sender.sent[0][0] == g1.telegram_chat_id
    assert await synthesia_service.check_finished(session_factory, sender, tick) == 0  # not twice
    assert await synthesia_service.check_finished(session_factory, sender, tick.replace(minute=6)) == 0  # off-minute
    get_settings.cache_clear()


async def test_mention_filter(monkeypatch):
    from app.bot.handlers.ai import MentionsBot, _chunks
    f = MentionsBot()
    msg = lambda text, kind="supergroup": NS(text=text, chat=NS(type=kind))  # noqa: E731
    assert await f(msg("@maksatasker_bot, отчёт за неделю")) == {"ai_request": "отчёт за неделю"}
    assert await f(msg("привет всем")) is False
    assert await f(msg("@maksatasker_bot отчёт", "private")) is False
    assert await f(msg("/task @maksatasker_bot")) is False
    parts = _chunks("a" * 3000 + "\n" + "b" * 3000)
    assert len(parts) == 2 and parts[1] == "b" * 3000
