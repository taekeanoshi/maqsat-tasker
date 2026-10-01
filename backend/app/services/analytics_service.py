"""Group statistics and workload, computed with SQL aggregates."""
from datetime import datetime, timedelta
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.timeutils import utcnow
from app.database.models import Task
from app.services.group_service import GroupService

ACTIVE = ("TODO", "IN_PROGRESS", "OVERDUE")
OVERLOAD_ABSOLUTE = 8


async def group_analytics(session: AsyncSession, group_id, days: int = 30, now: datetime | None = None) -> dict:
    now = now or utcnow()
    since = now - timedelta(days=days)
    members = await GroupService.list_members(session, group_id)
    stats = {u.id: {"user": u, "active": 0, "overdue": 0, "done": 0, "durations": [], "on_time": 0, "with_deadline": 0}
             for u, _ in members}

    rows = await session.execute(select(Task.assignee_id, Task.status, func.count())
                                 .where(Task.group_id == group_id, Task.status.in_(ACTIVE))
                                 .group_by(Task.assignee_id, Task.status))
    for uid, status, n in rows.all():
        if uid in stats:
            stats[uid]["active"] += n
            if status == "OVERDUE":
                stats[uid]["overdue"] += n

    done_rows = await session.execute(select(Task.assignee_id, Task.created_at, Task.completed_at, Task.deadline)
                                      .where(Task.group_id == group_id, Task.status == "DONE",
                                             Task.completed_at >= since))
    for uid, created, completed, deadline in done_rows.all():
        s = stats.get(uid)
        if s is None or completed is None:
            continue
        s["done"] += 1
        s["durations"].append((completed - created).total_seconds() / 3600)
        if deadline is not None:
            s["with_deadline"] += 1
            s["on_time"] += completed <= deadline

    created_n = (await session.execute(select(func.count()).select_from(Task)
                                       .where(Task.group_id == group_id, Task.created_at >= since))).scalar_one()
    loaded = [s["active"] for s in stats.values() if s["active"] > 0]
    mean_active = sum(loaded) / len(loaded) if loaded else 0

    def avg(xs):
        return round(sum(xs) / len(xs), 1) if xs else None

    def pct(a, b):
        return round(100 * a / b) if b else None

    members_out = []
    all_durations, all_on_time, all_with_deadline = [], 0, 0
    for s in stats.values():
        all_durations += s["durations"]
        all_on_time += s["on_time"]
        all_with_deadline += s["with_deadline"]
        members_out.append({
            "user": s["user"], "active": s["active"], "overdue": s["overdue"], "done": s["done"],
            "avg_hours": avg(s["durations"]), "on_time_pct": pct(s["on_time"], s["with_deadline"]),
            "overloaded": s["active"] >= OVERLOAD_ABSOLUTE or (s["active"] >= 4 and s["active"] >= 2 * mean_active
                                                               and len(loaded) > 1),
        })
    members_out.sort(key=lambda m: (-m["active"], -m["overdue"], -m["done"]))
    return {
        "days": days,
        "summary": {"done": sum(m["done"] for m in members_out), "created": created_n,
                    "active": sum(m["active"] for m in members_out),
                    "overdue": sum(m["overdue"] for m in members_out),
                    "avg_hours": avg(all_durations), "on_time_pct": pct(all_on_time, all_with_deadline)},
        "members": members_out,
    }
