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
    repeat: str = "NONE"
    repeat_label: str = ""


class ReminderCreate(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    event_at: datetime
    lead: Literal["AT", "H1", "D1", "CUSTOM"] = "AT"
    remind_at: datetime | None = None
    repeat: Literal["NONE", "DAILY", "WEEKDAYS", "WEEKLY", "MONTHLY", "YEARLY"] = "NONE"


class RemindersOut(BaseModel):
    active: list[ReminderOut]
    recent: list[ReminderOut]
    dm_enabled: bool


class PersonalItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    list_id: UUID
    title: str
    done: bool
    due_at: datetime | None


class PersonalListOut(BaseModel):
    id: UUID
    title: str
    kind: str
    emoji: str | None
    items: list[PersonalItemOut]


class PersonalListCreate(BaseModel):
    title: str = Field(min_length=1, max_length=60)


class PersonalItemCreate(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    due_at: datetime | None = None


class PersonalItemPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=500)
    done: bool | None = None
    due_at: datetime | None = None
    clear_due: bool = False


class PlanBlockOut(BaseModel):
    start: datetime
    end: datetime
    title: str
    kind: str
    due: datetime | None
    late: bool


class PlanOut(BaseModel):
    blocks: list[PlanBlockOut]
    skipped: list[str]
    note: str | None
    accepted: bool = False


class FocusOut(BaseModel):
    active: bool
    status: str | None = None
    minutes: int | None = None
    ends_at: datetime | None = None
    label: str | None = None
    round: int | None = None
    today_seconds: int


class FocusStart(BaseModel):
    minutes: int = Field(default=25, ge=5, le=180)
    label: str | None = Field(default=None, max_length=200)


class MealOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    title: str
    kcal: int
    protein: int | None
    fat: int | None
    carbs: int | None
    source: str
    eaten_at: datetime


class DayValue(BaseModel):
    date: str
    value: int


class HealthOut(BaseModel):
    water_goal_ml: int
    glass_ml: int
    glasses_goal: int
    glasses_done: int
    water_ml: int
    kcal_goal: int | None
    kcal_today: int
    protein_today: int
    fat_today: int
    carbs_today: int
    meals: list[MealOut]
    water_week: list[DayValue]
    kcal_week: list[DayValue]
    ai_enabled: bool


class HealthSettingsPatch(BaseModel):
    water_goal_ml: int | None = None
    kcal_goal: int | None = Field(default=None, ge=0, le=6000)  # 0 = no goal


class WaterDelta(BaseModel):
    delta: Literal[1, -1]


class MealCreate(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    kcal: int = Field(ge=1, le=5000)
    protein: int | None = Field(default=None, ge=0, le=999)
    fat: int | None = Field(default=None, ge=0, le=999)
    carbs: int | None = Field(default=None, ge=0, le=999)


class MealPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    kcal: int | None = Field(default=None, ge=1, le=5000)


class MealPhoto(BaseModel):
    image_b64: str = Field(min_length=100, max_length=5_000_000)
    mime: Literal["image/jpeg", "image/png", "image/webp"] = "image/jpeg"
    hint: str = Field(default="", max_length=200)
