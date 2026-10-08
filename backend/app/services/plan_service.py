"""Day planning by simple rules: overdue first, then the nearest deadline, then priority.
Fixed points (reminders) are kept, flexible work is placed between them with short breaks."""
import html
import json
from dataclasses import asdict, dataclass
from datetime import datetime, time, timedelta, timezone
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.timeutils import get_zone, utcnow
from app.database.models import DayPlan, GroupMember, Reminder, Task
from app.services.personal_service import PersonalService
from app.services.reminder_service import ReminderService

DAY_START, DAY_END = time(8, 0), time(22, 0)
BREAK = timedelta(minutes=10)
FIXED = timedelta(minutes=15)
STEP = 5  # minutes: block starts are rounded to 5
PRIORITY = {"URGENT": 3, "HIGH": 2, "MEDIUM": 1, "LOW": 0}
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября",
          "ноября", "декабря"]


@dataclass
class Block:
    start: str          # ISO UTC
    end: str
    title: str
    kind: str           # task | item | extra | reminder
    due: str | None = None
    late: bool = False

    @property
    def start_dt(self) -> datetime:
        return datetime.fromisoformat(self.start)

    @property
    def end_dt(self) -> datetime:
        return datetime.fromisoformat(self.end)


@dataclass
class Plan:
    blocks: list[Block]
    skipped: list[str]
    note: str | None = None


def _round_up(dt: datetime) -> datetime:
    dt = dt.replace(second=0, microsecond=0)
    extra = (-dt.minute) % STEP
    return dt + timedelta(minutes=extra)


async def build_plan(session: AsyncSession, user_id, tz: str, now: datetime | None = None) -> Plan:
    now = now or utcnow()
    zone = get_zone(tz)
    local = now.astimezone(zone)
    day = local.date()
    w_start = max(_round_up(now), datetime.combine(day, DAY_START, zone).astimezone(timezone.utc))
    w_end = datetime.combine(day, DAY_END, zone).astimezone(timezone.utc)
    day_end = datetime.combine(day + timedelta(days=1), time(0, 0), zone).astimezone(timezone.utc)
    if w_end - w_start < timedelta(minutes=30):
        return Plan([], [], "На сегодня рабочий день почти закончился — отдохните 🌙. Спланировать можно утром.")

    fixed = [r for r in await ReminderService.for_day(session, user_id, w_start, w_end)
             if r.status == "PENDING" and r.lead != "PLAN"]
    busy = [(r.event_at, r.event_at + FIXED) for r in fixed]

    gids = [g for (g,) in (await session.execute(select(GroupMember.group_id).where(
        GroupMember.user_id == user_id))).all()]
    tasks = list((await session.execute(select(Task).where(
        Task.assignee_id == user_id, Task.group_id.in_(gids), Task.status.in_(("TODO", "IN_PROGRESS", "OVERDUE")),
        Task.deadline.is_not(None), Task.deadline < day_end))).scalars()) if gids else []
    items = await PersonalService.due_between(session, [user_id], w_start, day_end)

    work: list[tuple[tuple, str, str, timedelta, datetime | None]] = []
    for t in tasks:
        due = t.deadline if t.deadline > now else None
        work.append(((due is not None, due or now, -PRIORITY.get(t.priority, 1)), t.title, "task",
                     timedelta(minutes=60 if PRIORITY.get(t.priority, 1) >= 2 else 45), due))
    for it in items:
        due = it.due_at if it.due_at and it.due_at > now else None
        work.append(((due is not None, due or now, 0), it.title, "item", timedelta(minutes=30), due))
    if len(work) < 3:  # a light day: suggest a few things from the inbox
        inbox = await PersonalService.inbox(session, user_id)
        for it in await PersonalService.undated_open(session, inbox.id, 3 - len(work)):
            work.append(((True, w_end + timedelta(days=1), 0), it.title, "extra", timedelta(minutes=30), None))
    work.sort(key=lambda w: (w[0][0], w[0][1], w[0][2]))

    blocks = [Block(r.event_at.isoformat(), (r.event_at + FIXED).isoformat(), r.text, "reminder") for r in fixed]
    skipped: list[str] = []
    cursor = w_start
    for _, title, kind, dur, due in work:
        start = cursor
        moved = True
        while moved:  # step over fixed points
            moved = False
            for a, b in busy:
                if start < b and start + dur > a:
                    start, moved = _round_up(b), True
        end = start + dur
        if end > w_end:
            skipped.append(title)
            continue
        busy.append((start, end))
        blocks.append(Block(start.isoformat(), end.isoformat(), title, kind, due.isoformat() if due else None,
                            late=bool(due and end > due)))
        cursor = _round_up(end + BREAK)
    blocks.sort(key=lambda b: b.start)
    note = None if blocks else "На сегодня нет задач с дедлайном и личных дел — свободный день ✨"
    return Plan(blocks, skipped, note)


def render_plan(plan: Plan, tz: str, now: datetime | None = None, accepted: bool = False) -> str:
    zone = get_zone(tz)
    local = (now or utcnow()).astimezone(zone)
    lines = [f"🗓 <b>План на {local.day} {MONTHS[local.month - 1]}</b>"]
    if plan.note:
        return "\n".join(lines + ["", plan.note])
    lines.append("")
    icon = {"task": "📌", "item": "📥", "extra": "💡", "reminder": "🔔"}
    for b in plan.blocks:
        s, e = b.start_dt.astimezone(zone), b.end_dt.astimezone(zone)
        when = f"{s:%H:%M}" if b.kind == "reminder" else f"{s:%H:%M}–{e:%H:%M}"
        extra = ""
        if b.due:
            extra = f" <i>(до {datetime.fromisoformat(b.due).astimezone(zone):%H:%M}{' ⚠️ не успевает' if b.late else ''})</i>"
        lines.append(f"<code>{when:<11}</code> {icon[b.kind]} {html.escape(b.title)}{extra}")
    if plan.skipped:
        lines += ["", "⏭ Не поместилось сегодня: " + ", ".join(html.escape(t) for t in plan.skipped[:5])]
    lines += ["", "✅ План принят — напомню о начале каждого блока." if accepted else
              "Нажмите «Принять» — и я напомню о начале каждого блока."]
    return "\n".join(lines)


async def save_plan(session: AsyncSession, user_id, plan: Plan, tz: str, now: datetime | None = None) -> DayPlan:
    day = (now or utcnow()).astimezone(get_zone(tz)).date()
    row = (await session.execute(select(DayPlan).where(DayPlan.user_id == user_id, DayPlan.for_date == day))
           ).scalar_one_or_none()
    data = json.dumps([asdict(b) for b in plan.blocks], ensure_ascii=False)
    if row is None:
        row = DayPlan(user_id=user_id, for_date=day, blocks=data, accepted=False)
        session.add(row)
    elif row.blocks != data:  # the plan changed: it has to be accepted again
        row.blocks, row.accepted = data, False
    await session.flush()
    return row


def load_blocks(row: DayPlan) -> list[Block]:
    return [Block(**b) for b in json.loads(row.blocks)]


async def accept_plan(session: AsyncSession, user_id, tz: str, now: datetime | None = None) -> int:
    """Turns the saved plan into PLAN reminders (replacing today's previous ones). Returns how many were set."""
    now = now or utcnow()
    zone = get_zone(tz)
    day = now.astimezone(zone).date()
    row = (await session.execute(select(DayPlan).where(DayPlan.user_id == user_id, DayPlan.for_date == day))
           ).scalar_one_or_none()
    if row is None:
        return 0
    start = datetime.combine(day, time(0, 0), zone).astimezone(timezone.utc)
    await session.execute(update(Reminder).where(
        Reminder.user_id == user_id, Reminder.lead == "PLAN", Reminder.status == "PENDING",
        Reminder.event_at >= start, Reminder.event_at < start + timedelta(days=1)).values(status="CANCELLED"))
    n = 0
    for b in load_blocks(row):
        if b.kind == "reminder" or b.start_dt <= now:
            continue
        await ReminderService.create_direct(session, user_id, b.title, b.start_dt, "PLAN", now=now, tz=tz)
        n += 1
    row.accepted = True
    await session.flush()
    return n
