import time
from datetime import datetime, timedelta, timezone
import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from app.api.setup import install_api
from app.core.config import get_settings
from tests.conftest import FakeSender
from tests.test_security_time import make_init

FUTURE = datetime.now(timezone.utc) + timedelta(days=3)


def hdr(tg_id, age=0):
    return {"Authorization": "tma " + make_init(int(time.time()) - age, user_id=tg_id)}


@pytest_asyncio.fixture
async def ctx(session_factory, world):
    app = FastAPI()
    app.state.session_factory, app.state.sender, app.state.settings = session_factory, FakeSender(), get_settings()
    install_api(app)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                                 base_url="http://t") as c:
        yield c, app.state.sender, world


def body(w, title="Presentation", assignee="bob", deadline=None, **kw):
    return {"title": title, "assignee_id": str(w[assignee].id),
            "deadline": (deadline or FUTURE).isoformat(), **kw}


async def mk(c, w, **kw):
    r = await c.post(f"/api/v1/groups/{w['g1'].id}/tasks", json=body(w, **kw), headers=hdr(1))
    assert r.status_code == 201, r.text
    return r.json()


async def test_auth_required_and_validated(ctx):
    c, _, w = ctx
    assert (await c.get("/api/v1/me")).status_code == 401
    assert (await c.get("/api/v1/me", headers={"Authorization": "tma garbage"})).status_code == 401
    assert (await c.get("/api/v1/me", headers={"Authorization": "Bearer x"})).status_code == 401
    r = await c.get("/api/v1/me", headers=hdr(1, age=7200))
    assert r.status_code == 401 and r.json()["code"] == "ExpiredInitData"


async def test_me_uses_verified_telegram_id_only(ctx):
    c, _, w = ctx
    r = await c.get("/api/v1/me?telegram_id=3", headers={**hdr(1), "X-Telegram-Id": "3"})
    assert r.status_code == 200 and r.json()["telegram_id"] == 1


async def test_create_task_converts_group_timezone_and_notifies(ctx):
    c, sender, w = ctx
    t = await mk(c, w, deadline=datetime(2030, 10, 5, 18, 0))  # naive -> Asia/Almaty (UTC+5)
    assert t["deadline"].startswith("2030-10-05T13:00:00") and t["status"] == "TODO"
    assert t["can_manage"] is True
    assert any(chat == w["bob"].telegram_id and "Вам назначена задача" in text for chat, text, _ in sender.sent)


async def test_assignee_sees_task_with_permissions(ctx):
    c, _, w = ctx
    t = await mk(c, w)
    r = await c.get(f"/api/v1/groups/{w['g1'].id}/tasks", headers=hdr(2))
    row = [x for x in r.json() if x["id"] == t["id"]][0]
    assert row["can_complete"] is True and row["can_manage"] is False


async def test_group_isolation_idor(ctx):
    c, _, w = ctx
    t = await mk(c, w)
    g1, h = w["g1"].id, hdr(3)  # carol: member of G2 only
    for method, url, kw in [("get", f"/api/v1/tasks/{t['id']}", {}),
                            ("patch", f"/api/v1/tasks/{t['id']}", {"json": {"title": "x"}}),
                            ("post", f"/api/v1/tasks/{t['id']}/complete", {}),
                            ("post", f"/api/v1/tasks/{t['id']}/cancel", {}),
                            ("get", f"/api/v1/groups/{g1}", {}),
                            ("get", f"/api/v1/groups/{g1}/tasks", {}),
                            ("get", f"/api/v1/groups/{g1}/members", {}),
                            ("get", f"/api/v1/groups/{g1}/dashboard", {}),
                            ("get", f"/api/v1/groups/{g1}/stats", {}),
                            ("post", f"/api/v1/groups/{g1}/tasks", {"json": body(w)})]:
        r = await getattr(c, method)(url, headers=h, **kw)
        assert r.status_code == 404, (method, url, r.status_code)
    missing = await c.get("/api/v1/tasks/00000000-0000-0000-0000-000000000000", headers=h)
    assert missing.status_code == 404 and missing.json()["detail"] == (await c.get(f"/api/v1/tasks/{t['id']}", headers=h)).json()["detail"]
    assert (await c.get("/api/v1/groups", headers=h)).json()[0]["title"] == "G2"


async def test_complete_flow_and_duplicate_action(ctx):
    c, _, w = ctx
    t = await mk(c, w)
    r = await c.post(f"/api/v1/tasks/{t['id']}/complete", headers=hdr(2))
    assert r.status_code == 200 and r.json()["status"] == "DONE" and r.json()["can_complete"] is False
    r2 = await c.post(f"/api/v1/tasks/{t['id']}/complete", headers=hdr(2))
    assert r2.status_code == 409 and r2.json()["code"] == "TaskAlreadyDone"


async def test_forbidden_actions_for_plain_member(ctx):
    c, _, w = ctx
    t = await mk(c, w)
    assert (await c.post(f"/api/v1/tasks/{t['id']}/cancel", headers=hdr(2))).status_code == 403
    assert (await c.post(f"/api/v1/tasks/{t['id']}/assign", json={"assignee_id": str(w["bob"].id)}, headers=hdr(2))).status_code == 403
    assert (await c.post(f"/api/v1/tasks/{t['id']}/deadline", json={"deadline": FUTURE.isoformat()}, headers=hdr(2))).status_code == 403


async def test_validation_errors(ctx):
    c, _, w = ctx
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    r = await c.post(f"/api/v1/groups/{w['g1'].id}/tasks", json=body(w, deadline=datetime.now(timezone.utc) - timedelta(hours=1)), headers=hdr(1))
    assert r.status_code == 400 and r.json()["code"] == "DeadlineInPast"
    r = await c.post(f"/api/v1/groups/{w['g1'].id}/tasks", json=body(w, assignee="carol"), headers=hdr(1))
    assert r.status_code == 400 and r.json()["code"] == "UserNotRegistered"
    r = await c.post(f"/api/v1/groups/{w['g1'].id}/tasks", json={"title": "", "assignee_id": str(w["bob"].id), "deadline": past}, headers=hdr(1))
    assert r.status_code == 422


async def test_assign_deadline_patch_cancel(ctx):
    c, _, w = ctx
    t = await mk(c, w)
    r = await c.post(f"/api/v1/tasks/{t['id']}/assign", json={"assignee_id": str(w["alice"].id)}, headers=hdr(1))
    assert r.status_code == 200 and r.json()["assignee"]["id"] == str(w["alice"].id)
    new = (FUTURE + timedelta(days=1)).isoformat()
    r = await c.post(f"/api/v1/tasks/{t['id']}/deadline", json={"deadline": new}, headers=hdr(1))
    assert r.status_code == 200
    r = await c.patch(f"/api/v1/tasks/{t['id']}", json={"title": "Renamed", "priority": "URGENT", "status": "IN_PROGRESS"}, headers=hdr(1))
    assert r.json()["title"] == "Renamed" and r.json()["priority"] == "URGENT" and r.json()["status"] == "IN_PROGRESS"
    r = await c.post(f"/api/v1/tasks/{t['id']}/cancel", headers=hdr(1))
    assert r.json()["status"] == "CANCELLED"
    assert (await c.post(f"/api/v1/tasks/{t['id']}/complete", headers=hdr(1))).json()["code"] == "TaskCancelled"


async def test_filters_search_members_dashboard_stats(ctx):
    c, _, w = ctx
    a = await mk(c, w, title="Design review", priority="HIGH")
    await mk(c, w, title="Write report", assignee="alice")
    await c.post(f"/api/v1/tasks/{a['id']}/complete", headers=hdr(2))
    g = w["g1"].id
    r = await c.get(f"/api/v1/groups/{g}/tasks", params={"q": "report"}, headers=hdr(1))
    assert [t["title"] for t in r.json()] == ["Write report"]
    r = await c.get(f"/api/v1/groups/{g}/tasks", params={"status": "DONE"}, headers=hdr(1))
    assert [t["title"] for t in r.json()] == ["Design review"]
    r = await c.get(f"/api/v1/groups/{g}/tasks", params={"priority": "HIGH", "assignee_id": str(w["bob"].id)}, headers=hdr(1))
    assert len(r.json()) == 1
    r = await c.get(f"/api/v1/groups/{g}/tasks", params={"q": "%"}, headers=hdr(1))  # wildcard is escaped
    assert r.json() == []
    st = (await c.get(f"/api/v1/groups/{g}/stats", headers=hdr(1))).json()
    assert st["active"] == 1 and st["done_week"] == 1 and st["overdue"] == 0
    mem = {m["user"]["id"]: m for m in (await c.get(f"/api/v1/groups/{g}/members", headers=hdr(1))).json()}
    assert mem[str(w["alice"].id)]["active"] == 1 and mem[str(w["bob"].id)]["active"] == 0
    d = (await c.get(f"/api/v1/groups/{g}/dashboard", headers=hdr(1))).json()
    assert d["group"]["role"] == "OWNER" and len(d["upcoming"]) == 1 and d["stats"]["active"] == 1


async def test_server_errors_do_not_leak_traceback(ctx):
    c, _, w = ctx
    app = c._transport.app

    @app.get("/boom")
    async def boom():
        raise RuntimeError("secret internals")

    r = await c.get("/boom")
    assert r.status_code == 500 and "secret" not in r.text and "Traceback" not in r.text
