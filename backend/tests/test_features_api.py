from datetime import datetime, timedelta, timezone
import httpx
import pytest_asyncio
from fastapi import FastAPI
from app.api.setup import install_api
from app.core.config import get_settings
from app.database.models import RecurringTask
from tests.conftest import FakeSender
from tests.test_api import hdr

FUTURE = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()


@pytest_asyncio.fixture
async def c(session_factory, world):
    app = FastAPI()
    app.state.session_factory, app.state.sender, app.state.settings = session_factory, FakeSender(), get_settings()
    install_api(app)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                                 base_url="http://t") as client:
        yield client, world


async def mk(client, w, assignee="bob"):
    r = await client.post(f"/api/v1/groups/{w['g1'].id}/tasks", headers=hdr(1),
                          json={"title": "T", "assignee_id": str(w[assignee].id), "deadline": FUTURE})
    return r.json()["id"]


async def test_subtasks_crud_counts_and_permissions(c):
    client, w = c
    tid = await mk(client, w)
    r = await client.post(f"/api/v1/tasks/{tid}/subtasks", json={"title": "Слайды"}, headers=hdr(2))
    assert r.status_code == 201
    sid = r.json()["id"]
    await client.post(f"/api/v1/tasks/{tid}/subtasks", json={"title": "Текст"}, headers=hdr(1))
    r = await client.patch(f"/api/v1/tasks/{tid}/subtasks/{sid}", json={"done": True}, headers=hdr(2))
    assert r.json()["done"] is True
    lst = (await client.get(f"/api/v1/groups/{w['g1'].id}/tasks", headers=hdr(1))).json()
    row = [t for t in lst if t["id"] == tid][0]
    assert row["subtasks_total"] == 2 and row["subtasks_done"] == 1
    for method, url, kw in [("get", f"/api/v1/tasks/{tid}/subtasks", {}),
                            ("post", f"/api/v1/tasks/{tid}/subtasks", {"json": {"title": "x"}}),
                            ("delete", f"/api/v1/tasks/{tid}/subtasks/{sid}", {})]:
        assert (await getattr(client, method)(url, headers=hdr(3), **kw)).status_code == 404  # other group (IDOR)
    tid2 = await mk(client, w, assignee="alice")
    assert (await client.post(f"/api/v1/tasks/{tid2}/subtasks", json={"title": "x"}, headers=hdr(2))).status_code == 403
    assert (await client.delete(f"/api/v1/tasks/{tid}/subtasks/{sid}", headers=hdr(2))).status_code == 204
    await client.post(f"/api/v1/tasks/{tid}/complete", headers=hdr(2))
    assert (await client.post(f"/api/v1/tasks/{tid}/subtasks", json={"title": "x"}, headers=hdr(1))).status_code == 409


async def test_analytics(c):
    client, w = c
    await mk(client, w)
    await mk(client, w)
    tid = await mk(client, w, assignee="alice")
    await client.post(f"/api/v1/tasks/{tid}/complete", headers=hdr(1))
    r = await client.get(f"/api/v1/groups/{w['g1'].id}/analytics?days=30", headers=hdr(1))
    data = r.json()
    assert r.status_code == 200 and data["summary"]["done"] == 1 and data["summary"]["created"] == 3
    bob = [m for m in data["members"] if m["user"]["id"] == str(w["bob"].id)][0]
    assert bob["active"] == 2 and bob["overloaded"] is False
    assert data["summary"]["on_time_pct"] == 100
    assert (await client.get(f"/api/v1/groups/{w['g1'].id}/analytics", headers=hdr(3))).status_code == 404


async def test_recurring_list_and_stop(c, session):
    client, w = c
    r = RecurringTask(group_id=w["g1"].id, creator_id=w["alice"].id, assignee_id=w["bob"].id, title="Отчёт",
                      priority="MEDIUM", frequency="WEEKLY", lead_hours=24, active=True,
                      next_deadline_at=datetime.now(timezone.utc) + timedelta(days=3))
    session.add(r)
    await session.commit()
    url = f"/api/v1/groups/{w['g1'].id}/recurring"
    as_bob = (await client.get(url, headers=hdr(2))).json()
    assert as_bob[0]["title"] == "Отчёт" and as_bob[0]["can_stop"] is False
    assert (await client.get(url, headers=hdr(1))).json()[0]["can_stop"] is True
    assert (await client.delete(f"{url}/{r.id}", headers=hdr(2))).status_code == 403
    assert (await client.delete(f"/api/v1/groups/{w['g2'].id}/recurring/{r.id}", headers=hdr(3))).status_code == 404
    assert (await client.delete(f"{url}/{r.id}", headers=hdr(1))).status_code == 204
    assert (await client.get(url, headers=hdr(1))).json() == []


async def test_reminders_api(c):
    client, w = c
    ev = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    r = await client.post("/api/v1/reminders", json={"text": "Врач", "event_at": ev, "lead": "D1"}, headers=hdr(1))
    assert r.status_code == 201
    rid = r.json()["id"]
    lst = (await client.get("/api/v1/reminders", headers=hdr(1))).json()
    assert [x["id"] for x in lst["active"]] == [rid] and lst["dm_enabled"] is True
    assert (await client.get("/api/v1/reminders", headers=hdr(2))).json()["active"] == []   # private per user
    assert (await client.delete(f"/api/v1/reminders/{rid}", headers=hdr(2))).status_code == 404
    assert (await client.delete(f"/api/v1/reminders/{rid}", headers=hdr(1))).status_code == 204
    past = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
    r = await client.post("/api/v1/reminders", json={"text": "x", "event_at": past, "lead": "H1"}, headers=hdr(1))
    assert r.status_code == 400


async def test_bot_commands_synced_once(session_factory):
    from app.bot.commands import sync_if_needed

    class B:
        calls = 0

        async def set_my_commands(self, *a, **kw):
            B.calls += 1
    assert await sync_if_needed(session_factory, B()) is True
    assert await sync_if_needed(session_factory, B()) is False
    assert B.calls == 2  # group + private scopes, only once
