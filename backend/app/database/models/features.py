import uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import (BigInteger, Boolean, Date, ForeignKey, Integer, Numeric, SmallInteger, String, Text,
                        UniqueConstraint, func)
from sqlalchemy.orm import Mapped, mapped_column
from .base import Base, IdMixin, UTCDateTime


class TaskDraft(Base, IdMixin):
    """State of the /task button wizard (serverless: state must live in the DB)."""
    __tablename__ = "task_drafts"
    __table_args__ = (UniqueConstraint("chat_id", "user_id", name="uq_draft_chat_user"),)
    chat_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    group_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"))
    step: Mapped[str] = mapped_column(String, default="DEADLINE")
    deadline: Mapped[datetime | None] = mapped_column(UTCDateTime())
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    preferred_assignee_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    title: Mapped[str | None] = mapped_column(Text)
    repeat: Mapped[str] = mapped_column(String, default="NONE")
    priority: Mapped[str] = mapped_column(String, default="MEDIUM")
    message_id: Mapped[int | None] = mapped_column(BigInteger)
    source: Mapped[str] = mapped_column(String, default="COMMAND")
    hint: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now(), onupdate=func.now())


class RecurringTask(Base, IdMixin):
    __tablename__ = "recurring_tasks"
    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"), index=True)
    creator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(String, default="MEDIUM")
    frequency: Mapped[str] = mapped_column(String)  # DAILY | WEEKLY | MONTHLY
    month_day: Mapped[int | None] = mapped_column(SmallInteger)
    lead_hours: Mapped[int] = mapped_column(Integer, default=24)
    next_deadline_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_created_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())


class Subtask(Base, IdMixin):
    __tablename__ = "subtasks"
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String, nullable=False)
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    position: Mapped[int] = mapped_column(Integer, default=0)
    done_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())


class DigestLog(Base, IdMixin):
    """'This digest was already sent': UNIQUE(chat_id, kind, for_date) makes sending idempotent."""
    __tablename__ = "digest_log"
    __table_args__ = (UniqueConstraint("chat_id", "kind", "for_date", name="uq_digest_once"),)
    chat_id: Mapped[int] = mapped_column(BigInteger)
    kind: Mapped[str] = mapped_column(String)  # DAILY | WEEKLY | DBCHECK
    for_date: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())


class ScheduledDeletion(Base, IdMixin):
    __tablename__ = "scheduled_deletions"
    chat_id: Mapped[int] = mapped_column(BigInteger)
    message_id: Mapped[int] = mapped_column(BigInteger)
    delete_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())


class Reminder(Base, IdMixin):
    """Personal reminder set with /remind; delivered to the user's private chat."""
    __tablename__ = "reminders"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    origin_chat_id: Mapped[int | None] = mapped_column(BigInteger)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    event_at: Mapped[datetime] = mapped_column(UTCDateTime())
    remind_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    lead: Mapped[str] = mapped_column(String, default="AT")  # AT | H1 | D1 | CUSTOM | PLAN
    status: Mapped[str] = mapped_column(String, default="PENDING")  # PENDING | SENT | FAILED | CANCELLED
    repeat: Mapped[str] = mapped_column(String, default="NONE")  # NONE | DAILY | WEEKDAYS | WEEKLY | MONTHLY | YEARLY
    anchor_day: Mapped[int | None] = mapped_column(SmallInteger)  # day of month for MONTHLY / YEARLY
    tz: Mapped[str | None] = mapped_column(String)
    occurrences: Mapped[int] = mapped_column(Integer, default=0)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())


class ReminderDraft(Base, IdMixin):
    __tablename__ = "reminder_drafts"
    __table_args__ = (UniqueConstraint("chat_id", "user_id", name="uq_reminder_draft_chat_user"),)
    chat_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    step: Mapped[str] = mapped_column(String, default="WHEN")  # WHEN | TEXT | LEAD | CUSTOM
    repeat: Mapped[str] = mapped_column(String, default="NONE")
    anchor_day: Mapped[int | None] = mapped_column(SmallInteger)
    event_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    text: Mapped[str | None] = mapped_column(Text)
    message_id: Mapped[int | None] = mapped_column(BigInteger)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())


class PersonalList(Base, IdMixin):
    """Personal to-do lists. Every user has one INBOX ("Входящие") plus any number of named lists."""
    __tablename__ = "personal_lists"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String, nullable=False)
    kind: Mapped[str] = mapped_column(String, default="LIST")  # INBOX | LIST
    emoji: Mapped[str | None] = mapped_column(String)
    chat_id: Mapped[int | None] = mapped_column(BigInteger)      # last rendered checklist message
    message_id: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())


class PersonalItem(Base, IdMixin):
    __tablename__ = "personal_items"
    list_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("personal_lists.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(Text, nullable=False)
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    done_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    due_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())


class DayPlan(Base, IdMixin):
    __tablename__ = "day_plans"
    __table_args__ = (UniqueConstraint("user_id", "for_date", name="uq_day_plan_user_date"),)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    for_date: Mapped[date] = mapped_column(Date)
    blocks: Mapped[str] = mapped_column(Text)  # JSON list of blocks
    accepted: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())


class FocusSession(Base, IdMixin):
    """One focus round. RUNNING -> BREAK -> WAITING (asks 'one more?') -> DONE."""
    __tablename__ = "focus_sessions"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    chat_id: Mapped[int] = mapped_column(BigInteger)
    label: Mapped[str | None] = mapped_column(Text)
    minutes: Mapped[int] = mapped_column(SmallInteger)
    break_minutes: Mapped[int] = mapped_column(SmallInteger, default=5)
    round: Mapped[int] = mapped_column(SmallInteger, default=1)
    status: Mapped[str] = mapped_column(String, default="RUNNING")
    started_at: Mapped[datetime] = mapped_column(UTCDateTime())
    ends_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    focused_seconds: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())


class BotMessage(Base):
    """Journal of messages the bot sent into group chats: Telegram gives no history, /clear needs the ids."""
    __tablename__ = "bot_messages"
    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    message_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now(), index=True)


class HealthSettings(Base):
    __tablename__ = "health_settings"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    water_goal_ml: Mapped[int] = mapped_column(Integer, default=2000)
    glass_ml: Mapped[int] = mapped_column(Integer, default=250)
    kcal_goal: Mapped[int | None] = mapped_column(Integer)


class WaterLog(Base, IdMixin):
    __tablename__ = "water_logs"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    ml: Mapped[int] = mapped_column(Integer)
    for_date: Mapped[date] = mapped_column(Date)
    logged_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())


class Meal(Base, IdMixin):
    __tablename__ = "meals"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(Text)
    kcal: Mapped[int] = mapped_column(Integer)
    protein: Mapped[int | None] = mapped_column(Integer)
    fat: Mapped[int | None] = mapped_column(Integer)
    carbs: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String, default="MANUAL")  # PHOTO | MANUAL
    for_date: Mapped[date] = mapped_column(Date)
    eaten_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())


class AiUsage(Base):
    """Photos analysed per user per day (limit for the free AI quota)."""
    __tablename__ = "ai_usage"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    for_date: Mapped[date] = mapped_column(Date, primary_key=True)
    n: Mapped[int] = mapped_column(Integer, default=0)


class ReportSubscriber(Base, IdMixin):
    """Who has reported at least once: they are reminded to report on every working day until /reportoff."""
    __tablename__ = "report_subscribers"
    __table_args__ = (UniqueConstraint("group_id", "user_id", name="uq_report_sub"),)
    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())


class Report(Base, IdMixin):
    """Daily stand-up: what was done today / what is planned for tomorrow. status DONE | SKIP."""
    __tablename__ = "reports"
    __table_args__ = (UniqueConstraint("group_id", "user_id", "for_date", name="uq_report_day"),)
    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    for_date: Mapped[date] = mapped_column(Date)
    done_text: Mapped[str | None] = mapped_column(Text)
    plan_text: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String, default="DONE")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())


class ReportSession(Base, IdMixin):
    """An unfinished /report dialog. One per (chat, person), so simultaneous reporters never mix up."""
    __tablename__ = "report_sessions"
    __table_args__ = (UniqueConstraint("group_id", "user_id", name="uq_report_session"),)
    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    chat_id: Mapped[int] = mapped_column(BigInteger)
    stage: Mapped[str] = mapped_column(String, default="DONE")  # DONE -> PLAN
    done_text: Mapped[str | None] = mapped_column(Text)
    msg_ids: Mapped[str] = mapped_column(Text, default="")  # comma-separated messages to clean up at the end
    for_date: Mapped[date] = mapped_column(Date)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())


class AiSpend(Base):
    """Claude spend per calendar month (UTC), for the monthly budget."""
    __tablename__ = "ai_spend"
    month: Mapped[str] = mapped_column(String, primary_key=True)  # "2026-12"
    usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=0)
    calls: Mapped[int] = mapped_column(Integer, default=0)
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0)


class AiRequest(Base):
    """One /ai request per Telegram message: protects against webhook retries and counts the daily limit."""
    __tablename__ = "ai_requests"
    __table_args__ = (UniqueConstraint("chat_id", "message_id", name="uq_ai_request"),)
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    chat_id: Mapped[int] = mapped_column(BigInteger)
    message_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())


class SynthesiaWatch(Base, IdMixin):
    """Groups that get a message when a Synthesia video is ready, and video ids already announced."""
    __tablename__ = "synthesia_watch"
    __table_args__ = (UniqueConstraint("group_id", name="uq_synthesia_watch"),)
    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    since: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())


class SynthesiaSeen(Base):
    """Video ids whose final status was already announced (one row per video)."""
    __tablename__ = "synthesia_seen"
    video_id: Mapped[str] = mapped_column(String, primary_key=True)
    status: Mapped[str] = mapped_column(String)
    seen_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())
