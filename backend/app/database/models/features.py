import uuid
from datetime import date, datetime
from sqlalchemy import (BigInteger, Boolean, Date, ForeignKey, Integer, SmallInteger, String, Text,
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
    lead: Mapped[str] = mapped_column(String, default="AT")  # AT | H1 | D1 | CUSTOM
    status: Mapped[str] = mapped_column(String, default="PENDING")  # PENDING | SENT | FAILED | CANCELLED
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
    event_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    text: Mapped[str | None] = mapped_column(Text)
    message_id: Mapped[int | None] = mapped_column(BigInteger)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())
