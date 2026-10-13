"""Health: water by glasses, meals and calories, photo analysis (Gemini mocked), /water in the bot."""
import base64
import json
import httpx
import pytest
import pytest_asyncio
from aiogram import Bot
from aiogram.methods import EditMessageText, SendMessage
from fastapi import FastAPI
from sqlalchemy import select
from app.api.setup import install_api
from app.core.config import get_settings
from app.core.errors import InvalidInput
from app.database.models import AiUsage, WaterLog
from app.services import vision_service
from app.services.health_service import HealthService
from app.services.vision_service import FoodAIBusy, NotFood, parse_estimate
from tests.conftest import FakeSender
from tests.test_api import hdr
from tests.test_assistant import pmsg
from tests.test_bot_wizard_flow import FakeTelegram, cb, feed, make_dp

TZ = "Asia/Almaty"


async def test_water_goal_presets_and_glasses(session, world):
    uid = world["bob"].id
    for g, n in ((1500, 6), (2000, 8), (2500, 10)):
        st = await HealthService.set_goal(session, uid, g)
        assert round(st.water_goal_ml / st.glass_ml) == n
    with pytest.raises(InvalidInput):
        await HealthService.set_goal(session, uid, 1800)


async def test_add_and_undo_glass(session, world):
    uid = world["bob"].id
    for _ in range(3):
        await HealthService.add_glass(session, uid, TZ)
    assert await HealthService.add_glass(session, uid, TZ, -1) == 500
    for _ in range(5):
        await HealthService.add_glass(session, uid, TZ, -1)  # extra undo at zero is harmless
    assert (await session.execute(select(WaterLog))).scalars().all() == []


async def test_meals_total_and_validation(session, world):
    uid = world["bob"].id
    await HealthService.add_meal(session, uid, TZ, "Борщ", 320)
    await HealthService.add_meal(session, uid, TZ, "Чай", 30)
    hist = await HealthService.kcal_history(session, uid, TZ)
    assert hist[-1][1] == 350 and len(hist) == 7
    with pytest.raises(InvalidInput):
        await HealthService.add_meal(session, uid, TZ, "x", 0)


def test_parse_estimate():
    e = parse_estimate(json.dumps({"is_food": True, "dish": " Плов  с мясом ", "kcal": 640, "protein_g": 25,
                                   "fat_g": 30, "carbs_g": 70}))
    assert (e.title, e.kcal, e.protein, e.fat, e.carbs) == ("Плов с мясом", 640, 25, 30, 70)
    with pytest.raises(NotFood):
        parse_estimate(json.dumps({"is_food": False, "dish": "", "kcal": 0}))
    with pytest.raises(vision_service.FoodAIFailed):
        parse_estimate("не json")


async def test_analyze_food_sends_key_in_header_only(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secret-key")
    get_settings.cache_clear()
    seen = {}

    def handler(request: httpx.Request):
        seen["url"], seen["key"] = str(request.url), request.headers.get("x-goog-api-key")
        body = {"candidates": [{"content": {"parts": [{"text": json.dumps(
            {"is_food": True, "dish": "Омлет", "kcal": 280})}]}}]}
        return httpx.Response(200, json=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
        est = await vision_service.analyze_food(b"x" * 10, client=c)
    assert est.kcal == 280 and seen["key"] == "secret-key" and "secret-key" not in seen["url"]
    get_settings.cache_clear()


async def test_analyze_food_rate_limit(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    get_settings.cache_clear()
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(429))) as c:
        with pytest.raises(FoodAIBusy):
            await vision_service.analyze_food(b"x", client=c)
    get_settings.cache_clear()


async def test_daily_quota(session, world, monkeypatch):
    monkeypatch.setenv("FOOD_AI_DAILY_LIMIT", "2")
    get_settings.cache_clear()
    uid = world["bob"].id
    await vision_service.take_quota(session, uid, TZ)
    await vision_service.take_quota(session, uid, TZ)
    with pytest.raises(FoodAIBusy):
        await vision_service.take_quota(session, uid, TZ)
    await vision_service.refund_quota(session, uid, TZ)
    await vision_service.take_quota(session, uid, TZ)  # a refunded failure frees a slot
    assert (await session.execute(select(AiUsage))).scalar_one().n == 2
    get_settings.cache_clear()


@pytest_asyncio.fixture
async def client(session_factory, world):
    app = FastAPI()
    app.state.session_factory, app.state.sender, app.state.settings = session_factory, FakeSender(), get_settings()
    install_api(app)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                                 base_url="http://t") as c:
        yield c, world


async def test_health_api_flow(client):
    c, _ = client
    h = (await c.get("/api/v1/health", headers=hdr(2))).json()
    assert (h["glasses_goal"], h["glasses_done"], h["ai_enabled"]) == (8, 0, False)
    h = (await c.post("/api/v1/health/water", json={"delta": 1}, headers=hdr(2))).json()
    assert h["glasses_done"] == 1 and h["water_ml"] == 250
    h = (await c.patch("/api/v1/health/settings", json={"water_goal_ml": 2500}, headers=hdr(2))).json()
    assert h["glasses_goal"] == 10
    assert (await c.patch("/api/v1/health/settings", json={"water_goal_ml": 1234}, headers=hdr(2))).status_code == 400
    h = (await c.post("/api/v1/health/meals", json={"title": "Плов", "kcal": 640}, headers=hdr(2))).json()
    mid = h["meals"][0]["id"]
    assert h["kcal_today"] == 640
    h = (await c.patch(f"/api/v1/health/meals/{mid}", json={"kcal": 500}, headers=hdr(2))).json()
    assert h["kcal_today"] == 500
    # another user cannot touch it
    assert (await c.delete(f"/api/v1/health/meals/{mid}", headers=hdr(1))).status_code == 404
    assert (await c.patch(f"/api/v1/health/meals/{mid}", json={"kcal": 1}, headers=hdr(1))).status_code == 404
    h = (await c.delete(f"/api/v1/health/meals/{mid}", headers=hdr(2))).json()
    assert h["meals"] == []


async def test_photo_api_uses_ai_and_counts_quota(client, monkeypatch):
    c, _ = client
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    get_settings.cache_clear()

    async def fake(image, mime="image/jpeg", hint="", client=None):
        return vision_service.FoodEstimate("Суп", 210, 9, 7, 25)
    monkeypatch.setattr(vision_service, "analyze_food", fake)
    body = {"image_b64": base64.b64encode(b"x" * 200).decode(), "mime": "image/jpeg"}
    h = (await c.post("/api/v1/health/meals/photo", json=body, headers=hdr(2))).json()
    assert h["meals"][0]["title"] == "Суп" and h["meals"][0]["source"] == "PHOTO" and h["ai_enabled"]
    get_settings.cache_clear()


async def test_photo_api_without_key(client):
    c, _ = client
    body = {"image_b64": base64.b64encode(b"x" * 200).decode()}
    r = await c.post("/api/v1/health/meals/photo", json=body, headers=hdr(2))
    assert r.status_code == 400 and "не подключено" in r.json()["detail"]


async def test_water_command_and_buttons(session_factory, world):
    tg = FakeTelegram()
    bot, dp = Bot("123456:TEST_TOKEN", session=tg), make_dp(session_factory)
    await feed(dp, bot, pmsg(2, "/water", 1))
    first = [c for c in tg.calls if isinstance(c, SendMessage)][-1]
    assert "0 из 8" in first.text
    for i in range(3):
        await feed(dp, bot, {"update_id": 10 + i, "callback_query": {
            "id": str(i), "chat_instance": "x", "data": "wt:+", "from": {"id": 2, "is_bot": False, "first_name": "B"},
            "message": {"message_id": 501, "date": 1, "text": "w", "chat": {"id": 2, "type": "private"}}}})
    edit = [c for c in tg.calls if isinstance(c, EditMessageText)][-1]
    assert "3 из 8" in edit.text
    await feed(dp, bot, {"update_id": 50, "callback_query": {
        "id": "g", "chat_instance": "x", "data": "wt:g:1500", "from": {"id": 2, "is_bot": False, "first_name": "B"},
        "message": {"message_id": 501, "date": 1, "text": "w", "chat": {"id": 2, "type": "private"}}}})
    assert "3 из 6" in [c for c in tg.calls if isinstance(c, EditMessageText)][-1].text
