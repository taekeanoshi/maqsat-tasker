from datetime import datetime, timezone
import pytest
from app.core.config import get_settings
from app.services import alerts
from app.services.monitoring_service import daily_size_check


class FakeBot:
    def __init__(self):
        self.messages = []

    async def send_message(self, chat_id, text, parse_mode=None):
        self.messages.append((chat_id, text))


@pytest.fixture(autouse=True)
def reset():
    alerts._last_sent.clear()
    s = get_settings()
    old = s.admin_chat_id
    yield s
    s.admin_chat_id = old


def test_sanitize_hides_secrets():
    out = alerts.sanitize("failed postgresql+asyncpg://postgres.x:pw@host:6543/db token 123456789:AAH-abcdefghijklmnopqrstuvwxyz password=hunter2")
    assert "pw@host" not in out and "AAH-" not in out and "hunter2" not in out


async def test_notify_requires_admin_and_throttles(reset):
    bot = FakeBot()
    reset.admin_chat_id = ""
    assert await alerts.notify_admin(bot, "webhook", RuntimeError("x")) is False
    reset.admin_chat_id = "42"
    assert await alerts.notify_admin(bot, "webhook", RuntimeError("boom")) is True
    assert await alerts.notify_admin(bot, "webhook", RuntimeError("boom again")) is False  # throttled
    assert await alerts.notify_admin(bot, "cron", RuntimeError("other place")) is True
    assert bot.messages[0][0] == 42 and "RuntimeError" in bot.messages[0][1]


async def test_daily_db_check_runs_once_per_day(session_factory):
    now = datetime(2026, 10, 1, 9, 0, tzinfo=timezone.utc)
    info = await daily_size_check(session_factory, None, now)
    assert info["status"] == "ok" and info["size_mb"] is None  # SQLite in tests: size only on PostgreSQL
    assert await daily_size_check(session_factory, None, now) is None
