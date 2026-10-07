from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field
from app.schemas.task import Priority, UserOut


class SubtaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    task_id: UUID
    title: str
    done: bool
    position: int


class SubtaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)


class SubtaskPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    done: bool | None = None


class MemberStatOut(BaseModel):
    user: UserOut
    active: int
    overdue: int
    done: int
    avg_hours: float | None
    on_time_pct: int | None
    overloaded: bool


class StatsSummaryOut(BaseModel):
    done: int
    created: int
    active: int
    overdue: int
    avg_hours: float | None
    on_time_pct: int | None


class AnalyticsOut(BaseModel):
    days: int
    summary: StatsSummaryOut
    members: list[MemberStatOut]


class RecurringOut(BaseModel):
    id: UUID
    title: str
    frequency: Literal["DAILY", "WEEKLY", "MONTHLY"]
    priority: Priority
    next_deadline_at: datetime
    assignee: UserOut | None
    creator: UserOut | None
    can_stop: bool


class ReminderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    text: str
    event_at: datetime
    remind_at: datetime
    lead: str
    status: str


class ReminderCreate(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    event_at: datetime
    lead: Literal["AT", "H1", "D1", "CUSTOM"] = "AT"
    remind_at: datetime | None = None


class RemindersOut(BaseModel):
    active: list[ReminderOut]
    recent: list[ReminderOut]
    dm_enabled: bool
