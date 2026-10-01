from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field

Status = Literal["TODO", "IN_PROGRESS", "DONE", "OVERDUE", "CANCELLED"]
Priority = Literal["LOW", "MEDIUM", "HIGH", "URGENT"]


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    username: str | None = None
    first_name: str | None = None
    last_name: str | None = None


class MeOut(UserOut):
    telegram_id: int
    notifications_enabled: bool


class GroupOut(BaseModel):
    id: UUID
    title: str | None
    timezone: str
    role: str


class MemberOut(BaseModel):
    user: UserOut
    role: str
    active: int
    overdue: int


class TaskOut(BaseModel):
    id: UUID
    short_id: str
    group_id: UUID
    title: str
    description: str | None
    status: Status
    priority: Priority
    deadline: datetime | None
    completed_at: datetime | None
    created_at: datetime
    creator: UserOut | None
    assignee: UserOut | None
    can_complete: bool
    can_manage: bool
    subtasks_total: int = 0
    subtasks_done: int = 0


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=4000)
    assignee_id: UUID
    deadline: datetime  # aware -> converted to UTC; naive -> interpreted in the group's timezone
    priority: Priority = "MEDIUM"


class TaskPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=4000)
    priority: Priority | None = None
    status: Literal["TODO", "IN_PROGRESS"] | None = None


class AssignIn(BaseModel):
    assignee_id: UUID


class DeadlineIn(BaseModel):
    deadline: datetime


class StatsOut(BaseModel):
    active: int
    today: int
    overdue: int
    done_week: int


class DashboardOut(BaseModel):
    group: GroupOut
    stats: StatsOut
    upcoming: list[TaskOut]
