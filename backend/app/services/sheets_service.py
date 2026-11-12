"""Appends 'date | person | what was done' to the team Google Sheet through an Apps Script web app (free)."""
import logging
from datetime import date
import httpx
from app.core.config import get_settings

log = logging.getLogger(__name__)


def enabled() -> bool:
    s = get_settings()
    return bool(s.sheets_webhook_url and s.sheets_webhook_token)


async def push_report(day: date, who: str, done: str, client: httpx.AsyncClient | None = None) -> bool:
    """Best effort: a sheet problem must never break the report itself."""
    if not enabled():
        return False
    s = get_settings()
    body = {"token": s.sheets_webhook_token, "date": f"{day:%d.%m.%Y}", "who": who, "done": done}
    own = client is None
    client = client or httpx.AsyncClient(timeout=10, follow_redirects=True)
    try:
        r = await client.post(s.sheets_webhook_url, json=body)
        ok = r.status_code == 200 and r.text.strip().startswith("ok")
        if not ok:
            log.warning("sheets webhook answered %s", r.status_code)  # url/token are never logged
        return ok
    except httpx.HTTPError as e:
        log.warning("sheets webhook failed: %s", type(e).__name__)
        return False
    finally:
        if own:
            await client.aclose()
