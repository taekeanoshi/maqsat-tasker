"""Synthesia API v2: list videos, announce finished videos in subscribed groups.

Auth: header `Authorization: <SYNTHESIA_API_KEY>` (the key itself, no "Bearer"). The key is created in
Synthesia (account settings -> API) and needs a plan with API access.
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
import httpx
from sqlalchemy import select
from app.core.config import get_settings
from app.core.errors import AppError
from app.database.models import Group, SynthesiaSeen, SynthesiaWatch
from app.services.telegram_service import PermanentSendError, Sender, TemporarySendError

log = logging.getLogger(__name__)
BASE = "https://api.synthesia.io/v2"
FINAL = {"complete": "✅ готово", "error": "❌ ошибка", "rejected": "⛔ отклонено"}
STATUS_RU = {"in_progress": "⏳ рендерится", "draft": "📝 черновик", **FINAL}


class SynthesiaNotConfigured(AppError):
    user_message = "Synthesia не подключена: администратору нужно добавить SYNTHESIA_API_KEY."


class SynthesiaFailed(AppError):
    user_message = "Synthesia сейчас не отвечает. Попробуйте позже."


@dataclass
class Video:
    id: str
    title: str
    status: str
    created_at: datetime | None
    updated_at: datetime | None
    duration: str
    download: str | None

    @property
    def link(self) -> str:
        return f"https://app.synthesia.io/#/video/{self.id}"

    @property
    def status_ru(self) -> str:
        return STATUS_RU.get(self.status, self.status or "—")


def enabled() -> bool:
    return bool(get_settings().synthesia_api_key)


def _ts(v) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(v), tz=timezone.utc) if v else None
    except (TypeError, ValueError):
        return None


def parse_video(d: dict) -> Video:
    dur = d.get("duration")
    return Video(id=str(d.get("id", "")), title=str(d.get("title") or "Без названия")[:200],
                 status=str(d.get("status") or ""), created_at=_ts(d.get("createdAt")),
                 updated_at=_ts(d.get("lastUpdatedAt")), duration=str(dur) if dur not in (None, "") else "",
                 download=d.get("download"))


async def list_videos(limit: int = 20, client: httpx.AsyncClient | None = None) -> list[Video]:
    key = get_settings().synthesia_api_key
    if not key:
        raise SynthesiaNotConfigured()
    own = client is None
    client = client or httpx.AsyncClient(timeout=20)
    try:
        r = await client.get(f"{BASE}/videos", params={"limit": max(1, min(limit, 100)), "offset": 0},
                             headers={"Authorization": key, "Accept": "application/json"})
    except httpx.HTTPError as e:
        log.warning("synthesia network error: %s", type(e).__name__)
        raise SynthesiaFailed() from e
    finally:
        if own:
            await client.aclose()
    if r.status_code in (401, 403):
        raise SynthesiaFailed("Synthesia отклонила ключ API: проверьте SYNTHESIA_API_KEY и тариф с доступом к API.")
    if r.status_code != 200:
        log.warning("synthesia HTTP %s: %s", r.status_code, r.text[:200])
        raise SynthesiaFailed()
    try:
        items = r.json().get("videos") or []
    except ValueError as e:
        raise SynthesiaFailed() from e
    return [parse_video(v) for v in items if isinstance(v, dict)]


def videos_text(videos: list[Video], tz) -> str:
    if not videos:
        return "🎬 В Synthesia пока нет видео."
    lines = ["🎬 <b>Видео в Synthesia</b> (последние)"]
    for v in videos:
        when = v.created_at.astimezone(tz).strftime("%d.%m %H:%M") if v.created_at else ""
        dur = f" · {v.duration}" if v.duration else ""
        title = v.title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        lines.append(f"• <a href=\"{v.link}\">{title}</a> — {v.status_ru}{dur} <i>{when}</i>")
    return "\n".join(lines)


async def set_watch(session, group_id, on: bool) -> None:
    row = (await session.execute(select(SynthesiaWatch).where(SynthesiaWatch.group_id == group_id))).scalar_one_or_none()
    if row is None:
        if on:
            session.add(SynthesiaWatch(group_id=group_id, active=True, since=datetime.now(timezone.utc)))
        return
    if on and not row.active:
        row.since = datetime.now(timezone.utc)
    row.active = on


async def check_finished(session_factory, sender: Sender, now: datetime) -> int:
    """Cron, every 5 minutes: videos that reached a final status are announced once in watching groups."""
    if not enabled() or now.minute % 5:
        return 0
    async with session_factory() as s:
        watches = (await s.execute(select(SynthesiaWatch, Group).join(Group, Group.id == SynthesiaWatch.group_id)
                                   .where(SynthesiaWatch.active.is_(True)))).all()
    if not watches:
        return 0
    try:
        videos = await list_videos(30)
    except AppError as e:
        log.info("synthesia check skipped: %s", e)
        return 0
    sent = 0
    async with session_factory() as s:
        seen = set((await s.execute(select(SynthesiaSeen.video_id).where(
            SynthesiaSeen.video_id.in_([v.id for v in videos] or [""])))).scalars())
        for v in videos:
            if v.status not in FINAL or v.id in seen:
                continue
            s.add(SynthesiaSeen(video_id=v.id, status=v.status))
            stamp = v.updated_at or v.created_at
            title = v.title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            text = f"🎬 Synthesia: <b>{title}</b> — {STATUS_RU[v.status]}" + (f" ({v.duration})" if v.duration else "")
            for w, g in watches:
                if stamp is None or stamp < w.since:
                    continue  # only videos finished after the group turned the watch on
                try:
                    await sender.send(g.telegram_chat_id, text, html=True, buttons=[("▶️ Открыть в Synthesia", v.link)])
                    sent += 1
                except (TemporarySendError, PermanentSendError) as e:
                    log.warning("synthesia notify failed: %s", e)
        await s.commit()
    return sent
